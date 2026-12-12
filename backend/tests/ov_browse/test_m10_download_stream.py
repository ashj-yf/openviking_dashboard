"""M10.6 content/download 真流式：生命周期、完整性、错误形态与连接纪律。

- 惰性：响应开始前后、客户端消费之前，上游拉取块数为 0；消费一块上游至多被拉取一块；
- 完整性：分块响应逐字节等于上游内容；Content-Type / Content-Disposition（中文与非
  ASCII 文件名）/ Content-Length（转发上游、缺失时不伪造）；
- OV 404 / 403：错误信封 + 对应状态码，无文件字节；连接失败 503 信封；
- 流中途出错：异常冒泡（连接被中止），上游流与客户端已关闭，日志只记方法/路径/异常类型名；
- 客户端提前断开：aclose 生成器即关闭上游流与客户端；
- 全程不落盘：``OVDataAPI.content_download`` 换成一调用即失败的桩，端点仍工作。

生命周期用例在单个事件循环内完成「打开 → 消费 → 收尾」，避免跨 loop 复用连接。
"""

import asyncio
from urllib.parse import quote, unquote

import httpx
import pytest

from app.plugin.module_ov_browse import service
from app.plugin.module_ov_openviking import client as ov_client
from app.plugin.module_ov_openviking.client import OpenVikingError
from app.plugin.module_ov_openviking.data import OVDataAPI
from tests.ov_browse.conftest import auth_of, make_request

URI = "viking://user/x/report.pdf"
URI_CN = "viking://user/x/我的 报告 名称.bin"


def stream_response(ov_calls, make_stream, *, chunks, headers=None, **stream_kwargs):
    """注入一个带计数假流的响应（200 或指定的其他状态码）。"""
    fake = make_stream(chunks, **stream_kwargs)
    ov_calls["responses"].append(
        httpx.Response(200, headers=headers or {"content-type": "application/x-custom"}, stream=fake)
    )
    return fake


def _assert_all_ov_clients_closed() -> None:
    leaked = [
        c for c in list(ov_client._active_clients)  # noqa: SLF001
        if c._client is not None and not c._client.is_closed  # noqa: SLF001
    ]
    assert not leaked, "下载结束后仍有未关闭的 OVClient 连接池"


# ---------------------------------------------------------------------------
# HTTP 层：信封豁免、头与完整性
# ---------------------------------------------------------------------------


def test_download_streams_full_content(synced_client, accounts, ov_calls, make_stream):
    stream_response(ov_calls, make_stream, chunks=[b"hello-", b"world-", b"!"])
    resp = synced_client.get(f"/ov_browse/content/download?uri={URI}", headers=accounts["member_a"].headers)
    assert resp.status_code == 200
    assert resp.content == b"hello-world-!"
    assert resp.headers["content-type"] == "application/x-custom"
    assert resp.headers["content-disposition"].startswith("attachment; filename*=UTF-8''")


def test_download_content_disposition_rfc5987(synced_client, accounts, ov_calls, make_stream):
    """文件名取 uri 尾段并 RFC 5987 编码；中文与空格均可还原。"""
    stream_response(ov_calls, make_stream, chunks=[b"1"])
    resp = synced_client.get(f"/ov_browse/content/download?uri={URI_CN}", headers=accounts["member_a"].headers)
    assert resp.status_code == 200
    header = resp.headers["content-disposition"]
    assert header.startswith("attachment; filename*=UTF-8''")
    encoded = header.split("''", 1)[1]
    assert encoded == quote("我的 报告 名称.bin")
    assert unquote(encoded) == "我的 报告 名称.bin"


def test_download_filename_uses_last_segment(synced_client, accounts, ov_calls, make_stream):
    """文件名取 uri 尾段（rstrip 后按最后一个 / 切分，现网口径；空尾段防御回退 "download"）。"""
    stream_response(ov_calls, make_stream, chunks=[b"1"])
    resp = synced_client.get(
        "/ov_browse/content/download?uri=viking://user/x/folder/", headers=accounts["member_a"].headers
    )
    assert resp.status_code == 200
    assert resp.headers["content-disposition"] == "attachment; filename*=UTF-8''folder"


def test_download_forwards_content_length(synced_client, accounts, ov_calls):
    """上游带 Content-Length 时原样转发，客户端才能发现截断。"""
    body = b"exactly-16-bytes"
    ov_calls["responses"].append(
        httpx.Response(
            200,
            content=body,
            headers={"content-type": "application/octet-stream", "content-length": str(len(body))},
        )
    )
    resp = synced_client.get(
        f"/ov_browse/content/download?uri={URI}",
        headers={**accounts["member_a"].headers, "Accept-Encoding": "identity"},
    )
    # identity：绕开 GZip 中间件（其对压缩响应会重算/剥离 Content-Length，属于基座行为）
    assert resp.status_code == 200
    assert resp.headers["content-length"] == str(len(body))
    assert resp.content == body


def test_download_ov_404_error_envelope_no_file_bytes(synced_client, accounts, ov_calls, make_stream):
    """OV 404：错误信封（消息为上游错误预览），而非 200 + 半截文件。"""
    err_stream = make_stream([b'{"error": "missing uri"}'])
    ov_calls["responses"].append(httpx.Response(404, stream=err_stream))
    resp = synced_client.get(f"/ov_browse/content/download?uri={URI}", headers=accounts["member_a"].headers)
    assert resp.status_code == 404
    body = resp.json()
    assert body["success"] is False
    assert body["data"]["ov_status"] == 404
    assert body["msg"] == '{"error": "missing uri"}'
    assert err_stream.closed is True


def test_download_ov_403_error_envelope(synced_client, accounts, ov_calls):
    ov_calls["responses"].append(httpx.Response(403, json={"error": "denied"}))
    resp = synced_client.get(f"/ov_browse/content/download?uri={URI}", headers=accounts["member_a"].headers)
    assert resp.status_code == 403
    assert resp.json()["data"]["ov_status"] == 403


def test_download_connect_failure_503(synced_client, accounts, ov_mock):
    def _boom(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom")

    ov_mock["handler"] = _boom
    resp = synced_client.get(f"/ov_browse/content/download?uri={URI}", headers=accounts["member_a"].headers)
    assert resp.status_code == 503
    assert resp.json()["data"]["ov_status"] == 503


def test_download_never_calls_legacy_content_download(synced_client, accounts, ov_calls, monkeypatch):
    """旧 ``content_download`` 不得再调用：替换成一调用就失败的桩，端点仍工作。"""

    async def _forbidden(self, uri):  # noqa: ANN001
        raise AssertionError("旧 content_download 整包读取不得再被调用")

    monkeypatch.setattr(OVDataAPI, "content_download", _forbidden)
    ov_calls["responses"].append(httpx.Response(200, content=b"streamed-not-buffered"))
    resp = synced_client.get(f"/ov_browse/content/download?uri={URI}", headers=accounts["member_a"].headers)
    assert resp.status_code == 200
    assert resp.content == b"streamed-not-buffered"


# ---------------------------------------------------------------------------
# 生命周期（服务层直测：惰性、关闭、中途错误、客户端断开；全程单事件循环内完成——
# asyncio.run 收尾会 shutdown_asyncgens 关掉未完成的上游流生成器，跨 loop 复用会 StreamClosed）
# ---------------------------------------------------------------------------


def _scenario(ov_calls, make_stream, synced_env, account, *, chunks, headers=None, **stream_kwargs):
    """注入计数假流并返回「单循环执行器」：executor(async_fn) 在一个事件循环内跑完整个场景。"""
    fake = make_stream(chunks, **stream_kwargs)
    ov_calls["responses"].append(
        httpx.Response(200, headers=headers or {"content-type": "application/x-custom"}, stream=fake)
    )

    def executor(async_fn):  # noqa: ANN202
        async def _run():
            async with synced_env.session_factory() as db:
                response = await service.download_stream(db, auth_of(account), make_request(), URI)
                return await async_fn(response, fake)

        return asyncio.run(_run())

    return fake, executor


def test_laziness_no_pull_before_client_consumes(synced_env, accounts, ov_calls, make_stream):
    """流打开后、客户端消费前：上游被拉取块数为 0；消费一块上游至多被拉取一块。"""
    fake, executor = _scenario(
        ov_calls, make_stream, synced_env, accounts["member_a"], chunks=[b"a", b"b", b"c"]
    )

    async def _scene(response, stream):
        assert stream.yielded == 0, "响应对象已就绪但上游还不应被拉动"
        gen = response.body_iterator
        chunk = await gen.__anext__()
        pulled = stream.yielded
        assert chunk == b"a"
        assert pulled == 1, "客户端消费一块，上游至多被拉取一块（不预读整包）"
        await gen.aclose()

    executor(_scene)
    assert fake.closed is True
    _assert_all_ov_clients_closed()


def test_full_consumption_closes_stream_and_client(synced_env, accounts, ov_calls, make_stream):
    _, executor = _scenario(ov_calls, make_stream, synced_env, accounts["member_a"], chunks=[b"a", b"b"])

    async def _scene(response, stream):
        received = []
        async for chunk in response.body_iterator:
            received.append(chunk)
        assert received == [b"a", b"b"], "分块响应逐字节等于上游内容"
        assert stream.closed is True, "正常耗尽后 finally 已关闭上游流"

    executor(_scene)
    _assert_all_ov_clients_closed()


def test_midstream_error_aborts_and_closes(synced_env, accounts, ov_calls, make_stream):
    """流中途出错：异常冒泡（连接被中止而非正常收尾），上游流与客户端已关闭。"""
    from loguru import logger as loguru_logger

    lines: list[str] = []
    sink_id = loguru_logger.add(lambda message: lines.append(str(message)), level="DEBUG", format="{message}")
    fake, executor = _scenario(
        ov_calls,
        make_stream,
        synced_env,
        accounts["member_a"],
        chunks=[b"CHUNK-A", b"CHUNK-B", b"CHUNK-C"],
        fail_after=2,
        error=httpx.ReadTimeout("timed out"),
    )

    async def _scene(response, stream):
        gen = response.body_iterator
        await gen.__anext__()
        await gen.__anext__()
        with pytest.raises(httpx.ReadTimeout):
            await gen.__anext__()
        assert stream.closed is True, "异常收尾后 finally 已关闭上游流"

    executor(_scene)
    loguru_logger.remove(sink_id)
    _assert_all_ov_clients_closed()
    # 日志只记方法、路径与异常类型名，不落块内容
    log_text = "\n".join(lines)
    assert "[OV下载中断]" in log_text
    assert "GET" in log_text and "/ov_browse/content/download" in log_text
    assert "ReadTimeout" in log_text
    assert "CHUNK-A" not in log_text and "CHUNK-B" not in log_text


def test_client_disconnect_closes_stream_and_client(synced_env, accounts, ov_calls, make_stream):
    """客户端读了一块就断开：aclose 生成器 → 上游流与客户端关闭，不泄漏连接池。"""
    fake, executor = _scenario(ov_calls, make_stream, synced_env, accounts["member_a"], chunks=[b"a", b"b", b"c"])

    async def _scene(response, stream):
        gen = response.body_iterator
        await gen.__anext__()
        await gen.aclose()
        assert stream.closed is True
        assert stream.yielded == 1

    executor(_scene)
    assert fake.closed is True
    _assert_all_ov_clients_closed()


def test_enter_failure_closes_client(synced_env, accounts, ov_calls):
    """进入流上下文失败（OV 404）：客户端连接池就地关闭，异常冒泡。"""

    async def _run():
        ov_calls["responses"].append(httpx.Response(404, json={"error": "missing"}))
        async with synced_env.session_factory() as db:
            with pytest.raises(OpenVikingError):
                await service.download_stream(db, auth_of(accounts["member_a"]), make_request(), URI)

    asyncio.run(_run())
    _assert_all_ov_clients_closed()


async def _drain(response) -> None:
    async for _chunk in response.body_iterator:
        pass
    await response.body_iterator.aclose()


def test_download_without_upstream_length_does_not_fake_one(synced_env, accounts, ov_calls):
    """上游未带 Content-Length 时不伪造（构造出的 StreamResponse 原始头里没有该字段）。"""
    async def _run():
        ov_calls["responses"].append(httpx.Response(200, headers={"content-type": "application/octet-stream"}))
        async with synced_env.session_factory() as db:
            return await service.download_stream(db, auth_of(accounts["member_a"]), make_request(), URI)

    stream = asyncio.run(_run())
    header_names = {name.decode("latin-1") for name, _value in stream.raw_headers}
    assert "content-length" not in header_names
    assert "content-disposition" in header_names
    # 消费耗尽（空体）触发生成器 finally，客户端随之关闭
    asyncio.run(_drain(stream))
