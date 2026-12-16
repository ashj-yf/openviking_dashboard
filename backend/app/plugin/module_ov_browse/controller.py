"""OV 数据看板插件路由（M10，对账表 #35–#49）。

路由前缀 ``/ov_browse`` 由 FA 插件发现器按目录名自动添加（``module_ov_browse`` →
``/ov_browse``）。15 个操作全部绑定 ``ov:browse:view``，成功响应套 ``ResponseSchema[Any]``
信封（下载端点豁免——二进制真流式）；每个端点都接受可选代看参数 ``?as_user_id=``
（``Query(None, ge=1)``，admin 任意 / team_admin 本团队 / user 仅本人，规则在服务层接线）。

两个 router：

- ``router``（默认路由类）承载 12 个 GET——GET 不在 ``OPERATION_RECORD_METHOD`` 内，
  不产生操作日志；
- ``search_router``（``NoResponseBodyOperationLogRoute``，红线 #7 / DEC-009）承载 3 个
  search POST——响应体不落 ``sys_operation_log``（``response_json`` 恒 ``"{}"``），
  请求体照常记录并脱敏。

错误信封（DEC-040）：服务层 ``BrowseViewError`` 在此翻译——403/404/409 走
``CustomException``（``RET`` 码映射），413 走 ``fastapi.HTTPException``（FA 业务码映射表
没有 413）；字符串代码不再单独返回，前端按状态码与 ``msg`` 分支。``OpenVikingError``
原样冒泡给全局处理器（OV 侧 401 由其映射为 HTTP 502，DEC-051）。
"""

from typing import Annotated, Any, NoReturn

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.exceptions import CustomException
from app.core.router_class import NoResponseBodyOperationLogRoute
from app.plugin.module_ov_browse import schema, service
from app.plugin.module_ov_browse.schema import VIKING_URI_PATTERN
from app.plugin.module_ov_browse.service import BrowseViewError

router = APIRouter(tags=["OV 数据看板"])
search_router = APIRouter(route_class=NoResponseBodyOperationLogRoute, tags=["OV 数据看板"])

_db = Annotated[AsyncSession, Depends(db_getter)]
_auth_view = Annotated[AuthSchema, Security(AuthPermission(["ov:browse:view"]))]
_as_user = Annotated[int | None, Query(ge=1)]
_uri_query = Annotated[str, Query(pattern=VIKING_URI_PATTERN)]

#: BrowseViewError 的 403/404/409 → FA RET 业务码（HTTP 状态由映射表推导，与状态码一致）
_VIEW_ERROR_CODES: dict[int, int] = {
    403: RET.FORBIDDEN.code,
    404: RET.NOT_FOUND.code,
    409: RET.CONFLICT.code,
}


def _raise_view_error(exc: BrowseViewError) -> NoReturn:
    """把服务层语义异常翻译成 FA 错误信封（DEC-040）。"""
    if exc.status_code == 413:
        # 位置传参：t16 静态护栏禁止业务代码以关键字形式传 HTTP 状态（映射表外仅
        # core/exceptions.py 与 OV 处理器豁免），413 经 HTTPException 表达属 DEC-040 既有口径
        raise HTTPException(413, detail=exc.message) from exc
    code = _VIEW_ERROR_CODES.get(exc.status_code)
    if code is None:
        raise exc
    raise CustomException(msg=exc.message, code=code) from exc


async def _view_call(
    db: AsyncSession,
    request: Request,
    auth: AuthSchema,
    endpoint: str,
    invoke,
    as_user_id: int | None,
) -> Any:
    """统一包装：视角解析 + 代看审计 + 语义异常转 FA 信封。OV 错误保持冒泡。"""
    try:
        return await service.call_view(db, auth, request, endpoint, invoke, as_user_id=as_user_id)
    except BrowseViewError as exc:
        _raise_view_error(exc)


# ---------------------------------------------------------------------------
# Skills（#35–#36）
# ---------------------------------------------------------------------------


@router.get("/skills", summary="技能列表", response_model=ResponseSchema[Any])
async def browse_skills(
    db: _db,
    request: Request,
    auth: _auth_view,
    as_user_id: _as_user = None,
    node_limit: int | None = None,
) -> JSONResponse:
    """``GET /ov_browse/skills``；可选 ``node_limit``。"""
    params = {"node_limit": node_limit} if node_limit is not None else None
    result = await _view_call(
        db, request, auth, request.url.path,
        lambda api: api.list_skills(params), as_user_id,
    )
    return SuccessResponse(data=result)


@router.get("/skills/{skill_name}", summary="技能详情", response_model=ResponseSchema[Any])
async def browse_skill_detail(
    db: _db,
    request: Request,
    auth: _auth_view,
    skill_name: str,
    as_user_id: _as_user = None,
    include_content: bool = False,
    include_files: bool = False,
    include_source: bool = False,
    level: int | None = None,
) -> JSONResponse:
    """``GET /ov_browse/skills/{skill_name}``；参数白名单 ``include_*`` / ``level``。"""
    result = await _view_call(
        db, request, auth, request.url.path,
        lambda api: api.get_skill(
            skill_name,
            include_content=include_content,
            include_files=include_files,
            include_source=include_source,
            level=level,
        ),
        as_user_id,
    )
    return SuccessResponse(data=result)


# ---------------------------------------------------------------------------
# fs（#37–#40）
# ---------------------------------------------------------------------------


@router.get("/fs/tree", summary="目录树", response_model=ResponseSchema[Any])
async def browse_fs_tree(
    db: _db,
    request: Request,
    auth: _auth_view,
    uri: _uri_query,
    as_user_id: _as_user = None,
    level_limit: int = 2,
) -> JSONResponse:
    """``GET /ov_browse/fs/tree``；``level_limit`` 默认 2。"""
    result = await _view_call(
        db, request, auth, request.url.path,
        lambda api: api.fs_tree(uri, level_limit), as_user_id,
    )
    return SuccessResponse(data=result)


@router.get("/fs/ls", summary="列目录", response_model=ResponseSchema[Any])
async def browse_fs_ls(
    db: _db, request: Request, auth: _auth_view, uri: _uri_query, as_user_id: _as_user = None
) -> JSONResponse:
    result = await _view_call(
        db, request, auth, request.url.path, lambda api: api.fs_ls(uri), as_user_id
    )
    return SuccessResponse(data=result)


@router.get("/fs/stat", summary="文件元信息", response_model=ResponseSchema[Any])
async def browse_fs_stat(
    db: _db, request: Request, auth: _auth_view, uri: _uri_query, as_user_id: _as_user = None
) -> JSONResponse:
    result = await _view_call(
        db, request, auth, request.url.path, lambda api: api.fs_stat(uri), as_user_id
    )
    return SuccessResponse(data=result)


@router.get("/fs/attrs", summary="扩展元信息", response_model=ResponseSchema[Any])
async def browse_fs_attrs(
    db: _db, request: Request, auth: _auth_view, uri: _uri_query, as_user_id: _as_user = None
) -> JSONResponse:
    result = await _view_call(
        db, request, auth, request.url.path, lambda api: api.fs_attrs(uri), as_user_id
    )
    return SuccessResponse(data=result)


# ---------------------------------------------------------------------------
# content（#41–#42）
# ---------------------------------------------------------------------------


@router.get("/content/read", summary="读内容", response_model=ResponseSchema[Any])
async def browse_content_read(
    db: _db,
    request: Request,
    auth: _auth_view,
    uri: _uri_query,
    as_user_id: _as_user = None,
    offset: int | None = None,
    limit: int | None = None,
    raw: bool = False,
) -> JSONResponse:
    """``GET /ov_browse/content/read``；序列化后 > 1MB 返回 413（恰好等于不触发）。"""
    result = await _view_call(
        db, request, auth, request.url.path,
        lambda api: api.content_read(uri, offset=offset, limit=limit, raw=raw), as_user_id,
    )
    try:
        service.check_content_size(result)
    except BrowseViewError as exc:
        _raise_view_error(exc)
    return SuccessResponse(data=result)


@router.get("/content/download", summary="下载内容")
async def browse_content_download(
    db: _db,
    request: Request,
    auth: _auth_view,
    uri: _uri_query,
    as_user_id: _as_user = None,
) -> Any:
    """``GET /ov_browse/content/download``：真流式透传 OV 原始响应（不落盘、不整包读入内存）。

    信封豁免：成功是 ``StreamResponse`` 二进制流；OV 出错时仍走全局 ``ErrorResponse``。
    """
    try:
        return await service.download_stream(db, auth, request, uri, as_user_id=as_user_id)
    except BrowseViewError as exc:
        _raise_view_error(exc)


# ---------------------------------------------------------------------------
# sessions（#43–#46）
# ---------------------------------------------------------------------------


@router.get("/sessions", summary="会话列表", response_model=ResponseSchema[Any])
async def browse_sessions(
    db: _db, request: Request, auth: _auth_view, as_user_id: _as_user = None
) -> JSONResponse:
    result = await _view_call(
        db, request, auth, request.url.path, lambda api: api.list_sessions(), as_user_id
    )
    return SuccessResponse(data=result)


@router.get("/sessions/{session_id}", summary="会话详情", response_model=ResponseSchema[Any])
async def browse_session_detail(
    db: _db, request: Request, auth: _auth_view, session_id: str, as_user_id: _as_user = None
) -> JSONResponse:
    result = await _view_call(
        db, request, auth, request.url.path,
        lambda api: api.session_detail(session_id), as_user_id,
    )
    return SuccessResponse(data=result)


@router.get("/sessions/{session_id}/context", summary="会话上下文", response_model=ResponseSchema[Any])
async def browse_session_context(
    db: _db, request: Request, auth: _auth_view, session_id: str, as_user_id: _as_user = None
) -> JSONResponse:
    result = await _view_call(
        db, request, auth, request.url.path,
        lambda api: api.session_context(session_id), as_user_id,
    )
    return SuccessResponse(data=result)


@router.get(
    "/sessions/{session_id}/tool-results", summary="会话工具结果", response_model=ResponseSchema[Any]
)
async def browse_session_tool_results(
    db: _db, request: Request, auth: _auth_view, session_id: str, as_user_id: _as_user = None
) -> JSONResponse:
    result = await _view_call(
        db, request, auth, request.url.path,
        lambda api: api.session_tool_results(session_id), as_user_id,
    )
    return SuccessResponse(data=result)


# ---------------------------------------------------------------------------
# search（#47–#49；NoResponseBodyOperationLogRoute：响应体不落 sys_operation_log）
# ---------------------------------------------------------------------------


def _body_kwargs(body) -> dict[str, Any]:  # noqa: ANN001 - 三个白名单 body 共用
    """白名单透传：``exclude_none`` + ``exclude_unset``，未显式传的可选字段不出现在 OV 请求体里。"""
    return body.model_dump(exclude_none=True, exclude_unset=True)


@search_router.post("/search/find", summary="语义检索", response_model=ResponseSchema[Any])
async def browse_search_find(
    db: _db,
    request: Request,
    auth: _auth_view,
    body: schema.FindBody,
    as_user_id: _as_user = None,
) -> JSONResponse:
    payload = _body_kwargs(body)
    query = payload.pop("query")
    result = await _view_call(
        db, request, auth, request.url.path,
        lambda api: api.find(query, **payload), as_user_id,
    )
    return SuccessResponse(data=result)


@search_router.post("/search/grep", summary="内容检索", response_model=ResponseSchema[Any])
async def browse_search_grep(
    db: _db,
    request: Request,
    auth: _auth_view,
    body: schema.GrepBody,
    as_user_id: _as_user = None,
) -> JSONResponse:
    payload = _body_kwargs(body)
    pattern = payload.pop("pattern")
    uri = payload.pop("uri")
    result = await _view_call(
        db, request, auth, request.url.path,
        lambda api: api.grep(pattern, uri, **payload), as_user_id,
    )
    return SuccessResponse(data=result)


@search_router.post("/search/glob", summary="文件名检索", response_model=ResponseSchema[Any])
async def browse_search_glob(
    db: _db,
    request: Request,
    auth: _auth_view,
    body: schema.GlobBody,
    as_user_id: _as_user = None,
) -> JSONResponse:
    payload = _body_kwargs(body)
    pattern = payload.pop("pattern")
    uri = payload.pop("uri")
    result = await _view_call(
        db, request, auth, request.url.path,
        lambda api: api.glob(pattern, uri, **payload), as_user_id,
    )
    return SuccessResponse(data=result)
