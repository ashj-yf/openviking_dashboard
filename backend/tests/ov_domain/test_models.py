"""M5.2 OV 域 4 张表：列、索引、约束与外键行为（SQLite 级联/置空）。

移植现网 ``tests/test_models.py`` 与 ``tests/test_key_records.py`` 的全部用例，
并按 FA 基座调整实体（dashboard_users → sys_user + ov_user_profile）。
"""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import UniqueConstraint, func, select, text
from sqlalchemy.exc import IntegrityError

from app.config.setting import settings
from app.core.database import async_engine
from app.core.ov_crypto import decrypt_secret, encrypt_secret
from app.modules.system.user.model import UserModel
from app.plugin.module_ov_audit.model import AuditLog
from app.plugin.module_ov_tenant.model import Tenant
from app.plugin.module_ov_user.model import KeyRecord, OVUserProfile

OV_MODELS = (Tenant, OVUserProfile, KeyRecord, AuditLog)


# ---------------------------------------------------------------------------
# 表结构与索引（不经数据库，直接断言映射元数据）
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("model", "table_name"),
    [(Tenant, "tenants"), (OVUserProfile, "ov_user_profile"), (KeyRecord, "key_records"), (AuditLog, "audit_logs")],
)
def test_table_names_are_explicit(model: type, table_name: str) -> None:
    """表名必须显式指定（FA 基类默认把类名小写成表名，不能依赖）。"""
    assert model.__tablename__ == table_name


def test_tenant_table_shape() -> None:
    t = Tenant.__table__
    col = t.c.ov_account_id
    assert col.type.length == 128 and col.nullable is False
    # 唯一且带索引：unique=True + index=True 渲染为唯一索引
    account_index = next(i for i in t.indexes if list(i.columns) == [col])
    assert account_index.unique is True
    assert t.c.admin_user_id.type.length == 128 and t.c.admin_user_id.nullable is False
    assert t.c.display_name.type.length == 128 and t.c.display_name.nullable is True
    assert t.c.remark.nullable is True
    assert t.c.synced_at.nullable is True and t.c.synced_at.type.timezone is True


def test_ov_user_profile_shape() -> None:
    t = OVUserProfile.__table__
    # 与 sys_user 一对一：user_id 外键级联且唯一
    user_fk = next(iter(t.c.user_id.foreign_keys))
    assert user_fk.target_fullname == "sys_user.id"
    assert user_fk.ondelete == "CASCADE"
    assert any(isinstance(c, UniqueConstraint) and list(c.columns) == [t.c.user_id] for c in t.constraints)
    # tenant 外键级联、可空、带索引
    tenant_fk = next(iter(t.c.tenant_id.foreign_keys))
    assert tenant_fk.target_fullname == "tenants.id" and tenant_fk.ondelete == "CASCADE"
    assert t.c.tenant_id.nullable is True
    assert any(list(i.columns) == [t.c.tenant_id] for i in t.indexes)
    assert t.c.ov_user_id.type.length == 128 and t.c.ov_user_id.nullable is True
    assert t.c.ov_role.type.length == 32 and t.c.ov_role.nullable is True
    assert t.c.ov_user_key_encrypted.nullable is True
    assert t.c.key_synced_at.nullable is True and t.c.key_synced_at.type.timezone is True
    # must_change_password 非空，Python 默认值与 server_default 都要有（跨方言一致）
    must_change = t.c.must_change_password
    assert must_change.nullable is False
    assert must_change.default.arg is False
    assert must_change.server_default is not None
    assert str(must_change.server_default.arg).lower() in {"false", "0"}
    # 唯一约束 uq_tenant_ov_user (tenant_id, ov_user_id)
    named = {c.name: c for c in t.constraints if isinstance(c, UniqueConstraint) and c.name}
    assert set(named) >= {"uq_tenant_ov_user"}
    assert [col.name for col in named["uq_tenant_ov_user"].columns] == ["tenant_id", "ov_user_id"]


def test_key_record_shape() -> None:
    t = KeyRecord.__table__
    tenant_fk = next(iter(t.c.tenant_id.foreign_keys))
    assert tenant_fk.target_fullname == "tenants.id" and tenant_fk.ondelete == "CASCADE"
    assert any(list(i.columns) == [t.c.tenant_id] for i in t.indexes)
    user_fk = next(iter(t.c.user_id.foreign_keys))
    # 现网列名 dashboard_user_id，此处统一改名指向 sys_user.id（DEC-035）
    assert user_fk.target_fullname == "sys_user.id" and user_fk.ondelete == "CASCADE"
    assert any(list(i.columns) == [t.c.user_id] for i in t.indexes)
    assert t.c.ov_user_id.type.length == 128 and t.c.ov_user_id.nullable is False
    assert t.c.key_kind.type.length == 16 and t.c.key_kind.nullable is False
    assert t.c.key_hint.type.length == 32 and t.c.key_hint.nullable is False
    assert t.c.seed_used.nullable is False and t.c.seed_used.default.arg is False
    assert t.c.is_current.nullable is False and t.c.is_current.default.arg is True
    assert any(list(i.columns) == [t.c.is_current] for i in t.indexes)
    assert t.c.note.nullable is True
    issued_fk = next(iter(t.c.issued_by.foreign_keys))
    assert issued_fk.target_fullname == "sys_user.id" and issued_fk.ondelete == "SET NULL"
    assert t.c.issued_by.nullable is True
    # 双方言部分唯一索引（DEC-010）
    partial = next(i for i in t.indexes if i.name == "uq_key_record_current")
    assert partial.unique is True and list(partial.columns) == [t.c.user_id]
    assert str(partial.dialect_options["sqlite"]["where"]) == "is_current"
    assert str(partial.dialect_options["postgresql"]["where"]) == "is_current"


def test_audit_log_shape() -> None:
    t = AuditLog.__table__
    tenant_fk = next(iter(t.c.tenant_id.foreign_keys))
    assert tenant_fk.target_fullname == "tenants.id" and tenant_fk.ondelete == "SET NULL"
    assert t.c.tenant_id.nullable is True
    assert any(list(i.columns) == [t.c.tenant_id] for i in t.indexes)
    actor_fk = next(iter(t.c.actor_user_id.foreign_keys))
    assert actor_fk.target_fullname == "sys_user.id" and actor_fk.ondelete == "SET NULL"
    assert t.c.actor_user_id.nullable is True
    assert any(list(i.columns) == [t.c.actor_user_id] for i in t.indexes)
    assert t.c.actor_name.type.length == 64 and t.c.actor_name.nullable is False
    assert t.c.action.type.length == 64 and t.c.action.nullable is False
    assert any(list(i.columns) == [t.c.action] for i in t.indexes)
    assert t.c.target_type.type.length == 32 and t.c.target_type.nullable is True
    assert t.c.target_id.type.length == 128 and t.c.target_id.nullable is True
    assert t.c.detail_json.nullable is True
    assert t.c.ip.type.length == 64 and t.c.ip.nullable is True


async def test_common_columns_are_utc_timestamps(db, make_tenant) -> None:
    """公共列行为：id 自增、created/updated 为 UTC 时间（OVBaseMixin 的实际取值）。

    SQLite 对 ``DateTime(timezone=True)`` 落库为 naive UTC（读回不带 tzinfo）；
    PostgreSQL 原生带时区。两种形态都断言「值等于 UTC 时刻」。
    """
    marker = f"probe-{uuid.uuid4().hex[:8]}"
    db.add(AuditLog(actor_name="unknown", action=marker, ip="127.0.0.1"))
    await db.commit()
    row = (await db.scalars(select(AuditLog).where(AuditLog.action == marker))).one()
    for value in (row.created_time, row.updated_time):
        utc_value = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
        assert abs((datetime.now(UTC) - utc_value).total_seconds()) < 60
    for absent in ("uuid", "is_deleted", "status", "deleted_time"):
        assert absent not in AuditLog.__table__.c


# ---------------------------------------------------------------------------
# 外键级联 / 置空（移植现网 test_key_records.py）
# ---------------------------------------------------------------------------


async def test_sqlite_foreign_keys_enabled(db) -> None:
    """移植：外键约束开启。

    SQLite 按 PRAGMA 断言（现网原语义，经共享引擎连接——aiosqlite 与事件循环解耦）；
    PostgreSQL 没有会话级开关（服务端恒强制），改用一次真实外键违规探测锁定同样语义
    （不照搬 MySQL 的 ``show foreign_keys``，也不在测试循环里碰共享 asyncpg 池）。
    """
    if settings.DATABASE_TYPE == "sqlite":
        async with async_engine.connect() as conn:
            assert (await conn.execute(text("PRAGMA foreign_keys"))).scalar() == 1
        return
    db.add(KeyRecord(tenant_id=999999999, user_id=999999999, key_kind="user", key_hint="k" * 8))
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()


async def test_key_record_current_partial_unique_rejects_second_current(db, make_tenant, make_user) -> None:
    """移植：同一用户第二条 is_current=True 的记录被拒绝。"""
    suffix = uuid.uuid4().hex[:8]
    tenant = await make_tenant()
    user = await make_user(f"alice-{suffix}", "Passw0rd!", tenant=tenant, ov_user_id=f"alice-{suffix}", ov_role="user")
    db.add(KeyRecord(tenant_id=tenant.id, user_id=user.id, ov_user_id=f"alice-{suffix}", key_kind="user", key_hint="k" * 8))
    await db.commit()
    db.add(
        KeyRecord(
            tenant_id=tenant.id, user_id=user.id, ov_user_id=f"alice-{suffix}", key_kind="user", key_hint="n" * 8, is_current=True
        )
    )
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()


async def test_key_record_allows_multiple_non_current_for_same_user(db, make_tenant, make_user) -> None:
    """同一用户多条 is_current=False 的历史记录可以共存。"""
    suffix = uuid.uuid4().hex[:8]
    tenant = await make_tenant()
    user = await make_user(f"hist-{suffix}", "Passw0rd!", tenant=tenant, ov_user_id=f"hist-{suffix}", ov_role="user")
    for hint in ("k" * 8, "n" * 8, "m" * 8):
        db.add(
            KeyRecord(
                tenant_id=tenant.id, user_id=user.id, ov_user_id=f"hist-{suffix}", key_kind="user", key_hint=hint, is_current=False
            )
        )
    await db.commit()
    rows = (await db.scalars(select(KeyRecord).where(KeyRecord.user_id == user.id))).all()
    assert len(rows) == 3


async def test_key_record_partial_unique_is_per_user(db, make_tenant, make_user) -> None:
    """不同用户各自一条 is_current=True 可以共存（部分唯一按 user_id 维度）。"""
    suffix = uuid.uuid4().hex[:8]
    tenant = await make_tenant()
    user_a = await make_user(f"alice-{suffix}", "Passw0rd!", tenant=tenant, ov_user_id=f"alice-{suffix}", ov_role="user")
    user_b = await make_user(f"bob-{suffix}", "Passw0rd!", tenant=tenant, ov_user_id=f"bob-{suffix}", ov_role="user")
    db.add(KeyRecord(tenant_id=tenant.id, user_id=user_a.id, ov_user_id=f"alice-{suffix}", key_kind="user", key_hint="k" * 8))
    db.add(KeyRecord(tenant_id=tenant.id, user_id=user_b.id, ov_user_id=f"bob-{suffix}", key_kind="user", key_hint="b" * 8))
    await db.commit()
    assert (await db.scalar(select(func.count()).select_from(KeyRecord).where(KeyRecord.tenant_id == tenant.id))) == 2


async def test_delete_user_cascades_records_and_nulls_audit(db, make_tenant, make_user) -> None:
    """移植：删除用户 → key_records 级联删除；audit_logs.actor_user_id 置空、姓名保留。"""
    suffix = uuid.uuid4().hex[:8]
    tenant = await make_tenant()
    user = await make_user(f"alice-{suffix}", "Passw0rd!", tenant=tenant, ov_user_id=f"alice-{suffix}", ov_role="user")
    db.add(KeyRecord(tenant_id=tenant.id, user_id=user.id, ov_user_id=f"alice-{suffix}", key_kind="user", key_hint="k" * 8))
    db.add(
        AuditLog(actor_user_id=user.id, actor_name=f"alice-{suffix}", action="key.view", target_type="dashboard_user", target_id=str(user.id))
    )
    await db.commit()

    await db.delete(user)
    await db.commit()

    assert (await db.scalars(select(KeyRecord).where(KeyRecord.user_id == user.id))).all() == []
    log = (await db.scalars(select(AuditLog).where(AuditLog.action == "key.view", AuditLog.actor_name == f"alice-{suffix}"))).one()
    assert log.actor_user_id is None
    assert log.actor_name == f"alice-{suffix}"
    assert (await db.scalar(select(OVUserProfile.user_id).where(OVUserProfile.user_id == user.id))) is None


async def test_delete_tenant_cascades_profiles_and_records(db, make_tenant, make_user) -> None:
    """移植：删除团队 → 档案与密钥记录级联删除。"""
    suffix = uuid.uuid4().hex[:8]
    tenant = await make_tenant()
    user = await make_user(f"alice-{suffix}", "Passw0rd!", tenant=tenant, ov_user_id=f"alice-{suffix}", ov_role="user")
    db.add(KeyRecord(tenant_id=tenant.id, user_id=user.id, ov_user_id=f"alice-{suffix}", key_kind="user", key_hint="k" * 8))
    await db.commit()

    await db.delete(tenant)
    await db.commit()

    assert (await db.scalars(select(OVUserProfile).where(OVUserProfile.tenant_id == tenant.id))).all() == []
    assert (await db.scalars(select(KeyRecord).where(KeyRecord.tenant_id == tenant.id))).all() == []
    assert (await db.scalars(select(Tenant).where(Tenant.id == tenant.id))).all() == []


async def test_duplicate_ov_user_within_tenant_rejected(db, make_tenant) -> None:
    """移植：同团队同 ov_user_id 的第二行被 uq_tenant_ov_user 拒绝。"""
    tenant = await make_tenant()
    suffix = uuid.uuid4().hex[:8]
    for name in (f"dup-a-{suffix}", f"dup-b-{suffix}"):
        user = UserModel(username=name, password="x" * 60, name=name)
        db.add(user)
        await db.flush()
        db.add(OVUserProfile(user_id=user.id, tenant_id=tenant.id, ov_user_id="same-id", ov_role="user"))
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()


async def test_profile_user_id_is_unique(db) -> None:
    """一对一：同一 sys_user 不能有两条档案。"""
    suffix = uuid.uuid4().hex[:8]
    user = UserModel(username=f"one-profile-{suffix}", password="x" * 60, name=f"one-profile-{suffix}")
    db.add(user)
    await db.flush()
    db.add(OVUserProfile(user_id=user.id))
    db.add(OVUserProfile(user_id=user.id))
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()


# ---------------------------------------------------------------------------
# 移植现网 test_models.py 的加密与审计用例
# ---------------------------------------------------------------------------


def test_encrypt_roundtrip_uses_ov_crypto_secret() -> None:
    """移植：加解密回环（现网基于 SECRET_KEY，迁移基座为 OV_CRYPTO_SECRET 派生）。"""
    token = encrypt_secret("ov-user-secret-token")
    assert token != "ov-user-secret-token"
    assert decrypt_secret(token) == "ov-user-secret-token"


async def test_create_tenant_and_bound_user(db, make_tenant) -> None:
    """移植：建团队 + 绑定用户（档案行带加密 key），关系与默认值正确。"""
    marker = uuid.uuid4().hex[:8]
    tenant = await make_tenant()
    user = UserModel(username=f"bound-boss-{marker}", password="x" * 60, name=f"bound-boss-{marker}")
    db.add(user)
    await db.flush()
    db.add(
        OVUserProfile(
            user_id=user.id,
            tenant_id=tenant.id,
            ov_user_id=f"boss-{marker}",  # 共享库：ov_user_id 标记须唯一（其他用例也建 boss 档案）
            ov_role="admin",
            ov_user_key_encrypted=encrypt_secret("ov-user-secret-token"),
        )
    )
    await db.commit()

    profile = (
        await db.scalars(select(OVUserProfile).where(OVUserProfile.ov_user_id == f"boss-{marker}"))
    ).one()
    assert profile.tenant_id == tenant.id
    assert profile.must_change_password is False
    assert decrypt_secret(profile.ov_user_key_encrypted) == "ov-user-secret-token"


async def test_platform_admin_has_null_tenant(db) -> None:
    """移植：平台 admin 无团队（无档案行），用户行独立成立。"""
    db.add(UserModel(username="root-admin-model", password="x" * 60, name="root-admin-model"))
    await db.commit()
    count = await db.scalar(
        select(UserModel.id).where(UserModel.username == "root-admin-model")
    )
    assert count is not None


async def test_audit_log_actor_columns(db) -> None:
    """移植：审计行允许匿名（无 actor_user_id）。"""
    db.add(AuditLog(actor_user_id=None, actor_name="unknown", action="auth.login.fail", ip="127.0.0.1"))
    await db.commit()
    row = (
        await db.scalars(select(AuditLog).where(AuditLog.action == "auth.login.fail", AuditLog.actor_name == "unknown"))
    ).one()
    assert row.actor_user_id is None
