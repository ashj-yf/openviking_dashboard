"""OV 数据面薄封装参数契约：fs/grep/find 与真流式 stream_download。

真机契约见 tests/ov_openviking/fixtures/openapi-v0.5.4.json：
- fs/tree|ls|stat GET query 必填 ``uri``；fs/tree 另有 int 型 ``level_limit``；
- search/grep POST body 必填 ``uri``+``pattern``；search/find POST body 为 ``query``；
- 裸 ``/`` 路径真机 400 INVALID_URI，所有 uri 必须为 ``viking://`` 形式。

共享夹具见同目录 ``conftest.py``；异步用例显式标注 ``@pytest.mark.asyncio``。
"""

import json

import httpx
import pytest

from app.plugin.module_ov_openviking.client import OpenVikingError, OVClient
from app.plugin.module_ov_openviking.data import OVDataAPI


@pytest.mark.asyncio
async def test_fs_tree_sends_uri_and_level_limit_query(mock_transport, api):
    mock_transport["handler"] = lambda req: httpx.Response(200, json={"ok": True})

    result = await api.fs_tree("viking://user/u", level_limit=1)

    request = mock_transport["request"]
    assert request.method == "GET"
    assert request.url.path == "/api/v1/fs/tree"
    assert request.url.params["uri"] == "viking://user/u"
    assert request.url.params["level_limit"] == "1"
    assert "path" not in request.url.params
    assert "depth" not in request.url.params
    assert result == {"ok": True}


@pytest.mark.asyncio
async def test_fs_tree_default_level_limit_keeps_old_depth_semantics(mock_transport, api):
    mock_transport["handler"] = lambda req: httpx.Response(200, json={})

    await api.fs_tree("viking://user/u")

    assert mock_transport["request"].url.params["level_limit"] == "2"


@pytest.mark.asyncio
async def test_fs_ls_sends_uri_query(mock_transport, api):
    mock_transport["handler"] = lambda req: httpx.Response(200, json={})

    await api.fs_ls("viking://user/u")

    request = mock_transport["request"]
    assert request.method == "GET"
    assert request.url.path == "/api/v1/fs/ls"
    assert request.url.params["uri"] == "viking://user/u"
    assert "path" not in request.url.params


@pytest.mark.asyncio
async def test_fs_stat_sends_uri_query(mock_transport, api):
    mock_transport["handler"] = lambda req: httpx.Response(200, json={})

    await api.fs_stat("viking://user/u")

    request = mock_transport["request"]
    assert request.method == "GET"
    assert request.url.path == "/api/v1/fs/stat"
    assert request.url.params["uri"] == "viking://user/u"
    assert "path" not in request.url.params


@pytest.mark.asyncio
async def test_grep_body_uses_uri_and_pattern(mock_transport, api):
    mock_transport["handler"] = lambda req: httpx.Response(200, json={})

    await api.grep("p", "viking://user/u")

    request = mock_transport["request"]
    assert request.method == "POST"
    assert request.url.path == "/api/v1/search/grep"
    body = json.loads(request.content)
    assert body["uri"] == "viking://user/u"
    assert body["pattern"] == "p"
    assert "path" not in body


@pytest.mark.asyncio
async def test_grep_kwargs_passthrough(mock_transport, api):
    mock_transport["handler"] = lambda req: httpx.Response(200, json={})

    await api.grep("p", "viking://user/u", case_insensitive=True)

    assert json.loads(mock_transport["request"].content)["case_insensitive"] is True


@pytest.mark.asyncio
async def test_find_body_still_uses_query(mock_transport, api):
    mock_transport["handler"] = lambda req: httpx.Response(200, json={})

    await api.find("q")

    request = mock_transport["request"]
    assert request.method == "POST"
    assert request.url.path == "/api/v1/search/find"
    assert json.loads(request.content)["query"] == "q"


@pytest.mark.asyncio
async def test_stream_download_streams_lazily_with_identity_headers(mock_transport, make_stream):
    lazy_stream = make_stream([b"\x89PNG", b"-part1", b"-part2"])
    mock_transport["handler"] = lambda req: httpx.Response(
        200,
        stream=lazy_stream,
        headers={"content-type": "image/png"},
    )

    async with OVClient("user-key", account="acct-a", user="ov-u") as client:
        data_api = OVDataAPI(client)
        async with data_api.stream_download("viking://u/pic.png") as resp:
            assert resp.headers["content-type"] == "image/png"
            assert resp.is_stream_consumed is False
            assert lazy_stream.yielded == 0
            chunks = [chunk async for chunk in resp.aiter_bytes()]

    assert b"".join(chunks) == b"\x89PNG-part1-part2"
    assert lazy_stream.closed is True
    req = mock_transport["request"]
    assert req.method == "GET"
    assert req.url.path == "/api/v1/content/download"
    assert req.url.params["uri"] == "viking://u/pic.png"
    assert req.headers["authorization"] == "Bearer user-key"
    assert req.headers["x-openviking-account"] == "acct-a"
    assert req.headers["x-openviking-user"] == "ov-u"


@pytest.mark.asyncio
async def test_stream_download_propagates_http_error(mock_transport, api):
    mock_transport["handler"] = lambda req: httpx.Response(404, text="missing file")

    with pytest.raises(OpenVikingError) as exc:
        async with api.stream_download("viking://u/missing.bin"):
            pytest.fail("HTTP 404 不应进入下载流消费体")

    assert exc.value.status_code == 404
    assert exc.value.message == "missing file"
    assert exc.value.path == "/api/v1/content/download"
