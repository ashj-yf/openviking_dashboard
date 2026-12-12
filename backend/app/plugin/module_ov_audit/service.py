"""OV 审计落库（M5.4）。

移植现网 ``audit_service.record`` 的规则：操作者缺省名（``anonymous`` 兜底）、审计失败
只记日志不外抛（审计失败不能影响主流程）、``target_id`` 统一转字符串。按 FA 基座调整：

- 不自行 commit——FA 的请求会话是「一个请求一个事务」，提交时机由调用方决定；
  需要「失败路径也要留下审计」时（如删除团队的 OV 拒绝），调用方在透传错误前自行提交；
- ``tenant_id`` 缺省取 ``actor.ov_tenant_id``（冗余列，DEC-033 / DEC-038）；
- ``detail`` 中键名属于敏感清单（:data:`app.core.sensitive_keys.SENSITIVE_KEYS`）的值
  一律丢弃，嵌套结构与列表同样生效——口令、key、令牌不得写入审计。

两个查询端点（``GET /ov_audit/logs`` / ``GET /ov_audit/ov``，对账表 #30 / #31）归 M9。
"""

import json

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logger import logger
from app.core.sensitive_keys import SENSITIVE_KEYS
from app.plugin.module_ov_audit.model import AuditLog


def _resolve_actor(actor: object) -> tuple[int | None, str | None]:
    """从 actor 取 ``(用户ID, 用户名)``。

    FA 的认证上下文是 ``AuthSchema``（用户信息在 ``actor.user`` 上）；兼容直接传
    带同名属性的对象（如 ORM 用户行）。
    """
    user = getattr(actor, "user", None)
    if user is not None:
        return getattr(user, "id", None), getattr(user, "username", None)
    return getattr(actor, "id", None), getattr(actor, "username", None)


def _drop_sensitive_values(value: object) -> object:
    """递归丢弃键名命中敏感清单的值（键名比较不区分大小写）。"""
    if isinstance(value, dict):
        return {k: _drop_sensitive_values(v) for k, v in value.items() if str(k).lower() not in SENSITIVE_KEYS}
    if isinstance(value, list):
        return [_drop_sensitive_values(v) for v in value]
    return value


async def record_audit(
    db: AsyncSession,
    action: str,
    *,
    actor: object | None = None,
    actor_name: str | None = None,
    tenant_id: int | None = None,
    target_type: str | None = None,
    target_id: str | int | None = None,
    detail: dict | None = None,
    ip: str | None = None,
) -> None:
    """写一条审计日志（仅 ``db.add``，不 commit）；任何失败只记日志，不向外抛。

    参数:
    - db: 请求会话（提交时机由调用方决定）。
    - action: 动作标识（如 ``tenant.create`` / ``user.create``）。
    - actor: FA 认证上下文（``AuthSchema``）或带 ``id`` / ``username`` 属性的对象。
    - actor_name: 显式操作者名，优先于 actor 的用户名。
    - tenant_id: 团队 ID；未显式传入时取 ``actor.ov_tenant_id``。
    - target_type / target_id: 操作目标（``target_id`` 统一转字符串）。
    - detail: 业务上下文；敏感键的值先被丢弃再序列化，绝不能放口令、key、令牌。
    - ip: 操作来源 IP。
    """
    try:
        actor_user_id, actor_username = _resolve_actor(actor)
        resolved_name = actor_name or actor_username or "anonymous"
        resolved_tenant = tenant_id if tenant_id is not None else getattr(actor, "ov_tenant_id", None)
        entry = AuditLog(
            tenant_id=resolved_tenant,
            actor_user_id=actor_user_id,
            actor_name=resolved_name,
            action=action,
            target_type=target_type,
            target_id=str(target_id) if target_id is not None else None,
            detail_json=(
                json.dumps(_drop_sensitive_values(detail), ensure_ascii=False) if detail is not None else None
            ),
            ip=ip,
        )
        db.add(entry)
        # FA 会话 autoflush=False：现网 record 依赖隐式 flush 才能让行随事务提交可见，
        # 这里显式 flush 等价（仍在同一请求事务内，commit 时机仍由调用方决定）
        await db.flush()
    except Exception:  # noqa: BLE001 - 审计失败不能影响主流程
        logger.opt(exception=True).error("审计日志写入失败: action={}", action)
