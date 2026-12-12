"""M7 服务层：打码规则、视图组装、揭露审计、自助重签（对账表 #26–#29）。

现网 ``tests/test_credentials.py`` 逐条移植（对照表见 task-M7-report.md）；三角色矩阵直接
构造 ``AuthSchema``（M9 播种前非超管过不了 FA 权限点门禁，M6 同款纪律）。文案口径：

- 「未绑 OV 身份」409 = M6 统一口径「该账号没有 OpenViking 身份」（三连判）；
- 「未托管」409 沿用现网文案「凭证尚未托管，请先重签 key」。

审计断言一律 ``action + target_id`` 联合定位（M6 报告 §8-8）。
"""

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.setting import settings
from app.core.exceptions import CustomException
from app.core.ov_crypto import decrypt_secret
from app.plugin.module_ov_audit.model import AuditLog
from app.plugin.module_ov_credential import service
from app.plugin.module_ov_openviking.client import OpenVikingError
from app.plugin.module_ov_user.model import KeyRecord, OVUserProfile


def _u(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _code(exc: CustomException) -> int:
    return exc.status_code


async def _audit_rows(db: AsyncSession, action: str, target_id: str) -> list[AuditLog]:
    """审计行按 ``action + target_id`` 联合定位（共享库纪律）。"""
    return list(
        (await db.scalars(select(AuditLog).where(AuditLog.action == action, AuditLog.target_id == target_id))).all()
    )


# ---------------------------------------------------------------------------
# 打码规则（现网 test_mask_rules 逐字移植）
# ---------------------------------------------------------------------------


def test_mask_rules() -> None:
    assert service.mask_key("1234567890abcd") == "1234" + "*" * 6 + "abcd"  # 14 位：留 4/4
    assert service.mask_key("12345678") == "*" * 8  # <=8 全打码
    assert service.mask_key("123456789") == "1234*6789"  # 9 位：1 颗星（末 4 位 6789）
    assert service.mask_key("x" * 30) == "xxxx" + "*" * 12 + "xxxx"  # 星号上限 12


# ---------------------------------------------------------------------------
# 打码视图（GET /ov_credential，#26）
# ---------------------------------------------------------------------------


async def test_credential_view_masked(
    db: AsyncSession, make_tenant, make_user, auth_factory
) -> None:  # noqa: ANN001
    """现网 test_credential_view_masked：视图只含打码值，明文不出现在任何字段。"""
    tenant = await make_tenant()
    username = _u("alice")
    user = await make_user(
        username, "Passw0rd!", tenant=tenant, ov_user_id=username, ov_role="user", ov_key="ov-secret-key-1234567"
    )
    db.add(
        KeyRecord(
            tenant_id=tenant.id, user_id=user.id, ov_user_id=username, key_kind="user", key_hint="ov-secre", seed_used=False
        )
    )
    await db.commit()
    auth = auth_factory(user.id, username, ov_tenant_id=tenant.id, ov_role="user")
    view = await service.get_view(db, auth)
    assert view.endpoint == settings.OPENVIKING_BASE_URL
    assert view.account_id == tenant.ov_account_id
    assert view.ov_user_id == username
    assert view.has_key is True
    assert "ov-secret-key-1234567" not in str(view.model_dump())
    assert view.key_masked == "ov-s" + "*" * 12 + "4567"
    assert view.key_hint == "ov-secre"
    assert view.seed_used is False


async def test_platform_admin_unbound_view_409(
    db: AsyncSession, make_user, auth_factory
) -> None:  # noqa: ANN001
    """现网 test_platform_admin_credentials_conflict：无档案行（未绑 OV）的平台管理员 409。

    文案按 M6 统一口径（简报明文要求），不再沿用现网「当前账号未绑定 OpenViking 身份」。
    """
    username = _u("rootadmin")
    user = await make_user(username, "Admin#12345", is_superuser=True)
    auth = auth_factory(user.id, username, is_superuser=True)
    with pytest.raises(CustomException) as e:
        await service.get_view(db, auth)
    assert _code(e.value) == 409
    assert e.value.msg == "该账号没有 OpenViking 身份"


async def test_unprovisioned_profile_row_view_409(
    db: AsyncSession, make_user, auth_factory
) -> None:  # noqa: ANN001
    """两段式开通前的档案行（tenant/ov 字段全空）与无档案行同口径 409。"""
    username = _u("dave")
    user = await make_user(username, "Dave#12345", must_change_password=True)  # 裸档案行
    auth = auth_factory(user.id, username)
    with pytest.raises(CustomException) as e:
        await service.get_view(db, auth)
    assert _code(e.value) == 409
    assert e.value.msg == "该账号没有 OpenViking 身份"


async def test_pending_key_view_shape(
    db: AsyncSession, make_tenant, make_user, auth_factory
) -> None:  # noqa: ANN001
    """现网 test_pending_key_view_shape：已绑身份但未托管 key —— has_key=False、key_masked=None。"""
    tenant = await make_tenant()
    username = _u("boss")
    user = await make_user(username, "Passw0rd!", tenant=tenant, ov_user_id=username, ov_role="admin")
    auth = auth_factory(user.id, username, ov_tenant_id=tenant.id, ov_role="admin")
    view = await service.get_view(db, auth)
    assert view.has_key is False
    assert view.key_masked is None
    assert view.key_hint is None
    assert view.seed_used is False
    assert view.key_synced_at is None


# ---------------------------------------------------------------------------
# 显式揭露 / 复制（#27 / #28）
# ---------------------------------------------------------------------------


async def test_reveal_and_copy_return_plaintext_with_distinct_audit(
    db: AsyncSession, make_tenant, make_user, auth_factory
) -> None:  # noqa: ANN001
    """现网 test_reveal_and_copy_return_plaintext_with_distinct_audit：明文返回 + key.view/key.copy 各一条。"""
    tenant = await make_tenant()
    username = _u("alice")
    user = await make_user(
        username, "Passw0rd!", tenant=tenant, ov_user_id=username, ov_role="user", ov_key="ov-secret-key-1234567"
    )
    auth = auth_factory(user.id, username, ov_tenant_id=tenant.id, ov_role="user")
    revealed = await service.expose(db, auth, "key.view", ip="10.0.0.8")
    assert revealed.key == "ov-secret-key-1234567"
    copied = await service.expose(db, auth, "key.copy", ip="10.0.0.8")
    assert copied.key == "ov-secret-key-1234567"
    # 揭露/复制响应是打码视图的扩展：打码字段仍在
    assert revealed.key_masked == "ov-s" + "*" * 12 + "4567"
    view_rows = await _audit_rows(db, "key.view", str(user.id))
    copy_rows = await _audit_rows(db, "key.copy", str(user.id))
    assert len(view_rows) == 1
    assert len(copy_rows) == 1
    assert view_rows[0].detail_json is None  # detail 不含任何 key 材料
    assert copy_rows[0].detail_json is None
    assert copy_rows[0].target_type == "dashboard_user"
    assert copy_rows[0].ip == "10.0.0.8"


async def test_reveal_pending_conflict(
    db: AsyncSession, make_tenant, make_user, auth_factory
) -> None:  # noqa: ANN001
    """现网 test_reveal_pending_conflict：已绑身份未托管 key —— 409 沿用现网文案。"""
    tenant = await make_tenant()
    username = _u("boss")
    user = await make_user(username, "Passw0rd!", tenant=tenant, ov_user_id=username, ov_role="admin")
    auth = auth_factory(user.id, username, ov_tenant_id=tenant.id, ov_role="admin")
    with pytest.raises(CustomException) as e:
        await service.expose(db, auth, "key.view", ip=None)
    assert _code(e.value) == 409
    assert e.value.msg == "凭证尚未托管，请先重签 key"


async def test_audit_detail_never_contains_key_material(
    db: AsyncSession, make_tenant, make_user, auth_factory, admin_fake
) -> None:  # noqa: ANN001
    """三动作审计的 detail 恒不含明文 key / 密文（本域硬红线）。"""
    tenant = await make_tenant()
    username = _u("alice")
    user = await make_user(
        username, "Passw0rd!", tenant=tenant, ov_user_id=username, ov_role="user", ov_key="audit-leak-check-key-99"
    )
    auth = auth_factory(user.id, username, ov_tenant_id=tenant.id, ov_role="user")
    await service.expose(db, auth, "key.view", ip=None)
    await service.expose(db, auth, "key.copy", ip=None)
    admin_fake.responses.append({"key": "audit-new-key-8888"})
    await service.regenerate_self(db, admin_fake, auth, None, ip=None)
    for action in ("key.view", "key.copy", "key.regenerate"):
        for row in await _audit_rows(db, action, str(user.id)):
            blob = row.detail_json or ""
            assert "audit-leak-check-key-99" not in blob
            assert "audit-new-key-8888" not in blob
            assert "ov_user_key_encrypted" not in blob


# ---------------------------------------------------------------------------
# 自助重签（#29）
# ---------------------------------------------------------------------------


async def test_self_regenerate_rotates(
    db: AsyncSession, make_tenant, make_user, auth_factory, admin_fake
) -> None:  # noqa: ANN001
    """现网 test_self_regenerate_rotates：新明文进响应、密文与 record 轮转、审计 key.regenerate。"""
    tenant = await make_tenant()
    username = _u("alice")
    user = await make_user(
        username, "Passw0rd!", tenant=tenant, ov_user_id=username, ov_role="user", ov_key="old-key-12345678"
    )
    db.add(
        KeyRecord(tenant_id=tenant.id, user_id=user.id, ov_user_id=username, key_kind="user", key_hint="old-key-")
    )
    await db.commit()
    admin_fake.responses.append({"key": "brand-new-key-9999"})
    auth = auth_factory(user.id, username, ov_tenant_id=tenant.id, ov_role="user")
    revealed = await service.regenerate_self(db, admin_fake, auth, "mine", ip="10.0.0.9")
    assert revealed.key == "brand-new-key-9999"
    assert revealed.seed_used is True
    profile = (await db.scalars(select(OVUserProfile).where(OVUserProfile.user_id == user.id))).one()
    assert decrypt_secret(profile.ov_user_key_encrypted) == "brand-new-key-9999"
    recs = (await db.scalars(select(KeyRecord).where(KeyRecord.user_id == user.id).order_by(KeyRecord.id))).all()
    assert [r.is_current for r in recs] == [False, True]  # 部分唯一索引下翻转 current
    assert recs[-1].key_hint == "brand-ne"
    rows = await _audit_rows(db, "key.regenerate", str(user.id))
    assert len(rows) == 1
    assert rows[0].detail_json is not None
    assert "brand-new-key-9999" not in rows[0].detail_json  # 审计不含明文
    assert admin_fake.calls == [("key", tenant.ov_account_id, username, "mine")]


async def test_self_regenerate_without_seed(
    db: AsyncSession, make_tenant, make_user, auth_factory, admin_fake
) -> None:  # noqa: ANN001
    """seed 缺省（前端口径 ``seed: null``）：OV 调用不带 seed、seed_used=False。"""
    tenant = await make_tenant()
    username = _u("alice")
    user = await make_user(
        username, "Passw0rd!", tenant=tenant, ov_user_id=username, ov_role="user", ov_key="old-key-12345678"
    )
    await db.commit()
    admin_fake.responses.append({"key": "seedless-key-123"})
    auth = auth_factory(user.id, username, ov_tenant_id=tenant.id, ov_role="user")
    revealed = await service.regenerate_self(db, admin_fake, auth, None, ip=None)
    assert revealed.key == "seedless-key-123"
    assert revealed.seed_used is False
    assert admin_fake.calls == [("key", tenant.ov_account_id, username, None)]


async def test_self_regenerate_ov_failure_keeps_old(
    db: AsyncSession, make_tenant, make_user, auth_factory, admin_fake
) -> None:  # noqa: ANN001
    """现网 test_self_regenerate_ov_failure_keeps_old：OV 失败透传、本地密文不动、无成功审计。"""
    tenant = await make_tenant()
    username = _u("alice")
    user = await make_user(
        username, "Passw0rd!", tenant=tenant, ov_user_id=username, ov_role="user", ov_key="old-key-12345678"
    )
    await db.commit()
    admin_fake.responses.append(OpenVikingError(500, "boom", "/key"))
    auth = auth_factory(user.id, username, ov_tenant_id=tenant.id, ov_role="user")
    with pytest.raises(OpenVikingError):
        await service.regenerate_self(db, admin_fake, auth, None, ip=None)
    profile = (await db.scalars(select(OVUserProfile).where(OVUserProfile.user_id == user.id))).one()
    assert decrypt_secret(profile.ov_user_key_encrypted) == "old-key-12345678"
    assert await _audit_rows(db, "key.regenerate", str(user.id)) == []


async def test_self_regenerate_unprovisioned_409(
    db: AsyncSession, make_user, auth_factory, admin_fake
) -> None:  # noqa: ANN001
    """M6 对照表 ``test_regenerate_own_key_unprovisioned_409``：未开通用户自助重签 409 且零 OV 调用。

    未开通（裸档案行）用户过不了 FA 改密门禁外的权限门禁前先在本服务层三连判拦下；
    M9 播种前 API 层非超管一律 403，本矩阵行为以服务层锁定。
    """
    username = _u("dave")
    user = await make_user(username, "Dave#12345", must_change_password=True)  # 裸档案行
    auth = auth_factory(user.id, username)
    with pytest.raises(CustomException) as e:
        await service.regenerate_self(db, admin_fake, auth, None, ip=None)
    assert _code(e.value) == 409
    assert e.value.msg == "该账号没有 OpenViking 身份"
    assert admin_fake.calls == []


async def test_self_regenerate_env_admin_403(
    db: AsyncSession, make_user, auth_factory, admin_fake, env_admin_username
) -> None:  # noqa: ANN001
    """``.env`` 超管自助重签 403（rotate_user_key 既有守卫，pre-fa 同款）。"""
    user = await make_user(env_admin_username, "Env#12345", is_superuser=True)
    auth = auth_factory(user.id, env_admin_username, is_superuser=True)
    with pytest.raises(CustomException) as e:
        await service.regenerate_self(db, admin_fake, auth, None, ip=None)
    assert _code(e.value) == 403
    assert admin_fake.calls == []
