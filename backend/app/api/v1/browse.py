"""BRW 用户数据看板代理路由：全部登录态，参数白名单透传，统一错误映射。

- 所有端点支持可选 ``?as_user_id=<int>``（代看：admin 任意 / team_admin 本团队 /
  user 仅本人，越权 403）；
- ``uri`` 参数必须为 ``viking://`` 前缀（422）；
- OV 错误冒泡全局 handler 映射 ``{"detail", "ov_status"}``；
- 仅代看他人且 OV 调用成功时逐条写 ``browse.impersonate`` 审计。
"""
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from app.core.deps import CurrentUser, DBSession
from app.services import browse_service
from app.services.browse_service import BrowseViewError

router = APIRouter(prefix="/browse", tags=["browse"])

_VIKING_URI = r"^viking://"


async def _view_call(
    db: DBSession,
    request: Request,
    current: CurrentUser,
    endpoint: str,
    invoke,
    as_user_id: int | None,
) -> Any:
    """统一包装：视角解析 + 代看审计 + 语义异常转 HTTP。OV 错误保持冒泡。"""
    try:
        return await browse_service.call_view(
            db, current, endpoint, invoke, as_user_id=as_user_id
        )
    except BrowseViewError as exc:
        raise HTTPException(exc.status_code, exc.detail) from exc


# ---------------------------------------------------------------------------
# Skills
# ---------------------------------------------------------------------------


@router.get("/skills")
async def browse_skills(
    db: DBSession,
    request: Request,
    current: CurrentUser,
    as_user_id: int | None = None,
    node_limit: int | None = None,
) -> Any:
    params = {"node_limit": node_limit} if node_limit is not None else None
    return await _view_call(
        db, request, current, request.url.path,
        lambda api: api.list_skills(params), as_user_id,
    )


@router.get("/skills/{skill_name}")
async def browse_skill_detail(
    db: DBSession,
    request: Request,
    current: CurrentUser,
    skill_name: str,
    as_user_id: int | None = None,
    include_content: bool = False,
    include_files: bool = False,
    include_source: bool = False,
    level: int | None = None,
) -> Any:
    return await _view_call(
        db, request, current, request.url.path,
        lambda api: api.get_skill(
            skill_name,
            include_content=include_content,
            include_files=include_files,
            include_source=include_source,
            level=level,
        ),
        as_user_id,
    )


# ---------------------------------------------------------------------------
# fs
# ---------------------------------------------------------------------------


@router.get("/fs/tree")
async def browse_fs_tree(
    db: DBSession,
    request: Request,
    current: CurrentUser,
    uri: Annotated[str, Query(pattern=_VIKING_URI)],
    as_user_id: int | None = None,
    level_limit: int = 2,
) -> Any:
    return await _view_call(
        db, request, current, request.url.path,
        lambda api: api.fs_tree(uri, level_limit), as_user_id,
    )


@router.get("/fs/ls")
async def browse_fs_ls(
    db: DBSession,
    request: Request,
    current: CurrentUser,
    uri: Annotated[str, Query(pattern=_VIKING_URI)],
    as_user_id: int | None = None,
) -> Any:
    return await _view_call(
        db, request, current, request.url.path,
        lambda api: api.fs_ls(uri), as_user_id,
    )


@router.get("/fs/stat")
async def browse_fs_stat(
    db: DBSession,
    request: Request,
    current: CurrentUser,
    uri: Annotated[str, Query(pattern=_VIKING_URI)],
    as_user_id: int | None = None,
) -> Any:
    return await _view_call(
        db, request, current, request.url.path,
        lambda api: api.fs_stat(uri), as_user_id,
    )


@router.get("/fs/attrs")
async def browse_fs_attrs(
    db: DBSession,
    request: Request,
    current: CurrentUser,
    uri: Annotated[str, Query(pattern=_VIKING_URI)],
    as_user_id: int | None = None,
) -> Any:
    return await _view_call(
        db, request, current, request.url.path,
        lambda api: api.fs_attrs(uri), as_user_id,
    )


# ---------------------------------------------------------------------------
# content
# ---------------------------------------------------------------------------


@router.get("/content/read")
async def browse_content_read(
    db: DBSession,
    request: Request,
    current: CurrentUser,
    uri: Annotated[str, Query(pattern=_VIKING_URI)],
    as_user_id: int | None = None,
    offset: int | None = None,
    limit: int | None = None,
    raw: bool = False,
) -> Any:
    result = await _view_call(
        db, request, current, request.url.path,
        lambda api: api.content_read(uri, offset=offset, limit=limit, raw=raw),
        as_user_id,
    )
    try:
        browse_service.check_content_size(result)
    except BrowseViewError as exc:
        raise HTTPException(exc.status_code, exc.detail) from exc
    return result


@router.get("/content/download")
async def browse_content_download(
    db: DBSession,
    request: Request,
    current: CurrentUser,
    uri: Annotated[str, Query(pattern=_VIKING_URI)],
    as_user_id: int | None = None,
) -> StreamingResponse:
    """流式透传 OV 原始响应（不落盘）；OV 错误冒泡全局 handler。"""
    from urllib.parse import quote

    try:
        target = await browse_service.resolve_view(db, current, as_user_id)
        data_api, _ = await browse_service.data_client_for(db, target)
        resp = await data_api.content_download(uri)
    except BrowseViewError as exc:
        raise HTTPException(exc.status_code, exc.detail) from exc
    if target.id != current.id:
        await browse_service.audit_impersonate(db, current, target, request.url.path)
    filename = uri.rstrip("/").rsplit("/", 1)[-1] or "download"
    headers = {
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"
    }
    return StreamingResponse(
        iter([resp.content]),
        media_type=resp.headers.get("content-type"),
        headers=headers,
    )


# ---------------------------------------------------------------------------
# sessions
# ---------------------------------------------------------------------------


@router.get("/sessions")
async def browse_sessions(
    db: DBSession,
    request: Request,
    current: CurrentUser,
    as_user_id: int | None = None,
) -> Any:
    return await _view_call(
        db, request, current, request.url.path,
        lambda api: api.list_sessions(), as_user_id,
    )


@router.get("/sessions/{session_id}")
async def browse_session_detail(
    db: DBSession,
    request: Request,
    current: CurrentUser,
    session_id: str,
    as_user_id: int | None = None,
) -> Any:
    return await _view_call(
        db, request, current, request.url.path,
        lambda api: api.session_detail(session_id), as_user_id,
    )


@router.get("/sessions/{session_id}/context")
async def browse_session_context(
    db: DBSession,
    request: Request,
    current: CurrentUser,
    session_id: str,
    as_user_id: int | None = None,
) -> Any:
    return await _view_call(
        db, request, current, request.url.path,
        lambda api: api.session_context(session_id), as_user_id,
    )


@router.get("/sessions/{session_id}/tool-results")
async def browse_session_tool_results(
    db: DBSession,
    request: Request,
    current: CurrentUser,
    session_id: str,
    as_user_id: int | None = None,
) -> Any:
    return await _view_call(
        db, request, current, request.url.path,
        lambda api: api.session_tool_results(session_id), as_user_id,
    )


# ---------------------------------------------------------------------------
# search
# ---------------------------------------------------------------------------


class FindBody(BaseModel):
    """search/find 白名单 body（v0.5.4 FindRequest 子集，未知字段 422）。"""

    model_config = ConfigDict(extra="forbid")

    query: str
    limit: int | None = None
    score_threshold: float | None = None
    filter: dict[str, Any] | None = None
    tags: list[str] | None = None
    level: Any = None
    read_content: bool | None = None


class GrepBody(BaseModel):
    """search/grep 白名单 body（pattern/uri 必填，uri 校验 viking:// 前缀）。"""

    model_config = ConfigDict(extra="forbid")

    pattern: str
    uri: str = Field(pattern=_VIKING_URI)
    exclude_uri: str | None = None
    case_insensitive: bool | None = None
    node_limit: int | None = None
    level_limit: int | None = None
    tags: list[str] | None = None
    include_tags: bool | None = None
    before_context: int | None = None
    after_context: int | None = None


class GlobBody(BaseModel):
    """search/glob 白名单 body（pattern/uri 必填，uri 校验 viking:// 前缀）。"""

    model_config = ConfigDict(extra="forbid")

    pattern: str
    uri: str = Field(pattern=_VIKING_URI)
    node_limit: int | None = None
    extra_fields: list[str] | None = None
    tags: list[str] | None = None
    include_tags: bool | None = None


def _body_kwargs(body: BaseModel) -> dict[str, Any]:
    return body.model_dump(exclude_none=True, exclude_unset=True)


@router.post("/search/find")
async def browse_search_find(
    db: DBSession,
    request: Request,
    current: CurrentUser,
    body: FindBody,
    as_user_id: int | None = None,
) -> Any:
    payload = _body_kwargs(body)
    query = payload.pop("query")
    return await _view_call(
        db, request, current, request.url.path,
        lambda api: api.find(query, **payload), as_user_id,
    )


@router.post("/search/grep")
async def browse_search_grep(
    db: DBSession,
    request: Request,
    current: CurrentUser,
    body: GrepBody,
    as_user_id: int | None = None,
) -> Any:
    payload = _body_kwargs(body)
    pattern = payload.pop("pattern")
    uri = payload.pop("uri")
    return await _view_call(
        db, request, current, request.url.path,
        lambda api: api.grep(pattern, uri, **payload), as_user_id,
    )


@router.post("/search/glob")
async def browse_search_glob(
    db: DBSession,
    request: Request,
    current: CurrentUser,
    body: GlobBody,
    as_user_id: int | None = None,
) -> Any:
    payload = _body_kwargs(body)
    pattern = payload.pop("pattern")
    uri = payload.pop("uri")
    return await _view_call(
        db, request, current, request.url.path,
        lambda api: api.glob(pattern, uri, **payload), as_user_id,
    )
