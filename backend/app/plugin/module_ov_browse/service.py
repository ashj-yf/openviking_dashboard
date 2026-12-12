"""OV 数据看板业务层（M10）：视角解析、留存 key 客户端、代看审计与真流式下载。

移植现网 ``app/services/browse_service.py`` 的业务规则（文案、默认值、参数名逐字沿用），
身份来源换成 FA 的 ``AuthSchema`` + ``sys_user`` + ``ov_user_profile``，客户端换成 M4 的
``module_ov_openviking`` 封装。

数据面身份：被看用户的 OV 留存 key（Fernet 解密自 ``ov_user_key_encrypted``），经
``tenant_admin_client(ov_account_id, plain_key, user=ov_user_id)`` 构造
（X-OpenViking-Account + Bearer 用户 key）。

明文 key 纪律（92 §1）：plain key 只存在于 ``OVClient`` 内部；任何异常消息、日志、
审计 ``detail``、返回值均不得包含 key 或密文，异常链（``raise ... from exc``）同样不得携带。

审计范式（DEC-058 ④）：``record_audit`` 只 add+flush 不提交，随请求事务收口；
本服务不存在「审计先 commit 再 raise」的失败路径——OV 失败时零审计（冒泡给全局处理器），
成功路径的审计由请求事务统一提交。

``content/download`` 真流式（M10.6）：手动进入 ``stream_download`` 上下文后组装
``StreamResponse``，边收边发、不落盘；上游流与客户端的关闭责任转移给响应体生成器的
``finally``（正常耗尽 / 中途出错 / 客户端断开三态都覆盖）。
"""

import json
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import quote

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import StreamResponse
from app.core.base_schema import AuthSchema
from app.core.logger import logger
from app.core.ov_crypto import decrypt_secret
from app.modules.system.user.model import UserModel
from app.plugin.module_ov_audit.service import record_audit
from app.plugin.module_ov_openviking.client import tenant_admin_client
from app.plugin.module_ov_openviking.data import OVDataAPI
from app.plugin.module_ov_tenant.model import Tenant
from app.plugin.module_ov_user.model import OVUserProfile

#: 现网动作名逐字沿用（M19 迁移的历史数据同口径）
BROWSE_IMPERSONATE_ACTION = "browse.impersonate"

#: 代看审计的目标类型（现网取值逐字沿用）
BROWSE_TARGET_TYPE = "dashboard_user"

# 文案（现网逐字沿用，DEC-040：前端只依赖 HTTP 状态码与 msg）
MSG_FORBIDDEN_USER = "普通用户仅可查看本人数据"
MSG_FORBIDDEN_TEAM = "账户管理员仅可代看本团队成员"
MSG_USER_NOT_FOUND = "目标用户不存在"
MSG_TARGET_DISABLED = "目标账号已停用，无可用 OV 身份"
MSG_NO_OV_IDENTITY = "该账号未绑定 OpenViking 身份"
MSG_KEY_MISSING = "该账号尚未托管 OpenViking key，请联系管理员重签"
MSG_KEY_UNDECRYPTABLE = "该账号的 OpenViking key 无法解密，请联系管理员重签"
MSG_CONTENT_TOO_LARGE = "内容超出单次读取上限（1MB），请缩小 offset/limit 范围或改用下载"

# content/read 代理响应大小上限（05 BRW-2 单次 ≤1MB，超出 413；恰好等于不触发）
CONTENT_READ_MAX_BYTES = 1024 * 1024


class BrowseViewError(Exception):
    """BRW 语义异常，携带 HTTP 状态码与用户文案（控制器翻译成 FA 错误信封，DEC-040）。

    字符串代码（``BROWSE_FORBIDDEN`` 等）不再对外返回，仅作内部分类。
    """

    def __init__(self, status_code: int, code: str, message: str):
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(f"{code}: {message}")


def _forbidden(message: str) -> BrowseViewError:
    return BrowseViewError(403, "BROWSE_FORBIDDEN", message)


def _no_ov_identity() -> BrowseViewError:
    return BrowseViewError(409, "OV_IDENTITY_MISSING", MSG_NO_OV_IDENTITY)


async def _load_profile(db: AsyncSession, user_id: int) -> OVUserProfile | None:
    return (await db.scalars(select(OVUserProfile).where(OVUserProfile.user_id == user_id))).first()


async def resolve_view(
    db: AsyncSession, auth: AuthSchema, as_user_id: int | None
) -> OVUserProfile:
    """解析目标被看用户，返回其 OV 档案行（M10.1 表格逐行实现）。

    - ``as_user_id`` 为空或等于本人 id → 本人（显式自指等同本人视角，继续走停用/身份校验）；
    - 超管 → 任意用户（按数字 id 解析）；
    - 非超管且没有所属团队（``auth.ov_tenant_id`` 为空）指向他人 → 403「普通用户仅可查看本人数据」；
    - 普通用户（非团队管理员）指向他人 → 403「普通用户仅可查看本人数据」（红线 #4：user 仅本人）；
    - 团队管理员指向非本团队目标 → 403「账户管理员仅可代看本团队成员」；
    - 目标不存在 → 404；目标停用 / 软删 → 409「目标账号已停用…」；
    - 目标没有团队 / 没有 ``ov_user_id`` / 其团队没有 ``ov_account_id`` → 409「该账号未绑定 OpenViking 身份」。

    ``as_user_id`` 的类型是 ``int | None``（``Query(None, ge=1)``）：非数字或小于 1 由
    FastAPI 返回 422，不进入服务层。
    """
    if as_user_id is None or as_user_id == auth.user.id:
        user = await db.get(UserModel, auth.user.id)
        if user is None:  # 认证链路刚校验过存在性；防御分支
            raise BrowseViewError(404, "USER_NOT_FOUND", MSG_USER_NOT_FOUND)
        profile = await _load_profile(db, user.id)
    else:
        user = await db.get(UserModel, as_user_id)
        if user is None:
            raise BrowseViewError(404, "USER_NOT_FOUND", MSG_USER_NOT_FOUND)
        profile = await _load_profile(db, user.id)
        if not auth.user.is_superuser:
            if auth.ov_tenant_id is None:
                raise _forbidden(MSG_FORBIDDEN_USER)
            if auth.ov_role != "admin":
                raise _forbidden(MSG_FORBIDDEN_USER)
            target_tenant_id = profile.tenant_id if profile is not None else None
            if target_tenant_id != auth.ov_tenant_id:
                raise _forbidden(MSG_FORBIDDEN_TEAM)

    if user.status == 1 or user.is_deleted:
        raise BrowseViewError(409, "OV_IDENTITY_MISSING", MSG_TARGET_DISABLED)
    if profile is None or profile.tenant_id is None or not profile.ov_user_id:
        raise _no_ov_identity()
    tenant = await db.get(Tenant, profile.tenant_id)
    if tenant is None or not tenant.ov_account_id:
        raise _no_ov_identity()
    return profile


async def data_client_for(db: AsyncSession, target: OVUserProfile) -> OVDataAPI:
    """构造以被看用户身份访问数据面的 ``OVDataAPI``。

    解密 ``ov_user_key_encrypted``：缺失 → 409「尚未托管」；不可解密 → 409「无法解密」。
    明文 key 仅进入 ``OVClient``；异常消息不含 key/密文，异常链同样不携带。
    """
    if not target.ov_user_key_encrypted:
        raise BrowseViewError(409, "OV_KEY_MISSING", MSG_KEY_MISSING)
    try:
        plain = decrypt_secret(target.ov_user_key_encrypted)
    except ValueError as exc:
        # C4 固定文案不含密钥材料；链上只有 InvalidToken/固定 ValueError，无密文
        raise BrowseViewError(409, "OV_KEY_MISSING", MSG_KEY_UNDECRYPTABLE) from exc
    tenant = await db.get(Tenant, target.tenant_id)
    if tenant is None or not tenant.ov_account_id:
        raise _no_ov_identity()
    client = tenant_admin_client(tenant.ov_account_id, plain, user=target.ov_user_id)
    return OVDataAPI(client)


async def call_view(
    db: AsyncSession,
    auth: AuthSchema,
    request,
    endpoint: str,
    invoke,
    *,
    as_user_id: int | None = None,
):
    """统一调用包装：解析视角 → 构造客户端 → 执行 → 仅代看他人且 OV 成功时写审计。

    ``invoke`` 接收 ``OVDataAPI`` 并返回响应内层 result；``OpenVikingError`` 保持冒泡
    （全局处理器转 FA 错误信封，服务层不捕获）。客户端在本函数返回或抛出前必定关闭。
    """
    target = await resolve_view(db, auth, as_user_id)
    data_api = await data_client_for(db, target)
    try:
        result = await invoke(data_api)
    finally:
        await data_api.c.aclose()
    if target.user_id != auth.user.id:
        await record_audit(
            db,
            BROWSE_IMPERSONATE_ACTION,
            actor=auth,
            tenant_id=auth.ov_tenant_id,
            target_type=BROWSE_TARGET_TYPE,
            target_id=str(target.user_id),
            detail={"endpoint": endpoint, "as_user_id": target.user_id},
            ip=_client_ip(request),
        )
    return result


def check_content_size(payload: Any) -> None:
    """按返回体序列化大小判断 content/read 是否超限，超限抛 413 语义异常。

    ``len(json.dumps(payload, ensure_ascii=False, default=str).encode()) > 1048576`` 时 413；
    等于 1048576 字节不触发。
    """
    size = len(json.dumps(payload, ensure_ascii=False, default=str).encode())
    if size > CONTENT_READ_MAX_BYTES:
        raise BrowseViewError(413, "CONTENT_TOO_LARGE", MSG_CONTENT_TOO_LARGE)


def _client_ip(request) -> str | None:
    client = getattr(request, "client", None)
    return client.host if client is not None else None


async def download_stream(
    db: AsyncSession,
    auth: AuthSchema,
    request,
    uri: str,
    *,
    as_user_id: int | None = None,
):
    """真流式下载（M10.6）：语义错误在此抛出，OV 出错时客户端拿到错误信封而非半截 200。

    生命周期：

    1. 解析视角并构造客户端（语义错误 → ``BrowseViewError``）；
    2. 手动进入 ``stream_download`` 上下文——OV ≥ 400 或连接失败在此抛 ``OpenVikingError``，
       尚未向客户端发出任何字节，全局处理器照常转错误信封；此时就地关闭客户端；
    3. 成功后写代看审计（仅代看他人），返回 ``StreamResponse``：上游流与客户端的关闭
       责任移交给响应体生成器的 ``finally``（正常耗尽 / 中途出错 / 客户端断开三态都覆盖）。
    """
    target = await resolve_view(db, auth, as_user_id)
    data_api = await data_client_for(db, target)
    ctx = data_api.stream_download(uri)
    try:
        resp = await ctx.__aenter__()
    except BaseException:
        # 进入失败：上游流已被 OVClient.stream 的错误处理关闭，客户端连接池在此就地关闭
        await data_api.c.aclose()
        raise
    try:
        if target.user_id != auth.user.id:
            await record_audit(
                db,
                BROWSE_IMPERSONATE_ACTION,
                actor=auth,
                tenant_id=auth.ov_tenant_id,
                target_type=BROWSE_TARGET_TYPE,
                target_id=str(target.user_id),
                detail={"endpoint": request.url.path, "as_user_id": target.user_id},
                ip=_client_ip(request),
            )
        filename = uri.rstrip("/").rsplit("/", 1)[-1] or "download"
        headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"}
        content_length = resp.headers.get("content-length")
        if content_length is not None:
            headers["Content-Length"] = content_length
        return StreamResponse(
            _upstream_chunks(resp, ctx, data_api, request),
            media_type=resp.headers.get("content-type"),
            headers=headers,
        )
    except BaseException:
        # 构造响应阶段的意外失败：上游流与客户端都不能留活口
        await _close_quietly(ctx, data_api)
        raise


async def _upstream_chunks(
    resp: httpx.Response, ctx, data_api: OVDataAPI, request
) -> AsyncIterator[bytes]:
    """逐块转发上游字节；中途出错只记方法/路径/异常类型名，让异常继续冒泡（连接被中止）。

    不得把错误包装成一段拼在文件末尾的内容。三种收尾（正常耗尽 / 上游错误 / 客户端断开）
    都经 ``finally`` 关闭上游流与客户端。
    """
    try:
        async for chunk in resp.aiter_bytes():
            yield chunk
    except httpx.HTTPError as exc:
        # 响应头已发出、无法再改状态码：只记摘要（不记块内容与参数），异常继续冒泡中止连接
        logger.warning(
            "[OV下载中断] {} {} | error={}", request.method, request.url.path, type(exc).__name__
        )
        raise
    finally:
        await ctx.__aexit__(None, None, None)
        await data_api.c.aclose()


async def _close_quietly(ctx, data_api: OVDataAPI) -> None:
    """构造响应失败的收尾：先关上游流再关客户端，次生异常不外抛。"""
    try:
        await ctx.__aexit__(None, None, None)
    except Exception:  # noqa: BLE001 - 收尾阶段的次生异常不再外抛
        pass
    await data_api.c.aclose()
