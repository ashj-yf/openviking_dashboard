"""数据面 API 封装：用账户内用户身份 key 访问（X-OpenViking-Account + Bearer）。

BRW 用户数据看板经本封装访问 OV 数据面：调用方传入被看用户的留存 key
（``tenant_admin_client(ov_account_id, user_key, user=ov_user_id)``），
root key 访问数据面会 403。具体返回结构以服务端 OpenAPI/实际响应为准，
这里只做薄封装、原样透传。

留痕（99 Q10 拍板）：``content/abstract``、``content/overview`` 不封装——
模型调用类不开放（BRW-5）；``search/recall`` 不封装——session 定向检索
管理后台不适用。
资源浏览走 ``fs_ls("viking://resources")``；``/api/v1/resources`` 仅存在 POST
（写入）形态（v0.5.4 真机），写入端点不在数据面封装范围。
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx

from app.plugin.module_ov_openviking.client import OVClient


class OVDataAPI:
    """OpenViking 数据面 API 薄封装（文件、内容、技能、会话、检索与 ACL）。"""

    def __init__(self, client: OVClient) -> None:
        self.c = client

    async def list_skills(self, params: dict[str, Any] | None = None) -> Any:
        """列出技能（GET /api/v1/skills）。"""
        return await self.c.request("GET", "/api/v1/skills", params=params)

    async def list_sessions(self, params: dict[str, Any] | None = None) -> Any:
        """列出会话（GET /api/v1/sessions）。"""
        return await self.c.request("GET", "/api/v1/sessions", params=params)

    async def fs_tree(self, uri: str, level_limit: int = 2) -> Any:
        """目录树。

        ``uri`` 必须为 ``viking://`` 形式，裸路径（如 ``/``）服务端 400 INVALID_URI。
        ``level_limit`` 为目录层级上限（服务端默认 3），此处默认 2 沿用旧 depth 语义。
        """
        return await self.c.request(
            "GET", "/api/v1/fs/tree", params={"uri": uri, "level_limit": level_limit}
        )

    async def fs_ls(self, uri: str) -> Any:
        """列目录。``uri`` 必须为 ``viking://`` 形式，裸路径服务端 400 INVALID_URI。"""
        return await self.c.request("GET", "/api/v1/fs/ls", params={"uri": uri})

    async def fs_stat(self, uri: str) -> Any:
        """文件元信息。``uri`` 必须为 ``viking://`` 形式，裸路径服务端 400 INVALID_URI。"""
        return await self.c.request("GET", "/api/v1/fs/stat", params={"uri": uri})

    async def fs_attrs(self, uri: str) -> Any:
        """扩展元信息（v0.5.4 fs/attrs：GET query 必填 ``uri``）。"""
        return await self.c.request("GET", "/api/v1/fs/attrs", params={"uri": uri})

    async def get_skill(
        self,
        skill_name: str,
        *,
        include_content: bool = False,
        include_files: bool = False,
        include_source: bool = False,
        level: int | None = None,
    ) -> Any:
        """技能详情（GET /skills/{skill_name}）；非 None/非默认 False 才入 query。"""
        params: dict[str, Any] = {}
        if include_content:
            params["include_content"] = True
        if include_files:
            params["include_files"] = True
        if include_source:
            params["include_source"] = True
        if level is not None:
            params["level"] = level
        return await self.c.request(
            "GET", f"/api/v1/skills/{skill_name}", params=params or None
        )

    async def content_read(
        self,
        uri: str,
        *,
        offset: int | None = None,
        limit: int | None = None,
        raw: bool = False,
    ) -> Any:
        """读内容（GET /content/read：``uri`` 必填，``offset/limit/raw`` 可选）。"""
        params: dict[str, Any] = {"uri": uri}
        if offset is not None:
            params["offset"] = offset
        if limit is not None:
            params["limit"] = limit
        if raw:
            params["raw"] = True
        return await self.c.request("GET", "/api/v1/content/read", params=params)

    async def content_download(self, uri: str) -> httpx.Response:
        """下载内容（GET /content/download），返回 httpx.Response 原始对象。

        不走 ``request`` 的剥壳与 json 解析，保留向后兼容；大文件真流式场景优先使用
        :meth:`stream_download`。复用 client 的默认头（Bearer + account/user 断言）
        与超时配置，非 2xx 统一抛 ``OpenVikingError``。
        """
        return await self.c.request_raw(
            "GET", "/api/v1/content/download", params={"uri": uri}
        )

    @asynccontextmanager
    async def stream_download(self, uri: str) -> AsyncIterator[httpx.Response]:
        """真流式下载内容（GET /content/download），不整包缓冲响应体。

        调用方通过 ``async with data_api.stream_download(uri) as resp:`` 迭代
        ``resp.aiter_bytes()`` 转发响应块，退出上下文自动关闭上游流连接。
        """
        async with self.c.stream(
            "GET", "/api/v1/content/download", params={"uri": uri}
        ) as resp:
            yield resp

    async def session_detail(self, session_id: str) -> Any:
        """会话详情（GET /sessions/{session_id}）。"""
        return await self.c.request("GET", f"/api/v1/sessions/{session_id}")

    async def session_context(self, session_id: str) -> Any:
        """会话上下文（GET /sessions/{session_id}/context）。"""
        return await self.c.request("GET", f"/api/v1/sessions/{session_id}/context")

    async def session_tool_results(self, session_id: str) -> Any:
        """会话工具结果（GET /sessions/{session_id}/tool-results）。"""
        return await self.c.request(
            "GET", f"/api/v1/sessions/{session_id}/tool-results"
        )

    async def find(self, query: str, **kwargs: Any) -> Any:
        """语义检索（POST /api/v1/search/find）。"""
        body: dict[str, Any] = {"query": query, **kwargs}
        return await self.c.request("POST", "/api/v1/search/find", json=body)

    async def grep(self, pattern: str, uri: str, **kwargs: Any) -> Any:
        """内容检索。

        ``uri`` 必须为 ``viking://`` 形式，裸路径服务端 400 INVALID_URI；
        ``pattern`` 与 ``uri`` 均为 body 必填字段。
        """
        body: dict[str, Any] = {"pattern": pattern, "uri": uri, **kwargs}
        return await self.c.request("POST", "/api/v1/search/grep", json=body)

    async def glob(self, pattern: str, uri: str, **kwargs: Any) -> Any:
        """模式匹配检索（POST /search/glob），与 grep 同形：``pattern`` body 必填。

        v0.5.4 契约中 ``uri`` 有默认值 ``viking://``；封装层仍要求显式传入，
        由路由层白名单校验 ``viking://`` 前缀。
        """
        body: dict[str, Any] = {"pattern": pattern, "uri": uri, **kwargs}
        return await self.c.request("POST", "/api/v1/search/glob", json=body)

    async def acl_get(self, params: dict[str, Any] | None = None) -> Any:
        """读取 ACL。``params`` 必须含必填 query 参数 ``uri``（``viking://`` 形式）。"""
        return await self.c.request("GET", "/api/v1/acl", params=params)
