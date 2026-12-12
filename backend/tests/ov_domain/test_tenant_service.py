"""M5.6 团队领域逻辑：本地聚合零 OV 调用、详情降级、差异校准、创建与删除。

移植现网 ``tests/test_tenant_service.py`` 全部用例，并补充 M5 新交付
``create_initial_team_admin`` 与 ``ensure_env_admin_profile`` 的直接测试。
"""

import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.ov_crypto import decrypt_secret
from app.modules.system.user.model import UserModel
from app.plugin.module_ov_audit.model import AuditLog
from app.plugin.module_ov_openviking.client import OpenVikingError
from app.plugin.module_ov_tenant import service as tenant_service
from app.plugin.module_ov_tenant.model import Tenant
from app.plugin.module_ov_tenant.schema import TenantCreateRequest
from app.plugin.module_ov_user.model import KeyRecord, OVUserProfile
from app.plugin.module_ov_user.service import create_initial_team_admin
from app.scripts.ov_bootstrap import ensure_env_admin_profile
from app.utils.password_util import PwdUtil


def _auth(user: UserModel, tenant_id: int | None = None) -> AuthSchema:
    """用真实 sys_user 行构造认证对象：审计 actor_user_id / 密钥 issued_by 都是外键。

    用虚构 id 会让 record_audit 静默吞掉 FK 违规（审计消失）或触发 IntegrityError。
    """
    return AuthSchema(
        user=CoreUserSchema(id=user.id, username=user.username, name=user.name, is_superuser=True),
        ov_tenant_id=tenant_id,
    )


# ---------------------------------------------------------------------------
# 移植现网 test_tenant_service.py
# ---------------------------------------------------------------------------


async def test_list_tenants_counts_local_only(db: AsyncSession, make_tenant, make_user) -> None:
    t1 = await make_tenant(display_name="甲")
    t2 = await make_tenant(display_name="乙")
    suffix = uuid.uuid4().hex[:6]
    await make_user(f"a1-{suffix}", "Passw0rd!", tenant=t1, ov_user_id=f"a1-{suffix}", ov_role="user")
    await make_user(f"a2-{suffix}", "Passw0rd!", tenant=t1, ov_user_id=f"a2-{suffix}", ov_role="user")
    await make_user(f"b1-{suffix}", "Passw0rd!", tenant=t2, ov_user_id=f"b1-{suffix}", ov_role="user")

    # list_tenants 签名不含 OV 客户端：列表计数物理上无法触达 OV
    rows = await tenant_service.list_tenants(db, None)
    counts = {item.account_id: item.user_count for item in rows if item.account_id in {t1.ov_account_id, t2.ov_account_id}}
    assert counts == {t1.ov_account_id: 2, t2.ov_account_id: 1}


async def test_list_tenants_search(db: AsyncSession, make_tenant) -> None:
    token = uuid.uuid4().hex[:8]
    jiawu = await make_tenant(display_name=f"甲方{token}")
    beta = await make_tenant(display_name=f"Other-{token}")
    rows = await tenant_service.list_tenants(db, token)
    assert {item.account_id for item in rows} == {jiawu.ov_account_id, beta.ov_account_id}


async def test_detail_aggregates_ov_sections(db: AsyncSession, make_tenant) -> None:
    t = await make_tenant()

    class _OV:
        async def get_account(self, aid: str):
            assert aid == t.ov_account_id
            return {"account_id": t.ov_account_id, "state": "active"}

        async def get_configuration(self, aid: str):
            return {"retention": 30}

        async def get_settings(self, aid: str):
            return {"theme": "dark"}

    detail = await tenant_service.get_detail(db, _OV(), t.id)
    assert detail.account_id == t.ov_account_id
    assert detail.user_count == 0
    assert detail.ov_account == {"account_id": t.ov_account_id, "state": "active"}
    assert detail.configuration == {"retention": 30}
    assert detail.settings == {"theme": "dark"}
    assert detail.ov_error is None


async def test_detail_degrades_when_ov_down(db: AsyncSession, make_tenant) -> None:
    t = await make_tenant()

    class _OV:
        async def get_account(self, aid: str):
            raise OpenVikingError(502, "upstream down", "/account")

        async def get_configuration(self, aid: str):
            raise OpenVikingError(502, "upstream down", "/configuration")

        async def get_settings(self, aid: str):
            raise OpenVikingError(502, "upstream down", "/settings")

    detail = await tenant_service.get_detail(db, _OV(), t.id)
    assert detail.account_id == t.ov_account_id
    assert detail.ov_account is None
    assert detail.configuration is None
    assert detail.settings is None
    assert detail.ov_error


async def test_detail_missing_tenant_returns_none(db: AsyncSession) -> None:
    assert await tenant_service.get_detail(db, object(), 99999999) is None


async def test_update_local_fields(db: AsyncSession, make_tenant) -> None:
    t = await make_tenant()
    updated = await tenant_service.update_local(db, t.id, "新名称", "备注")
    assert updated.display_name == "新名称"
    assert updated.remark == "备注"
    assert await tenant_service.update_local(db, 99999999, "x", "y") is None


async def test_sync_reports_differences_and_stamps_time(db: AsyncSession, make_tenant, make_user) -> None:
    t = await make_tenant()
    suffix = uuid.uuid4().hex[:6]
    await make_user(f"alice-{suffix}", "Passw0rd!", tenant=t, ov_user_id=f"alice-{suffix}", ov_role="user")

    class _OV:
        async def list_users(self, aid: str):
            return {
                "users": [
                    {"user_id": f"alice-{suffix}", "role": "user"},
                    {"user_id": "ghost", "role": "admin"},
                ]
            }

    report = await tenant_service.sync_users(db, _OV(), t)
    assert report.ov_user_count == 2
    assert report.local_user_count == 1
    assert report.matched == 1
    assert [u.ov_user_id for u in report.missing_local] == ["ghost"]
    assert [u.ov_user_id for u in report.extra_local] == []
    await db.refresh(t)
    assert t.synced_at is not None


# ---------------------------------------------------------------------------
# M5 新交付：创建团队（含 OV 失败零写入）与删除
# ---------------------------------------------------------------------------


async def test_create_tenant_service_full_flow(db: AsyncSession, make_user) -> None:
    suffix = uuid.uuid4().hex[:8]
    account = f"svc-{suffix}"
    operator = await make_user(f"svc-op-{suffix}", "Passw0rd!", is_superuser=True)  # 审计/issued_by 外键需要真实行

    class _OV:
        def __init__(self) -> None:
            self.calls: list[tuple] = []

        async def create_account(self, account_id: str, admin_user_id: str, *, seed=None):
            self.calls.append(("create", account_id, admin_user_id, seed))
            return {"account_id": account_id, "admin_key": "ak-service-key-123456"}

    ov = _OV()
    payload = TenantCreateRequest(
        account_id=account,
        admin_user_id="boss",
        admin_username=f"svc-admin-{suffix}",
        admin_password="Svc#12345",
        display_name="服务团队",
        seed="seed-value",
    )
    result = await tenant_service.create_tenant(db, ov, _auth(operator), payload, ip="127.0.0.9")
    await db.commit()
    assert result.account_id == account
    assert result.key_provisioned is True
    assert ov.calls == [("create", account, "boss", "seed-value")]

    tenant = (await db.scalars(select(Tenant).where(Tenant.ov_account_id == account))).one()
    user = (await db.scalars(select(UserModel).where(UserModel.username == payload.admin_username))).one()
    profile = (await db.scalars(select(OVUserProfile).where(OVUserProfile.user_id == user.id))).one()
    rec = (await db.scalars(select(KeyRecord).where(KeyRecord.user_id == user.id))).one()
    assert result.team_admin_id == user.id
    assert profile.tenant_id == tenant.id and profile.ov_role == "admin"
    assert profile.must_change_password is True
    assert decrypt_secret(profile.ov_user_key_encrypted) == "ak-service-key-123456"
    assert rec.key_hint == "ak-servi" and rec.seed_used is True and rec.issued_by == operator.id
    # 审计 tenant_id 是操作者团队（超管为 None），按 action+target_id 定位
    created = (
        await db.scalars(select(AuditLog).where(AuditLog.action == "tenant.create", AuditLog.target_id == account))
    ).one()
    assert created.detail_json
    user_audit = (
        await db.scalars(
            select(AuditLog).where(AuditLog.action == "user.create", AuditLog.target_id == str(user.id))
        )
    ).one()
    assert user_audit.actor_name == operator.username


async def test_create_tenant_service_ov_failure_writes_nothing(db: AsyncSession, make_user) -> None:
    suffix = uuid.uuid4().hex[:8]
    account = f"svc-{suffix}"
    operator = await make_user(f"svc-fail-op-{suffix}", "Passw0rd!", is_superuser=True)

    class _OV:
        async def create_account(self, account_id: str, admin_user_id: str, *, seed=None):
            raise OpenVikingError(409, "account exists", "/api/v1/admin/accounts")

    payload = TenantCreateRequest(
        account_id=account,
        admin_user_id="boss",
        admin_username=f"svc-fail-{suffix}",
        admin_password="Svc#12345",
    )
    with pytest.raises(OpenVikingError):
        await tenant_service.create_tenant(db, _OV(), _auth(operator), payload, ip=None)
    assert (
        await db.scalar(select(func.count()).select_from(UserModel).where(UserModel.username == payload.admin_username))
    ) == 0


async def test_delete_tenant_service_deletes_users(db: AsyncSession, make_tenant, make_user) -> None:
    suffix = uuid.uuid4().hex[:6]
    t = await make_tenant()
    operator = await make_user(f"svc-del-op-{suffix}", "Passw0rd!", is_superuser=True)
    victim = await make_user(f"victim-{suffix}", "Passw0rd!", tenant=t, ov_user_id=f"victim-{suffix}", ov_role="user")

    class _OV:
        def __init__(self) -> None:
            self.deleted: list[str] = []

        async def delete_account(self, account_id: str):
            self.deleted.append(account_id)

    ov = _OV()
    await tenant_service.delete_tenant(db, ov, t.id, confirm=True, auth=_auth(operator), ip=None)
    assert ov.deleted == [t.ov_account_id]
    assert (await db.scalars(select(UserModel).where(UserModel.id == victim.id))).all() == []
    assert (await db.scalar(select(func.count()).select_from(OVUserProfile).where(OVUserProfile.tenant_id == t.id))) == 0


async def test_delete_tenant_service_records_fail_audit(db: AsyncSession, make_tenant, make_user) -> None:
    suffix = uuid.uuid4().hex[:6]
    t = await make_tenant()
    operator = await make_user(f"svc-fail-del-{suffix}", "Passw0rd!", is_superuser=True)

    class _OV:
        async def delete_account(self, account_id: str):
            raise OpenVikingError(403, "forbidden", "/api/v1/admin/accounts/x")

    with pytest.raises(OpenVikingError):
        await tenant_service.delete_tenant(db, _OV(), t.id, confirm=True, auth=_auth(operator), ip=None)
    await db.commit()  # 服务在透传前已提交 fail 审计
    fail_log = (
        await db.scalars(
            select(AuditLog).where(AuditLog.action == "tenant.delete.fail", AuditLog.target_id == t.ov_account_id)
        )
    ).one()
    assert fail_log.target_id == t.ov_account_id


# ---------------------------------------------------------------------------
# M5 新交付：create_initial_team_admin / ensure_env_admin_profile
# ---------------------------------------------------------------------------


async def test_create_initial_team_admin_without_key(db: AsyncSession, make_tenant) -> None:
    t = await make_tenant()
    username = f"init-admin-{uuid.uuid4().hex[:8]}"
    user = await create_initial_team_admin(
        db,
        tenant_id=t.id,
        username=username,
        password="Init#12345",
        ov_user_id="boss",
        admin_key=None,
    )
    await db.commit()
    profile = (await db.scalars(select(OVUserProfile).where(OVUserProfile.user_id == user.id))).one()
    assert profile.tenant_id == t.id
    assert profile.ov_role == "admin"
    assert profile.ov_user_id == "boss"
    assert profile.must_change_password is True
    assert profile.ov_user_key_encrypted is None
    assert user.status == 0
    assert user.name == username
    assert PwdUtil.verify_password("Init#12345", user.password) is True
    assert (await db.scalars(select(KeyRecord).where(KeyRecord.user_id == user.id))).all() == []


async def test_create_initial_team_admin_with_key(db: AsyncSession, make_tenant, make_user) -> None:
    t = await make_tenant()
    issuer = await make_user(f"issuer-{uuid.uuid4().hex[:8]}", "Iss#12345", is_superuser=True)
    user = await create_initial_team_admin(
        db,
        tenant_id=t.id,
        username=f"init-admin-key-{uuid.uuid4().hex[:8]}",
        password="Init#12345",
        ov_user_id="boss",
        admin_key="ak-initial-team-admin-key",
        seed_used=True,
        issued_by=issuer.id,  # 外键：签发人必须是真实 sys_user 行
    )
    await db.commit()
    profile = (await db.scalars(select(OVUserProfile).where(OVUserProfile.user_id == user.id))).one()
    assert decrypt_secret(profile.ov_user_key_encrypted) == "ak-initial-team-admin-key"
    rec = (await db.scalars(select(KeyRecord).where(KeyRecord.user_id == user.id))).one()
    assert rec.key_hint == "ak-initi"
    assert rec.seed_used is True
    assert rec.issued_by == issuer.id
    assert rec.key_kind == "admin"


async def test_ensure_env_admin_profile_is_idempotent(db: AsyncSession, make_user) -> None:
    suffix = uuid.uuid4().hex[:6]
    admin = await make_user(f"env-admin-{suffix}", "Env#12345", is_superuser=True)
    created = await ensure_env_admin_profile(db, admin.id)
    await db.commit()
    assert created is True
    profile = (await db.scalars(select(OVUserProfile).where(OVUserProfile.user_id == admin.id))).one()
    assert profile.tenant_id is None
    assert profile.ov_role is None
    assert profile.ov_user_id is None
    assert profile.must_change_password is False

    again = await ensure_env_admin_profile(db, admin.id)
    await db.commit()
    assert again is False
    count = await db.scalar(select(func.count()).select_from(OVUserProfile).where(OVUserProfile.user_id == admin.id))
    assert count == 1
