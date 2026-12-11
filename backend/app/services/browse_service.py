"""BRW 用户数据看板业务层：视角解析、留存 key 客户端、代看审计与内容上限。

数据面身份：被看用户的 OV 留存 key（Fernet 解密自 ``ov_user_key_encrypted``），
经 ``tenant_admin_client(ov_account_id, plain_key, user=ov_user_id)`` 构造
（X-OpenViking-Account + Bearer 用户 key）。

明文 key 纪律（92 §1）：plain key 只存在于 OVClient 内部；任何异常消息、
日志、返回值均不得包含 key 或密文。
"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import decrypt_secret
from app.models import DashboardUser
from app.services import audit_service
from app.services.openviking.client import OpenVikingError
from app.services.openviking.data import OVDataAPI


class BrowseViewError(Exception):
    """BRW 语义异常，携带 HTTP 状态码与结构化 detail（路由层转 HTTPException）。"""

    def __init__(self, status_code: int, code: str, message: str):
        self.status_code = status_code
        self.detail = {"code": code, "message": message}
        super().__init__(f"{code}: {message}")


def _forbidden(message: str) -> BrowseViewError:
    return BrowseViewError(403, "BROWSE_FORBIDDEN", message)


def _no_ov_identity() -> BrowseViewError:
    return BrowseViewError(409, "OV_IDENTITY_MISSING", "该账号未绑定 OpenViking 身份")


async def resolve_view(
    db: AsyncSession, actor: DashboardUser, as_user_id: int | None
) -> DashboardUser:
    """解析目标被看用户。

    - ``as_user_id`` 为空或等于 actor 本人 id → actor 本人；
    - admin → 任意 DashboardUser（按数字 id 解析）；
    - team_admin → 仅 ``tenant_id == actor.tenant_id`` 的用户，否则 403；
    - user → 仅本人（含显式自指 id），指向他人 403；
    - 目标不存在 → 404；目标 ``is_active=False`` 或缺 ``ov_user_id``/``tenant_id``
      → 409（无 OV 身份）。
    """
    if as_user_id is None or (
        isinstance(as_user_id, str) and not as_user_id.strip()
    ):
        target = actor
    else:
        try:
            ref = int(as_user_id)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            # 仅数字 id 语义（F2）：非数字引用不做 username 兜底，按不存在处理
            raise BrowseViewError(404, "USER_NOT_FOUND", "目标用户不存在") from None
        if ref == actor.id:
            # F1：显式自指等同本人视角，继续走 is_active/OV 身份校验
            target = actor
        else:
            target = await _resolve_by_ref(db, ref)
            if target is None:
                raise BrowseViewError(404, "USER_NOT_FOUND", "目标用户不存在")
            if actor.role == "user":
                raise _forbidden("普通用户仅可查看本人数据")
            if actor.role == "team_admin" and target.tenant_id != actor.tenant_id:
                raise _forbidden("账户管理员仅可代看本团队成员")
            # admin 无额外限制

    if not target.is_active:
        raise BrowseViewError(409, "OV_IDENTITY_MISSING", "目标账号已停用，无可用 OV 身份")
    if target.tenant_id is None or not target.ov_user_id:
        raise _no_ov_identity()
    return target


async def _resolve_by_ref(
    db: AsyncSession, ref: int
) -> DashboardUser | None:
    """按数字 id 解析。"""
    stmt = select(DashboardUser).where(DashboardUser.id == ref)
    return (await db.scalars(stmt)).first()


async def data_client_for(
    db: AsyncSession, target: DashboardUser
) -> tuple[OVDataAPI, None]:
    """构造以被看用户身份访问数据面的 OVDataAPI。

    解密 ``ov_user_key_encrypted``：缺失或不可解密 → 409 ``OV_KEY_MISSING``
    （提示联系管理员重签，对齐 05 §5）。返回元组第二项为占位（与上下文
    相关的资源句柄预留位，当前恒为 None）。

    明文 key 仅进入 OVClient；异常消息只含 username，不含 key/密文。
    """
    if not target.ov_user_key_encrypted:
        raise BrowseViewError(
            409, "OV_KEY_MISSING", "该账号尚未托管 OpenViking key，请联系管理员重签"
        )
    try:
        plain = decrypt_secret(target.ov_user_key_encrypted)
    except ValueError as exc:
        raise BrowseViewError(
            409, "OV_KEY_MISSING", "该账号的 OpenViking key 无法解密，请联系管理员重签"
        ) from exc
    if target.tenant is None or not target.tenant.ov_account_id:
        raise _no_ov_identity()
    from app.services.openviking.client import tenant_admin_client

    client = tenant_admin_client(
        target.tenant.ov_account_id, plain, user=target.ov_user_id
    )
    return OVDataAPI(client), None


async def call_view(
    db: AsyncSession,
    actor: DashboardUser,
    endpoint: str,
    invoke,
    *,
    as_user_id: int | str | None = None,
):
    """统一调用包装：解析视角 → 构造客户端 → 执行 → 代看逐条审计。

    ``invoke`` 接收 ``OVDataAPI`` 并返回响应内层 result；``OpenVikingError``
    保持冒泡（全局 handler 映射 ``{detail, ov_status}``，service 不吞）。
    仅当代看他人且 OV 调用成功时写 ``browse.impersonate`` 审计（本人访问零审计）。
    """
    target = await resolve_view(db, actor, as_user_id)
    data_api, _ = await data_client_for(db, target)
    try:
        result = await invoke(data_api)
    except OpenVikingError:
        raise
    if target.id != actor.id:
        await audit_service.record(
            db,
            "browse.impersonate",
            actor=actor,
            target_type="dashboard_user",
            target_id=str(target.id),
            detail={"endpoint": endpoint, "as_user_id": target.id},
        )
    return result


# content/read 代理响应大小上限（05 BRW-2 单次 ≤1MB，超出 413）
CONTENT_READ_MAX_BYTES = 1024 * 1024


async def audit_impersonate(
    db: AsyncSession, actor: DashboardUser, target: DashboardUser, endpoint: str
) -> None:
    """代看他人时逐条写 ``browse.impersonate`` 审计（本人访问由调用方跳过）。"""
    await audit_service.record(
        db,
        "browse.impersonate",
        actor=actor,
        target_type="dashboard_user",
        target_id=str(target.id),
        detail={"endpoint": endpoint, "as_user_id": target.id},
    )


def check_content_size(payload) -> None:
    """按返回体序列化大小判断 content/read 是否超限，超限抛 413 语义异常。"""
    import json as _json

    size = len(_json.dumps(payload, ensure_ascii=False, default=str).encode())
    if size > CONTENT_READ_MAX_BYTES:
        raise BrowseViewError(
            413, "CONTENT_TOO_LARGE",
            "内容超出单次读取上限（1MB），请缩小 offset/limit 范围或改用下载",
        )

