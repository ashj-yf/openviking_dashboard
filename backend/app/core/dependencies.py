import json
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

from fastapi import Depends, Request, WebSocket
from redis.asyncio.client import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET, RedisInitKeyConfig
from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.database import async_db_session
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.core.ov_identity import is_env_admin, load_ov_identity
from app.core.redis_crud import RedisCURD
from app.core.request_path import get_endpoint_path
from app.core.security import OAuth2Schema, decode_access_token


async def db_getter() -> AsyncGenerator[AsyncSession, None]:
    """数据库会话 — 请求级生命周期管理。

    一个 HTTP 请求内所有 SQL 共享同一个事务：要么全成功，要么全失败。
    读操作也走这个事务（牺牲一点 MVCC 隔离换取读已写一致性）。
    """
    async with async_db_session() as session, session.begin():
        yield session


async def redis_getter(request: Request) -> Redis:
    """获取Redis连接

    参数:
    - request (Request): 请求对象

    返回:
    - Redis: Redis连接
    """
    return request.app.state.redis


# 身份加载经模块级名字调用：测试据此替换成可控的桩（ov_user_profile 表要到 OV 用户插件才有）
_load_ov_identity = load_ov_identity

#: 改密门禁放行的接口路径（不带 /api/v1 前缀）：用户靠它们查看自身信息、完成改密、登出
_MUST_CHANGE_PASSWORD_WHITELIST: frozenset[str] = frozenset(
    {"/ov_user/me", "/ov_user/change-password", "/system/auth/logout", "/system/user/current/info"}
)
_MUST_CHANGE_PASSWORD_MSG = "必须先修改初始密码"


def is_must_change_password_whitelisted(endpoint_path: str) -> bool:
    """接口路径是否在改密门禁的白名单内（精确匹配）。

    入参是 :func:`app.core.request_path.get_endpoint_path` 的结果，即不带 ``/api/v1`` 前缀的实际路径，
    所以带与不带前缀的两种请求形式结果相同。白名单条目因此必须是静态路径（不含路径参数）。
    """
    return endpoint_path in _MUST_CHANGE_PASSWORD_WHITELIST


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(db_getter),
    redis: Redis = Depends(redis_getter),
    token: str = Depends(OAuth2Schema),
) -> AuthSchema:
    """获取当前用户

    在 FA 原有认证之上补充 OV 身份与 ``.env`` 超管标记，然后执行改密门禁：须先修改初始密码的用户
    只能访问白名单内的接口。函数名与依赖方式保持不变（业务模块的控制器直接依赖它）。
    门禁只作用于 HTTP 路由；WebSocket 握手走 ``websocket_authenticate``，不经过这里。
    """
    auth = await _authenticate(token, db, redis)

    # 操作日志消费缝（终审 Minor-4）：ctx 是 FA 模板预留态——上游只在 OperationLogRoute 消费
    # ``request.state.ctx.user_username`` 却从不设置，导致 sys_operation_log.username 恒 "unknown"。
    # 认证成功即就绪，属性形态与上游消费点一致；WebSocket 握手不经过这里，无此需求。
    request.state.ctx = SimpleNamespace(user_username=auth.user.username, user_id=auth.user.id)

    identity = await _load_ov_identity(db, auth.user.id)
    if identity is not None:
        auth.ov_tenant_id = identity.tenant_id
        auth.ov_role = identity.ov_role
        auth.ov_user_id = identity.ov_user_id
        auth.has_ov_profile = True
        auth.must_change_password = identity.must_change_password
    auth.is_env_admin = is_env_admin(auth.user.username)

    # 门禁是认证通过后的拒绝：按 DEC-051 的口径返回 403，不用 401（401 会被前端当成会话失效）
    if auth.must_change_password and not is_must_change_password_whitelisted(get_endpoint_path(request)):
        raise CustomException(msg=_MUST_CHANGE_PASSWORD_MSG, code=RET.FORBIDDEN.code)
    return auth


WS_TOKEN_SUBPROTOCOL = "access_token"


def get_websocket_token(websocket: WebSocket) -> tuple[str | None, str | None]:
    """解析 WebSocket 握手携带的令牌。

    优先读取 Sec-WebSocket-Protocol 中的 "access_token.<jwt>"：令牌不出现在 URL 中，
    不会进入网关/服务的 access log。小程序等无法自定义子协议的客户端仍可用 ?token= 兜底。

    参数:
    - websocket (WebSocket): WebSocket 连接对象。

    返回:
    - tuple[str | None, str | None]: (令牌, 握手需回显的子协议)；无令牌时返回 (None, None)。
    """
    for proto in websocket.headers.get("sec-websocket-protocol", "").split(","):
        proto = proto.strip()
        if proto.startswith(f"{WS_TOKEN_SUBPROTOCOL}."):
            token = proto[len(f"{WS_TOKEN_SUBPROTOCOL}.") :]
            if token:
                return token, WS_TOKEN_SUBPROTOCOL
    return websocket.query_params.get("token"), None


async def websocket_authenticate(websocket: WebSocket) -> tuple[AuthSchema, str | None]:
    """WebSocket 握手认证：解析令牌并校验，失败抛 CustomException。

    返回:
    - tuple[AuthSchema, str | None]: (认证信息, 握手需回显的子协议)。
    """
    token, subprotocol = get_websocket_token(websocket)
    if not token:
        raise CustomException(msg="未提供认证令牌")
    async with async_db_session() as db:
        auth = await _authenticate(token, db, websocket.app.state.redis)
    return auth, subprotocol


async def _authenticate(
    token: str,
    db: AsyncSession,
    redis: Redis,
) -> AuthSchema:
    """核心认证逻辑（HTTP 与 WebSocket 共享）"""
    if not token:
        raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)

    # 处理Bearer token（兼容无空格/无前缀输入，避免 IndexError）
    if token.startswith("Bearer"):
        token = token[len("Bearer") :].strip()
        if not token:
            raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)

    # 滑动模式下跳过 JWT exp 校验，由 Redis session TTL 决定实际有效期
    payload = decode_access_token(token, verify_exp=not settings.TOKEN_SLIDING_EXPIRE)
    if not payload or payload.is_refresh:
        raise CustomException(msg="非法凭证", code=RET.INVALID_CREDENTIALS.code)

    session_id = payload.sub
    if not session_id:
        raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)

    session_key = f"{RedisInitKeyConfig.USER_SESSION.key}:{session_id}"
    raw = await RedisCURD(redis).get(session_key)
    if not raw:
        raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)
    user_info = json.loads(raw)

    # 校验 session 数据完整性
    if not user_info.get("session_id"):
        raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)

    # 滑动过期续期：以 USER_SESSION 为存活判据与续期主体，且受绝对上限约束
    if settings.TOKEN_SLIDING_EXPIRE:
        crud = RedisCURD(redis)
        session_ttl = await crud.ttl(key=session_key)
        if session_ttl == -1:
            # 历史数据无 TTL：补设兜底过期，防止永不过期的会话
            await crud.expire(key=session_key, expire=settings.REFRESH_TOKEN_EXPIRE_SECONDS)
        elif session_ttl > 0 and session_ttl < settings.REFRESH_TOKEN_EXPIRE_SECONDS // 2:
            created_at = user_info.get("created_at")
            expired = False
            if created_at:
                try:
                    age = (datetime.now(UTC) - datetime.fromisoformat(str(created_at))).total_seconds()
                    expired = age >= settings.SESSION_MAX_LIFETIME_SECONDS
                except ValueError:
                    expired = True
            else:
                # 存量会话无 created_at：补写当前时间作为兜底起点，不误杀在线用户
                user_info["created_at"] = datetime.now(UTC).isoformat()
                await crud.set(
                    key=session_key,
                    value=json.dumps(user_info, ensure_ascii=False, default=str),
                    expire=settings.REFRESH_TOKEN_EXPIRE_SECONDS,
                )
            if expired:
                await crud.delete(session_key)
                raise CustomException(msg="会话超过最大存活时长，请重新登录", code=RET.UNAUTHORIZED.code)
            # 续期必须落在存活判据（USER_SESSION）上，否则续期无效、判据形同虚设
            await crud.expire(key=session_key, expire=settings.REFRESH_TOKEN_EXPIRE_SECONDS)
            await crud.expire(
                key=f"{RedisInitKeyConfig.REFRESH_TOKEN.key}:{session_id}",
                expire=settings.REFRESH_TOKEN_EXPIRE_SECONDS,
            )

    username = user_info.get("user_name")
    if not username:
        raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)

    user_status = user_info.get("user_status", 0)
    user_id = user_info.get("user_id")

    if user_status == 1:
        raise CustomException(msg="用户已被停用", code=RET.UNAUTHORIZED.code)

    if not user_id:
        raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)

    # 每请求查库校验用户仍存在且未删除：token 只证明签发时身份，不证明现在。
    from app.modules.system.user.model import UserModel  # 延迟导入：core 导入期不依赖业务层（守卫不变式 3）

    user_obj = (
        (
            await db.execute(select(UserModel).where(UserModel.id == user_id, UserModel.is_deleted == False))  # noqa: E712
        )
        .scalars()
        .first()
    )
    if not user_obj:
        raise CustomException(msg="用户不存在", code=RET.UNAUTHORIZED.code)

    user = CoreUserSchema.model_validate(user_obj)
    return AuthSchema(
        user=user,
        permissions=user_info.get("permissions", []),
        menu_ids=user_info.get("menu_ids", []),
    )


class AuthPermission:
    """权限验证类"""

    def __init__(
        self,
        permissions: list[str] | None = None,
    ) -> None:
        """初始化权限验证

        参数:
        - permissions (list[str] | None): 权限标识列表。
        """
        self.permissions = permissions or []

    async def __call__(self, auth: AuthSchema = Depends(get_current_user)) -> AuthSchema:
        """调用权限验证

        参数:
        - auth (AuthSchema): 认证信息对象。

        返回:
        - AuthSchema: 已认证的权限信息对象。
        """
        user = auth.user
        if user.id is None or user.is_superuser:
            return auth

        if not self.permissions:
            return auth

        if "*" in self.permissions or "*:*:*" in self.permissions:
            return auth

        user_permissions = set[Any](auth.permissions)

        if not user_permissions:
            raise CustomException(msg="无权限操作", code=RET.FORBIDDEN.code)

        if not any(perm in user_permissions for perm in self.permissions):
            logger.error(f"用户缺少任何所需的权限: {self.permissions}")
            raise CustomException(msg="无权限操作", code=RET.NO_PERMISSION.code)

        return auth
