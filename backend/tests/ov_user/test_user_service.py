"""M6.3 服务层：团队隔离矩阵、建用户全链、开通、末位管理员守卫与补偿语义。

M9 播种前非超管过不了 FA 权限点门禁，三角色矩阵在服务层直接构造 ``AuthSchema`` 覆盖
（超管不限团队；team_admin 只能本团队普通成员；user 无管理权限；无团队的非超管 403）。
OV 侧用 :class:`_AdminAPI` 假件记录调用，不触真实网络。
"""

import uuid

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import CustomException
from app.modules.system.user.model import UserModel
from app.plugin.module_ov_audit.model import AuditLog
from app.plugin.module_ov_openviking.client import OpenVikingError
from app.plugin.module_ov_user import service
from app.plugin.module_ov_user.model import KeyRecord, OVUserProfile


class _AdminAPI:
    """OVAdminAPI 假件：按队列回放响应（异常原样抛出），记录全部调用。"""

    def __init__(self, responses=None) -> None:  # noqa: ANN001
        self.responses = list(responses or [])
        self.calls: list[tuple] = []

    async def _pop(self, *record: object) -> object:
        self.calls.append(record)
        value = self.responses.pop(0)
        if isinstance(value, Exception):
            raise value
        return value

    async def register_user(self, account_id, user_id, *, role="user", seed=None):  # noqa: ANN001, ANN201
        return await self._pop("register", account_id, user_id, role, seed)

    async def regenerate_key(self, account_id, user_id, *, seed=None):  # noqa: ANN001, ANN201
        return await self._pop("key", account_id, user_id, seed)

    async def set_role(self, account_id, user_id, role):  # noqa: ANN001, ANN201
        return await self._pop("role", account_id, user_id, role)

    async def delete_user(self, account_id, user_id):  # noqa: ANN001, ANN201
        return await self._pop("delete", account_id, user_id)

    async def list_users(self, account_id):  # noqa: ANN001, ANN201
        return await self._pop("list", account_id)


def _code(exc: CustomException) -> int:
    return exc.status_code


# ---------------------------------------------------------------------------
# 取数与团队隔离矩阵（get_target_scoped）
# ---------------------------------------------------------------------------


async def test_guard_matrix(db: AsyncSession, make_tenant, make_user, auth_factory) -> None:  # noqa: ANN001
    t1 = await make_tenant()
    t2 = await make_tenant()
    platform = await make_user(f"root-{uuid.uuid4().hex[:8]}", "Admin#12345", is_superuser=True)
    ta1 = await make_user(f"boss1-{uuid.uuid4().hex[:8]}", "Passw0rd!", tenant=t1, ov_user_id="boss1", ov_role="admin")
    ta2 = await make_user(f"boss2-{uuid.uuid4().hex[:8]}", "Passw0rd!", tenant=t2, ov_user_id="boss2", ov_role="admin")
    u1 = await make_user(f"alice-{uuid.uuid4().hex[:8]}", "Passw0rd!", tenant=t1, ov_user_id="alice", ov_role="user")

    super_auth = auth_factory(platform.id, is_superuser=True)
    target = await service.get_target_scoped(db, super_auth, u1.id)  # 超管不限团队
    assert target.user.id == u1.id

    ta_auth = auth_factory(ta1.id, ov_tenant_id=t1.id, ov_role="admin")
    assert (await service.get_target_scoped(db, ta_auth, u1.id)).user.id == u1.id  # 本团队普通成员

    with pytest.raises(CustomException) as e:  # 跨团队
        await service.get_target_scoped(db, ta_auth, ta2.id)
    assert _code(e.value) == 403
    with pytest.raises(CustomException) as e:  # 不能操作 team_admin 席位（含自己）
        await service.get_target_scoped(db, ta_auth, ta1.id)
    assert _code(e.value) == 403

    user_auth = auth_factory(u1.id, ov_tenant_id=t1.id, ov_role="user")
    with pytest.raises(CustomException) as e:
        await service.get_target_scoped(db, user_auth, u1.id)
    assert _code(e.value) == 403


async def test_service_get_target_missing_404(db: AsyncSession, make_user, auth_factory) -> None:  # noqa: ANN001
    chief = await make_user(f"root-{uuid.uuid4().hex[:8]}", "Admin#12345", is_superuser=True)
    with pytest.raises(CustomException) as e:
        await service.get_target_scoped(db, auth_factory(chief.id, is_superuser=True), 987654321)
    assert _code(e.value) == 404


async def test_service_list_scoping_team_admin_only_own_team(
    db: AsyncSession, make_tenant, make_user, auth_factory
) -> None:  # noqa: ANN001
    t1 = await make_tenant()
    t2 = await make_tenant()
    ta = await make_user(f"boss-{uuid.uuid4().hex[:8]}", "Passw0rd!", tenant=t1, ov_user_id="boss", ov_role="admin")
    await make_user(f"a1-{uuid.uuid4().hex[:8]}", "Passw0rd!", tenant=t1, ov_user_id="a1", ov_role="user")
    await make_user(f"b1-{uuid.uuid4().hex[:8]}", "Passw0rd!", tenant=t2, ov_user_id="b1", ov_role="user")

    auth = auth_factory(ta.id, ov_tenant_id=t1.id, ov_role="admin")
    items = await service.list_users(db, auth)
    assert {i.tenant_id for i in items} == {t1.id}  # 列表只返回本团队
    assert ta.username in {i.username for i in items}


async def test_service_list_superuser_sees_all_and_filters(
    db: AsyncSession, make_tenant, make_user, auth_factory
) -> None:  # noqa: ANN001
    t1 = await make_tenant()
    t2 = await make_tenant()
    chief = await make_user(f"root-{uuid.uuid4().hex[:8]}", "Admin#12345", is_superuser=True)
    marker = uuid.uuid4().hex[:6]
    a1 = await make_user(f"a1-{marker}", "Passw0rd!", tenant=t1, ov_user_id=f"a1-{marker}", ov_role="user")
    a2 = await make_user(f"a2-{marker}", "Passw0rd!", tenant=t1, ov_user_id=f"a2-{marker}", ov_role="user")
    await make_user(f"b1-{marker}", "Passw0rd!", tenant=t2, ov_user_id=f"b1-{marker}", ov_role="user")

    auth = auth_factory(chief.id, is_superuser=True)
    items = await service.list_users(db, auth, keyword=marker)
    assert {i.username for i in items} == {f"a1-{marker}", f"a2-{marker}", f"b1-{marker}"}
    items2 = await service.list_users(db, auth, tenant_id=t2.id)
    assert {i.tenant_id for i in items2} == {t2.id}
    assert all(i.id != a1.id and i.id != a2.id for i in items2)


async def test_service_list_rejects_non_superuser_without_tenant(
    db: AsyncSession, make_user, auth_factory
) -> None:  # noqa: ANN001
    lonely = await make_user(f"lonely-{uuid.uuid4().hex[:8]}", "Passw0rd!")
    with pytest.raises(CustomException) as e:
        await service.list_users(db, auth_factory(lonely.id, ov_role="user"))
    assert _code(e.value) == 403


# ---------------------------------------------------------------------------
# 建用户（create_user）
# ---------------------------------------------------------------------------


async def test_service_create_user_happy_path(db: AsyncSession, make_tenant, make_user, auth_factory) -> None:  # noqa: ANN001
    chief = await make_user(f"root-{uuid.uuid4().hex[:8]}", "Admin#12345", is_superuser=True)
    tenant = await make_tenant()
    ov = _AdminAPI([{"user_id": "carol"}, {"key": "user-key-1234567890"}])
    from app.plugin.module_ov_user.schema import OVUserCreateRequest

    payload = OVUserCreateRequest(username=f"carol-{uuid.uuid4().hex[:8]}", password="Carol#1234", tenant_id=tenant.id)
    target = await service.create_user(db, ov, auth_factory(chief.id, is_superuser=True), payload, ip=None)
    assert target.user.status == 0
    assert target.profile.must_change_password is True
    assert target.profile.ov_user_id == payload.username
    assert target.profile.ov_role == "user"
    assert target.profile.ov_user_key_encrypted is not None
    assert ov.calls[0] == ("register", tenant.ov_account_id, payload.username, "user", None)
    assert ov.calls[1][0] == "key"
    rec = (await db.scalars(select(KeyRecord).where(KeyRecord.user_id == target.user.id))).one()
    assert rec.is_current is True
    assert rec.key_hint == "user-key"[:8]
    assert rec.seed_used is False
    assert rec.key_kind == "user"
    log = (
        await db.scalars(
            select(AuditLog).where(AuditLog.action == "user.create", AuditLog.target_id == str(target.user.id))
        )
    ).one()
    assert log.actor_user_id == chief.id


async def test_service_register_response_with_key_skips_second_call(
    db: AsyncSession, make_tenant, make_user, auth_factory
) -> None:  # noqa: ANN001
    chief = await make_user(f"root-{uuid.uuid4().hex[:8]}", "Admin#12345", is_superuser=True)
    tenant = await make_tenant()
    ov = _AdminAPI([{"user_id": "dave", "key": "dave-key-12345678"}])
    from app.plugin.module_ov_user.schema import OVUserCreateRequest

    payload = OVUserCreateRequest(username=f"dave-{uuid.uuid4().hex[:8]}", password="Dave#12345", tenant_id=tenant.id)
    await service.create_user(db, ov, auth_factory(chief.id, is_superuser=True), payload, ip=None)
    assert len(ov.calls) == 1  # 注册响应直带 key，免签发调用


async def test_service_team_admin_forced_to_own_tenant(
    db: AsyncSession, make_tenant, make_user, auth_factory
) -> None:  # noqa: ANN001
    t1 = await make_tenant()
    t2 = await make_tenant()
    ta = await make_user(f"boss-{uuid.uuid4().hex[:8]}", "Passw0rd!", tenant=t1, ov_user_id="boss", ov_role="admin")
    ov = _AdminAPI([{"user_id": "x"}, {"key": "x-key-1234567890"}])
    from app.plugin.module_ov_user.schema import OVUserCreateRequest

    auth = auth_factory(ta.id, ov_tenant_id=t1.id, ov_role="admin")
    with pytest.raises(CustomException) as e:
        await service.create_user(
            db, ov, auth, OVUserCreateRequest(username=f"x-{uuid.uuid4().hex[:6]}", password="Xxxx#12345", tenant_id=t2.id, role="team_admin"), ip=None
        )
    assert _code(e.value) == 403

    name = f"x-{uuid.uuid4().hex[:8]}"
    target = await service.create_user(db, ov, auth, OVUserCreateRequest(username=name, password="Xxxx#12345", tenant_id=t2.id), ip=None)
    assert target.profile.tenant_id == t1.id  # 传别的 tenant_id 被强制为本团队
    assert ov.calls[0][1] == t1.ov_account_id


async def test_service_duplicate_username_and_ov_user_conflict(
    db: AsyncSession, make_tenant, make_user, auth_factory
) -> None:  # noqa: ANN001
    chief = await make_user(f"root-{uuid.uuid4().hex[:8]}", "Admin#12345", is_superuser=True)
    tenant = await make_tenant()
    existing = f"carol-{uuid.uuid4().hex[:8]}"
    await make_user(existing, "Carol#1234", tenant=tenant, ov_user_id=existing, ov_role="user")
    ov = _AdminAPI()
    from app.plugin.module_ov_user.schema import OVUserCreateRequest

    auth = auth_factory(chief.id, is_superuser=True)
    with pytest.raises(CustomException) as e:
        await service.create_user(db, ov, auth, OVUserCreateRequest(username=existing, password="Carol#1234", tenant_id=tenant.id), ip=None)
    assert _code(e.value) == 409
    with pytest.raises(CustomException) as e:
        await service.create_user(
            db,
            ov,
            auth,
            OVUserCreateRequest(username=f"carol2-{uuid.uuid4().hex[:6]}", password="Carol#1234", tenant_id=tenant.id, ov_user_id=existing),
            ip=None,
        )
    assert _code(e.value) == 409
    assert ov.calls == []  # 唯一冲突在触达 OV 之前拦截


async def test_service_admin_without_tenant_creates_unprovisioned_local(
    db: AsyncSession, make_user, auth_factory
) -> None:  # noqa: ANN001
    chief = await make_user(f"root-{uuid.uuid4().hex[:8]}", "Admin#12345", is_superuser=True)
    ov = _AdminAPI()
    from app.plugin.module_ov_user.schema import OVUserCreateRequest

    name = f"lonely-{uuid.uuid4().hex[:8]}"
    target = await service.create_user(db, ov, auth_factory(chief.id, is_superuser=True), OVUserCreateRequest(username=name, password="Lonely#1234"), ip=None)
    assert target.profile.tenant_id is None
    assert target.profile.ov_user_id is None
    assert target.role == "user"
    assert target.user.status == 0  # 可登录
    assert target.profile.must_change_password is True
    assert target.profile.ov_user_key_encrypted is None
    assert ov.calls == []  # 不触 OV
    log = (
        await db.scalars(
            select(AuditLog).where(AuditLog.action == "user.create", AuditLog.target_id == str(target.user.id))
        )
    ).one()
    assert '"unprovisioned": true' in (log.detail_json or "").lower()


async def test_service_key_issue_failure_leaves_inactive_half_product(
    db: AsyncSession, make_tenant, make_user, auth_factory
) -> None:  # noqa: ANN001
    chief = await make_user(f"root-{uuid.uuid4().hex[:8]}", "Admin#12345", is_superuser=True)
    tenant = await make_tenant()
    ov = _AdminAPI([{"user_id": "erin"}, OpenVikingError(500, "boom", "/key")])
    from app.plugin.module_ov_user.schema import OVUserCreateRequest

    name = f"erin-{uuid.uuid4().hex[:8]}"
    with pytest.raises(CustomException) as e:
        await service.create_user(db, ov, auth_factory(chief.id, is_superuser=True), OVUserCreateRequest(username=name, password="Erin#12345", tenant_id=tenant.id), ip=None)
    assert _code(e.value) == 502
    row = (await db.scalars(select(UserModel).where(UserModel.username == name))).one()
    assert row.status == 1  # 半成品：停用
    profile = (await db.scalars(select(OVUserProfile).where(OVUserProfile.user_id == row.id))).one()
    assert profile.ov_user_id == name
    assert profile.ov_user_key_encrypted is None
    assert (await db.scalars(select(KeyRecord).where(KeyRecord.user_id == row.id))).all() == []
    fail_log = (
        (await db.scalars(select(AuditLog).where(AuditLog.action == "user.key.issue_failed"))).all()[-1]
    )
    assert '"ov_user_id"' in (fail_log.detail_json or "") and name in (fail_log.detail_json or "")


async def test_create_user_local_failure_compensates(
    test_client,  # noqa: ANN001 - 夹具类型来自根 conftest
    db: AsyncSession,
    make_tenant,
    auth_headers: dict[str, str],
    ov_calls,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # noqa: ANN001
    """OV 成功后本地写失败：回滚半成品、独立会话落 fail 审计、500 补偿文案（DEC-058 §10.1）。

    经 API 驱动（与 ov_domain 的同款用例一致）：补偿逻辑在请求事务内打开独立短会话，
    PG 下共享引擎连接绑定 TestClient 的 portal 循环，服务层直调会在测试循环拿到
    「别的循环」的连接（M5 报告 §5.1-1），故不走服务层直调。
    """
    from sqlalchemy.exc import IntegrityError

    tenant = await make_tenant()
    account = tenant.ov_account_id
    ov_calls["responses"].append((200, {"user_id": "zed", "key": "zed-key-12345678"}))

    async def _boom(*args, **kwargs):  # noqa: ANN001, ANN003
        raise IntegrityError("INSERT INTO sys_user ...", {}, Exception("db down"))

    monkeypatch.setattr(service, "_store_fresh_key", _boom)
    name = f"zed-{uuid.uuid4().hex[:8]}"
    r = test_client.post("/ov_user", json={"username": name, "password": "Zed#12345", "tenant_id": tenant.id}, headers=auth_headers)
    assert r.status_code == 500, r.text
    body = r.json()
    assert body["success"] is False
    assert "本地记录失败" in body["msg"]
    rows = (await db.scalars(select(UserModel).where(UserModel.username == name))).all()
    assert rows == []  # 半成品已回滚
    log = (
        await db.scalars(select(AuditLog).where(AuditLog.action == "user.create.fail", AuditLog.target_id == name))
    ).one()
    assert account in (log.detail_json or "")
    assert [c for c in ov_calls["calls"] if c["method"] == "POST" and c["path"].endswith("/users")]  # OV 注册确实成功过


# ---------------------------------------------------------------------------
# 末位平台管理员守卫（种子 super/admin 在同一事务内停用、不提交，结束后回滚）
# ---------------------------------------------------------------------------


async def _deactivate_other_superadmins(db: AsyncSession, exclude_id: int) -> None:
    """停用除 exclude_id 外的全部超管（含种子 super/admin 与历史测试建的超管）。

    不提交：守卫查询在同一事务内可见，测试结束 rollback 恢复共享库状态。
    注意：调用后不得再执行任何会 commit 的操作（make_user 等）。
    """
    await db.execute(
        update(UserModel).where(UserModel.is_superuser.is_(True), UserModel.id != exclude_id).values(status=1)
    )


async def test_service_cannot_disable_last_active_platform_admin(
    db: AsyncSession, make_user, auth_factory, redis_conn
) -> None:  # noqa: ANN001
    """服务层直接构造（API 路径上自我保护先拦截，无法触达该守卫）。"""
    actor = await make_user(f"chief-{uuid.uuid4().hex[:8]}", "Admin#12345", is_superuser=True, active=False)
    last = await make_user(f"last-{uuid.uuid4().hex[:8]}", "Admin#12345", is_superuser=True)
    await _deactivate_other_superadmins(db, exclude_id=last.id)  # last 成为唯一活跃平台管理员
    auth = auth_factory(actor.id, is_superuser=True)
    target = await service.get_target_scoped(db, auth, last.id)
    with pytest.raises(CustomException) as e:
        await service.set_enabled(db, auth, target, False, redis=redis_conn, ip=None)
    assert _code(e.value) == 409
    assert "最后一个平台管理员不可禁用" in e.value.msg
    await db.rollback()  # 丢弃种子停用，恢复共享库状态


async def test_service_delete_cannot_remove_last_active_platform_admin(
    db: AsyncSession, make_user, auth_factory
) -> None:  # noqa: ANN001
    last = await make_user(f"last-{uuid.uuid4().hex[:8]}", "Admin#12345", is_superuser=True)
    # 无团队的 team_admin（对齐现网怪癖：None != None 不触发跨团队 403，可触达平台管理员守卫）
    actor = await make_user(f"boss-{uuid.uuid4().hex[:8]}", "Passw0rd!", ov_role="admin")
    await _deactivate_other_superadmins(db, exclude_id=last.id)  # 此后不得再 commit
    auth = auth_factory(actor.id, ov_tenant_id=None, ov_role="admin")
    target = await service.get_target_scoped(db, auth, last.id)
    with pytest.raises(CustomException) as e:
        await service.delete_user(db, _AdminAPI(), auth, target, redis=None, ip=None)
    assert _code(e.value) == 409
    assert "最后一个平台管理员不可删除" in e.value.msg
    await db.rollback()


# ---------------------------------------------------------------------------
# 开通（provision_user）
# ---------------------------------------------------------------------------


async def test_service_provision_requires_platform_admin(db: AsyncSession, make_tenant, make_user, auth_factory) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    ta = await make_user(f"boss-{uuid.uuid4().hex[:8]}", "Passw0rd!", tenant=tenant, ov_user_id="boss", ov_role="admin")
    jit = await make_user(f"zhangsan-{uuid.uuid4().hex[:8]}", "Passw0rd!")
    from app.plugin.module_ov_user.schema import OVUserProvisionRequest

    with pytest.raises(CustomException) as e:
        await service.provision_user(db, _AdminAPI(), auth_factory(ta.id, ov_tenant_id=tenant.id, ov_role="admin"), await service.get_target_scoped(db, auth_factory(ta.id, ov_tenant_id=tenant.id, ov_role="admin"), jit.id), OVUserProvisionRequest(tenant_id=tenant.id), ip=None)
    assert _code(e.value) == 403


async def test_service_provision_explicit_ov_user_id_and_seed(db: AsyncSession, make_tenant, make_user, auth_factory) -> None:  # noqa: ANN001
    chief = await make_user(f"root-{uuid.uuid4().hex[:8]}", "Admin#12345", is_superuser=True)
    tenant = await make_tenant()
    jit = await make_user(f"zhangsan-{uuid.uuid4().hex[:8]}", "Passw0rd!", must_change_password=True)
    ov = _AdminAPI([{"user_id": "zsan"}, {"key": "seed-key-12345678"}])
    from app.plugin.module_ov_user.schema import OVUserProvisionRequest

    auth = auth_factory(chief.id, is_superuser=True)
    target = await service.provision_user(db, ov, auth, await service.get_target_scoped(db, auth, jit.id), OVUserProvisionRequest(tenant_id=tenant.id, role="team_admin", ov_user_id="zsan", seed="s3cret-seed"), ip=None)
    assert target.profile.tenant_id == tenant.id
    assert target.profile.ov_role == "admin"
    assert target.profile.ov_user_id == "zsan"
    assert target.role == "team_admin"
    assert target.user.status == 0  # 签发完成即恢复启用
    rec = (await db.scalars(select(KeyRecord).where(KeyRecord.user_id == jit.id))).one()
    assert rec.seed_used is True
    assert rec.key_kind == "admin"
    log = (await db.scalars(select(AuditLog).where(AuditLog.action == "user.provision"))).all()[-1]
    assert '"seed_used": true' in (log.detail_json or "").lower()


async def test_service_provision_rejects_duplicate_ov_user_id(db: AsyncSession, make_tenant, make_user, auth_factory) -> None:  # noqa: ANN001
    chief = await make_user(f"root-{uuid.uuid4().hex[:8]}", "Admin#12345", is_superuser=True)
    tenant = await make_tenant()
    await make_user(f"alice-{uuid.uuid4().hex[:8]}", "Passw0rd!", tenant=tenant, ov_user_id="taken", ov_role="user")
    jit = await make_user(f"zhangsan-{uuid.uuid4().hex[:8]}", "Passw0rd!")
    ov = _AdminAPI()
    from app.plugin.module_ov_user.schema import OVUserProvisionRequest

    auth = auth_factory(chief.id, is_superuser=True)
    with pytest.raises(CustomException) as e:
        await service.provision_user(db, ov, auth, await service.get_target_scoped(db, auth, jit.id), OVUserProvisionRequest(tenant_id=tenant.id, ov_user_id="taken"), ip=None)
    assert _code(e.value) == 409
    assert ov.calls == []


async def test_service_team_admin_cross_team_reset_403(db: AsyncSession, make_tenant, make_user, auth_factory) -> None:  # noqa: ANN001
    t1 = await make_tenant()
    t2 = await make_tenant()
    ta = await make_user(f"boss-{uuid.uuid4().hex[:8]}", "Passw0rd!", tenant=t1, ov_user_id="boss", ov_role="admin")
    u2 = await make_user(f"b1-{uuid.uuid4().hex[:8]}", "Passw0rd!", tenant=t2, ov_user_id="b1", ov_role="user")
    from app.plugin.module_ov_user.schema import OVUserResetPasswordRequest

    with pytest.raises(CustomException) as e:
        await service.reset_password(
            db,
            _AdminAPI(),
            auth_factory(ta.id, ov_tenant_id=t1.id, ov_role="admin"),
            await service.get_target_scoped(db, auth_factory(ta.id, ov_tenant_id=t1.id, ov_role="admin"), u2.id),
            payload=OVUserResetPasswordRequest(new_password="New#123456"),
            ip=None,
        )
    assert _code(e.value) == 403


async def test_service_team_admin_disable_seat_403(db: AsyncSession, make_tenant, make_user, auth_factory) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    ta = await make_user(f"boss-{uuid.uuid4().hex[:8]}", "Passw0rd!", tenant=tenant, ov_user_id="boss", ov_role="admin")
    with pytest.raises(CustomException) as e:
        await service.get_target_scoped(db, auth_factory(ta.id, ov_tenant_id=tenant.id, ov_role="admin"), ta.id)
    assert _code(e.value) == 403


async def test_service_team_admin_regenerate_does_not_revive_disabled_member(
    db: AsyncSession, make_tenant, make_user, auth_factory
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    ta = await make_user(f"boss-{uuid.uuid4().hex[:8]}", "Passw0rd!", tenant=tenant, ov_user_id="boss", ov_role="admin")
    u = await make_user(
        f"alice-{uuid.uuid4().hex[:8]}", "Passw0rd!", tenant=tenant, ov_user_id="alice", ov_role="user", ov_key="old-key-1234567", active=False
    )
    ov = _AdminAPI([{"key": "new-key-76543210"}])
    auth = auth_factory(ta.id, ov_tenant_id=tenant.id, ov_role="admin")
    await service.rotate_user_key(db, ov, auth, await service.get_target_scoped(db, auth, u.id), seed=None, ip=None)
    fresh = (await db.scalars(select(OVUserProfile).where(OVUserProfile.user_id == u.id))).one()
    from app.core.ov_crypto import decrypt_secret

    assert decrypt_secret(fresh.ov_user_key_encrypted) == "new-key-76543210"
    row = (await db.scalars(select(UserModel).where(UserModel.id == u.id))).one()
    assert row.status == 1  # 正常停用账号重签不改变启用位（USER-5）


async def test_service_team_admin_deletes_own_member(db: AsyncSession, make_tenant, make_user, auth_factory, redis_conn) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    ta = await make_user(f"boss-{uuid.uuid4().hex[:8]}", "Passw0rd!", tenant=tenant, ov_user_id="boss", ov_role="admin")
    member = await make_user(f"alice-{uuid.uuid4().hex[:8]}", "Passw0rd!", tenant=tenant, ov_user_id="alice", ov_role="user")
    ov = _AdminAPI([{"status": "ok"}])
    auth = auth_factory(ta.id, ov_tenant_id=tenant.id, ov_role="admin")
    await service.delete_user(db, ov, auth, await service.get_target_scoped(db, auth, member.id), redis=redis_conn, ip=None)
    rows = (await db.scalars(select(UserModel).where(UserModel.id == member.id))).all()
    assert rows == []
    assert ov.calls and ov.calls[0][0] == "delete"
