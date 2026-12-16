"""M5.4 审计落库 ``record_audit``：字段、缺省名、团队缺省、敏感 detail 丢弃、不自行 commit。

测试库是整个会话共享的：每个用例用带 uuid 后缀的 action 作唯一标记来取回自己写的行。
"""

import json
import uuid

from sqlalchemy import select

from app.core.base_schema import AuthSchema, CoreUserSchema
from app.plugin.module_ov_audit.model import AuditLog
from app.plugin.module_ov_audit.service import record_audit


def _action() -> str:
    return f"probe.{uuid.uuid4().hex[:10]}"


def _actor_for(user, tenant_id: int | None = None) -> AuthSchema:  # noqa: ANN001 - UserModel
    """用真实存在的 sys_user 行构造 FA 认证上下文（audit_logs 的两列都是外键）。"""
    user_schema = CoreUserSchema(id=user.id, username=user.username, name=user.name, is_superuser=True)
    return AuthSchema(user=user_schema, ov_tenant_id=tenant_id)


async def _rows(db, action: str) -> list[AuditLog]:  # noqa: ANN001 - 夹具类型
    return list((await db.scalars(select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.id))).all())


async def test_record_audit_writes_all_fields(db, make_user) -> None:
    action = _action()
    user = await make_user(f"audit-writer-{uuid.uuid4().hex[:8]}", "Audit#12345", is_superuser=True)
    await record_audit(
        db,
        action,
        actor=_actor_for(user),
        target_type="tenant",
        target_id=7,
        detail={"display_name": "甲"},
        ip="10.0.0.8",
    )
    (row,) = await _rows(db, action)
    assert row.actor_user_id == user.id
    assert row.actor_name == user.username
    assert row.tenant_id is None  # 操作者没有团队
    assert row.target_type == "tenant"
    assert row.target_id == "7"  # 数字 target_id 转字符串
    assert json.loads(row.detail_json) == {"display_name": "甲"}
    assert row.ip == "10.0.0.8"


async def test_record_audit_explicit_actor_name_wins(db) -> None:
    action = _action()
    await record_audit(db, action, actor_name="alice")
    (row,) = await _rows(db, action)
    assert row.actor_name == "alice"
    assert row.actor_user_id is None


async def test_record_audit_defaults_actor_name_to_anonymous(db) -> None:
    action = _action()
    await record_audit(db, action)
    (row,) = await _rows(db, action)
    assert row.actor_name == "anonymous"


async def test_record_audit_tenant_id_falls_back_to_actor_team(db, make_user, make_tenant) -> None:
    action = _action()
    suffix = uuid.uuid4().hex[:8]
    tenant = await make_tenant()
    user = await make_user(f"team-writer-{suffix}", "Audit#12345", tenant=tenant, ov_user_id=f"tw-{suffix}", ov_role="admin")
    await record_audit(db, action, actor=_actor_for(user, tenant_id=tenant.id))
    (row,) = await _rows(db, action)
    assert row.tenant_id == tenant.id


async def test_record_audit_explicit_tenant_id_wins(db, make_user, make_tenant) -> None:
    action = _action()
    suffix = uuid.uuid4().hex[:8]
    tenant = await make_tenant()
    other = await make_tenant()
    user = await make_user(f"ovr-writer-{suffix}", "Audit#12345", tenant=tenant, ov_user_id=f"ow-{suffix}", ov_role="admin")
    await record_audit(db, action, actor=_actor_for(user, tenant_id=tenant.id), tenant_id=other.id)
    (row,) = await _rows(db, action)
    assert row.tenant_id == other.id


async def test_record_audit_drops_sensitive_detail_keys(db) -> None:
    """detail 中键名属于敏感清单（SENSITIVE_KEYS，22 键，含 seed）的值一律丢弃，嵌套同样生效。"""
    action = _action()
    await record_audit(
        db,
        action,
        detail={
            "admin_password": "Boss#12345",
            "key": "ak-plain-key",
            "seed": "seed-value-leak",
            "display_name": "甲团队",
            "nested": {"ov_user_key": "leak-me", "keep": "fine"},
            "list": [{"password": "nope", "ok": 1}],
        },
    )
    (row,) = await _rows(db, action)
    assert json.loads(row.detail_json) == {
        "display_name": "甲团队",
        "nested": {"keep": "fine"},
        "list": [{"ok": 1}],
    }
    blob = row.detail_json or ""
    assert (
        "Boss#12345" not in blob
        and "ak-plain-key" not in blob
        and "seed-value-leak" not in blob
        and "leak-me" not in blob
        and "nope" not in blob
    )


async def test_record_audit_does_not_commit(db, make_user) -> None:
    """函数本身不 commit：回滚后没有留下任何行（提交时机由调用方决定）。"""
    action = _action()
    user = await make_user(f"noc-commit-{uuid.uuid4().hex[:8]}", "Audit#12345", is_superuser=True)
    await record_audit(db, action, actor=_actor_for(user))
    assert (await _rows(db, action)) != []  # 同一会话可见
    await db.rollback()
    assert (await _rows(db, action)) == []  # 未被函数提交


async def test_record_audit_failure_is_swallowed(db) -> None:
    """detail 序列化失败时只记日志不外抛（审计失败不能影响主流程）。"""
    action = _action()
    await record_audit(db, action, detail={"bad": {1, 2}})  # set 不可 JSON 序列化
    assert (await _rows(db, action)) == []
    await db.rollback()  # 没有写入也没有把会话弄坏
