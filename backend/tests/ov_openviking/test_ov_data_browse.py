"""OVDataAPI 增补封装（B1）：fs_attrs / get_skill / content_* / session_* / glob。

契约源：tests/ov_openviking/fixtures/openapi-v0.5.4.json。
- fs/attrs GET query 必填 ``uri``；
- skills/{name} GET 可选 ``include_content/include_files/include_source/level``；
- content/read GET ``uri`` + ``offset/limit/raw``；content/download GET ``uri``；
- sessions/{id}[/context|/tool-results] GET；
- search/glob POST body 必填 ``pattern``（uri 契约默认 ``viking://``）。
"""

import json
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from app.plugin.module_ov_openviking.client import (
    OVClient,
    reset_test_transport,
    set_test_transport,
)
from app.plugin.module_ov_openviking.data import OVDataAPI

_OPENAPI_FIXTURE = Path(__file__).parent / "fixtures" / "openapi-v0.5.4.json"


@pytest.fixture
def mock_transport():
    holder: dict = {}

    def _handler(request: httpx.Request) -> httpx.Response:
        holder["request"] = request
        return holder["handler"](request)

    set_test_transport(httpx.MockTransport(_handler))
    yield holder
    reset_test_transport()


@pytest.fixture
async def api() -> AsyncIterator[OVDataAPI]:
    async with OVClient("k") as client:
        yield OVDataAPI(client)


async def test_fs_attrs_sends_uri_query(mock_transport, api):
    mock_transport["handler"] = lambda req: httpx.Response(200, json={})

    await api.fs_attrs("viking://user/u1")

    req = mock_transport["request"]
    assert req.method == "GET"
    assert req.url.path == "/api/v1/fs/attrs"
    assert req.url.params["uri"] == "viking://user/u1"


async def test_get_skill_only_non_none_params(mock_transport, api):
    mock_transport["handler"] = lambda req: httpx.Response(200, json={})

    await api.get_skill("my-skill", include_content=True, level=2)

    req = mock_transport["request"]
    assert req.method == "GET"
    assert req.url.path == "/api/v1/skills/my-skill"
    assert req.url.params["include_content"] == "true"
    assert req.url.params["level"] == "2"
    assert "include_files" not in req.url.params
    assert "include_source" not in req.url.params


async def test_get_skill_no_params(mock_transport, api):
    mock_transport["handler"] = lambda req: httpx.Response(200, json={})

    await api.get_skill("my-skill")

    assert (
        mock_transport["request"].url.params.keys()
        & {"include_content", "include_files", "include_source", "level"}
        == set()
    )


async def test_content_read_params(mock_transport, api):
    mock_transport["handler"] = lambda req: httpx.Response(200, json={})

    await api.content_read("viking://u/n.md", offset=10, limit=5, raw=True)

    req = mock_transport["request"]
    assert req.url.path == "/api/v1/content/read"
    assert req.url.params["uri"] == "viking://u/n.md"
    assert req.url.params["offset"] == "10"
    assert req.url.params["limit"] == "5"
    assert req.url.params["raw"] == "true"


async def test_content_read_defaults_no_optional_params(mock_transport, api):
    mock_transport["handler"] = lambda req: httpx.Response(200, json={})

    await api.content_read("viking://u/n.md")

    assert set(mock_transport["request"].url.params.keys()) == {"uri"}


async def test_content_download_returns_raw_response(mock_transport, api):
    """download 返回 httpx.Response 原始对象（不剥壳、不 json 解析），供流式透传。"""
    payload = b"\x89PNG-fake"
    mock_transport["handler"] = lambda req: httpx.Response(
        200, content=payload, headers={"content-type": "image/png"}
    )

    resp = await api.content_download("viking://u/pic.png")

    assert isinstance(resp, httpx.Response)
    assert resp.content == payload
    assert resp.headers["content-type"] == "image/png"
    req = mock_transport["request"]
    assert req.url.path == "/api/v1/content/download"
    assert req.url.params["uri"] == "viking://u/pic.png"


async def test_content_download_default_headers_and_timeout_reused(mock_transport):
    """download 与 request 共用默认头（Bearer + account/user）与超时配置。"""
    mock_transport["handler"] = lambda req: httpx.Response(200, content=b"x")
    async with OVClient("k", account="acct-a", user="ov-u") as client:
        data_api = OVDataAPI(client)
        resp = await data_api.content_download("viking://u/f")

    assert resp.request.headers["authorization"] == "Bearer k"
    assert resp.request.headers["x-openviking-account"] == "acct-a"
    assert resp.request.headers["x-openviking-user"] == "ov-u"


async def test_session_detail_context_tool_results_paths(mock_transport, api):
    mock_transport["handler"] = lambda req: httpx.Response(200, json={})

    await api.session_detail("s1")
    assert mock_transport["request"].url.path == "/api/v1/sessions/s1"

    await api.session_context("s1")
    assert mock_transport["request"].url.path == "/api/v1/sessions/s1/context"

    await api.session_tool_results("s1")
    assert mock_transport["request"].url.path == "/api/v1/sessions/s1/tool-results"


async def test_glob_body_uses_pattern_and_uri(mock_transport, api):
    mock_transport["handler"] = lambda req: httpx.Response(200, json={})

    await api.glob("**/*.md", "viking://resources", node_limit=32)

    req = mock_transport["request"]
    assert req.method == "POST"
    assert req.url.path == "/api/v1/search/glob"
    body = json.loads(req.content)
    assert body["pattern"] == "**/*.md"
    assert body["uri"] == "viking://resources"
    assert body["node_limit"] == 32


async def test_glob_kwargs_passthrough(mock_transport, api):
    mock_transport["handler"] = lambda req: httpx.Response(200, json={})

    await api.glob("p", "viking://resources", tags=["t"])

    assert json.loads(mock_transport["request"].content)["tags"] == ["t"]


def test_openapi_v054_fixture_covers_wrapped_data_paths():
    """验证自包含的 v0.5.4 OpenAPI fixture 包含 OVDataAPI 封装的全部路径与方法。"""
    spec = json.loads(_OPENAPI_FIXTURE.read_text(encoding="utf-8"))
    paths = spec["paths"]
    expected = {
        "/api/v1/skills": "get",
        "/api/v1/skills/{skill_name}": "get",
        "/api/v1/sessions": "get",
        "/api/v1/sessions/{session_id}": "get",
        "/api/v1/sessions/{session_id}/context": "get",
        "/api/v1/sessions/{session_id}/tool-results": "get",
        "/api/v1/fs/tree": "get",
        "/api/v1/fs/ls": "get",
        "/api/v1/fs/stat": "get",
        "/api/v1/fs/attrs": "get",
        "/api/v1/content/read": "get",
        "/api/v1/content/download": "get",
        "/api/v1/search/find": "post",
        "/api/v1/search/grep": "post",
        "/api/v1/search/glob": "post",
        "/api/v1/acl": "get",
    }
    for path, method in expected.items():
        assert path in paths, f"fixture 缺少路径: {path}"
        assert method in paths[path], f"fixture 路径 {path} 缺少方法 {method}"
