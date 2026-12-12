"""OVClient 契约、连接池复用、真流式、日志脱敏与配置解耦回归测试。

自包含约束：异步用例一律显式标注 ``@pytest.mark.asyncio``（不依赖 ``asyncio_mode``）；
共享夹具（配置钉死、transport 注入、连接池回收）见同目录 ``conftest.py``。
"""

import asyncio
import logging
import sys
import types

import httpx
import pytest

import app.plugin.module_ov_openviking as ov_pkg
from app.plugin.module_ov_openviking import (
    OBSERVER_COMPONENTS,
    OpenVikingError,
    OVAdminAPI,
    OVClient,
    OVSystemAPI,
    aclose_shared_clients,
    reset_test_transport,
    root_client,
    set_test_transport,
    tenant_admin_client,
)
from app.plugin.module_ov_openviking import client as ov_client

# ---------- 现网契约保留回归 ----------


@pytest.mark.asyncio
async def test_request_uses_mock_transport_and_logs_without_secret(mock_transport, caplog):
    mock_transport["handler"] = lambda req: httpx.Response(200, json={"ok": True})
    caplog.set_level(logging.INFO, logger="app.openviking")

    async with OVClient("secret-key-value") as client:
        result = await client.request("GET", "/api/v1/debug/health")

    assert result == {"ok": True}
    assert "ov_request" in caplog.text
    assert "/api/v1/debug/health" in caplog.text and "200" in caplog.text
    assert "secret-key-value" not in caplog.text
    assert "Authorization" not in caplog.text


@pytest.mark.asyncio
async def test_error_response_raises_with_message_field(mock_transport):
    mock_transport["handler"] = lambda req: httpx.Response(500, text="boom")
    async with OVClient("k") as client:
        with pytest.raises(OpenVikingError) as exc:
            await client.request("GET", "/x")
    assert exc.value.status_code == 500
    assert exc.value.message == "boom"
    assert exc.value.path == "/x"


@pytest.mark.asyncio
async def test_empty_body_returns_none(mock_transport):
    mock_transport["handler"] = lambda req: httpx.Response(204)
    async with OVClient("k") as client:
        assert await client.request("DELETE", "/x") is None


@pytest.mark.asyncio
async def test_connect_error_wrapped_as_503(mock_transport):
    """httpx 连接级异常（HTTPError 子类）统一包装为 OpenVikingError(503)。"""

    def _boom(_req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom")

    mock_transport["handler"] = _boom
    async with OVClient("secret-key-value") as client:
        with pytest.raises(OpenVikingError) as exc:
            await client.request("GET", "/x")
    assert exc.value.status_code == 503
    assert exc.value.message == "OpenViking 连接失败: ConnectError"
    assert exc.value.path == "/x"
    # 消息不含 URL 参数与密钥
    assert "secret-key-value" not in exc.value.message
    assert "http" not in exc.value.message


@pytest.mark.asyncio
async def test_envelope_success_returns_inner_result(mock_transport):
    mock_transport["handler"] = lambda req: httpx.Response(
        200,
        json={"status": "ok", "result": {"user_id": "u1"}, "error": None},
    )

    async with OVClient("k") as client:
        result = await client.request("GET", "/api/v1/users/me")

    assert result == {"user_id": "u1"}


@pytest.mark.asyncio
async def test_flat_payload_without_result_passes_through(mock_transport):
    async with OVClient("k") as client:
        for payload in ({"status": "ok"}, {"ok": True}):
            mock_transport["handler"] = lambda req, payload=payload: httpx.Response(
                200, json=payload
            )
            result = await client.request("GET", "/api/v1/debug/health")
            assert result == payload


@pytest.mark.asyncio
async def test_result_without_status_passes_through(mock_transport):
    # AND 判定第三腿：有 result 无 status 的形态不剥壳，原样返回
    mock_transport["handler"] = lambda req: httpx.Response(200, json={"result": {"a": 1}})

    async with OVClient("k") as client:
        result = await client.request("GET", "/x")

    assert result == {"result": {"a": 1}}


@pytest.mark.asyncio
async def test_error_envelope_still_raises(mock_transport):
    mock_transport["handler"] = lambda req: httpx.Response(
        400, json={"status": "error", "error": {"code": "INVALID_ARGUMENT"}}
    )

    async with OVClient("k") as client:
        with pytest.raises(OpenVikingError) as exc:
            await client.request("POST", "/api/v1/data/query")

    assert exc.value.status_code == 400


# ---------- 连接池复用与生命周期 ----------


@pytest.mark.asyncio
async def test_client_reuses_single_async_client_across_requests(mock_transport):
    mock_transport["handler"] = lambda req: httpx.Response(200, json={"ok": True})

    async with OVClient("k") as client:
        assert client._client is None

        await client.request("GET", "/api/v1/one")
        first_internal = client._client
        assert isinstance(first_internal, httpx.AsyncClient)
        assert not first_internal.is_closed

        await client.request("GET", "/api/v1/two")
        assert client._client is first_internal

        await client.request_raw("GET", "/api/v1/three")
        assert client._client is first_internal

        async with client.stream("GET", "/api/v1/four") as resp:
            _ = [chunk async for chunk in resp.aiter_bytes()]
        assert client._client is first_internal

        # 并发 gather 亦共享同一底层 AsyncClient
        results = await asyncio.gather(
            client.request("GET", "/api/v1/c1"),
            client.request("GET", "/api/v1/c2"),
            client.request("GET", "/api/v1/c3"),
        )
        assert results == [{"ok": True}] * 3
        assert client._client is first_internal


@pytest.mark.asyncio
async def test_client_aclose_and_async_with_close_internal_client(mock_transport):
    mock_transport["handler"] = lambda req: httpx.Response(200, json={"ok": True})

    # 显式 aclose()
    client = OVClient("k")
    await client.request("GET", "/api/v1/ping")
    internal = client._client
    assert internal is not None
    assert not internal.is_closed

    await client.aclose()
    assert internal.is_closed is True
    assert client._client is None
    # 幂等再次调用不报错
    await client.aclose()

    # async with 自动关闭
    async with OVClient("k") as ctx_client:
        await ctx_client.request("GET", "/api/v1/ping")
        ctx_internal = ctx_client._client
        assert ctx_internal is not None
        assert not ctx_internal.is_closed
    assert ctx_internal.is_closed is True
    assert ctx_client._client is None


@pytest.mark.asyncio
async def test_client_rebuilds_when_test_transport_changes():
    t1 = httpx.MockTransport(lambda req: httpx.Response(200, json={"from": "t1"}))
    t2 = httpx.MockTransport(lambda req: httpx.Response(200, json={"from": "t2"}))

    client = OVClient("k")
    try:
        set_test_transport(t1)
        assert await client.request("GET", "/x") == {"from": "t1"}
        internal_1 = client._client
        assert internal_1 is not None

        # 切换 transport：旧 AsyncClient 自动关闭，重建新实例且不串扰
        set_test_transport(t2)
        assert await client.request("GET", "/x") == {"from": "t2"}
        internal_2 = client._client
        assert internal_2 is not None
        assert internal_2 is not internal_1
        assert internal_1.is_closed is True
        assert not internal_2.is_closed

        # aclose_shared_clients 统一回收存活客户端
        await aclose_shared_clients()
        assert internal_2.is_closed is True
        assert client._client is None
    finally:
        await client.aclose()
        reset_test_transport()


@pytest.mark.asyncio
async def test_client_rebuilds_when_internal_client_is_closed(mock_transport):
    mock_transport["handler"] = lambda req: httpx.Response(200, json={"ok": True})

    async with OVClient("k") as client:
        await client.request("GET", "/first")
        first = client._client
        assert first is not None
        await first.aclose()
        assert first.is_closed is True

        assert await client.request("GET", "/second") == {"ok": True}
        assert client._client is not None
        assert client._client is not first
        assert not client._client.is_closed


# ---------- 真流式 stream() ----------


@pytest.mark.asyncio
async def test_stream_yields_chunks_lazily_without_prebuffering(mock_transport, make_stream):
    stream_body = make_stream([b"chunk-1-", b"chunk-2-", b"chunk-3"])
    mock_transport["handler"] = lambda req: httpx.Response(
        200,
        stream=stream_body,
        headers={"content-type": "application/octet-stream"},
    )

    async with (
        OVClient("k") as client,
        client.stream(
            "GET", "/api/v1/content/download", params={"uri": "viking://u/big.bin"}
        ) as resp,
    ):
        # 刚进入上下文时严禁预读全量响应体
        assert resp.status_code == 200
        assert resp.is_stream_consumed is False
        assert stream_body.yielded == 0

        received: list[bytes] = []
        async for chunk in resp.aiter_bytes():
            received.append(chunk)
            assert stream_body.yielded == len(received)

        assert received == [b"chunk-1-", b"chunk-2-", b"chunk-3"]

    assert stream_body.closed is True


@pytest.mark.asyncio
async def test_stream_http_404_raises_and_closes_stream(mock_transport, make_stream):
    err_stream = make_stream([b"file not found"])
    mock_transport["handler"] = lambda req: httpx.Response(404, stream=err_stream)

    async with OVClient("k") as client:
        with pytest.raises(OpenVikingError) as exc:
            async with client.stream("GET", "/api/v1/content/download"):
                pytest.fail("HTTP 404 不应进入流式消费体")

    assert exc.value.status_code == 404
    assert exc.value.message == "file not found"
    assert exc.value.path == "/api/v1/content/download"
    assert err_stream.closed is True


@pytest.mark.asyncio
async def test_stream_http_500_truncates_preview_without_draining_entire_stream(
    mock_transport, make_stream
):
    # 20 个 100B 分片共 2000B，错误摘要应只流式读到 500B 即停止
    err_stream = make_stream([b"E" * 100 for _ in range(20)])
    mock_transport["handler"] = lambda req: httpx.Response(500, stream=err_stream)

    async with OVClient("k") as client:
        with pytest.raises(OpenVikingError) as exc:
            async with client.stream("GET", "/api/v1/content/download"):
                pytest.fail("HTTP 500 不应进入流式消费体")

    assert exc.value.status_code == 500
    assert len(exc.value.message) == 500
    assert exc.value.message == "E" * 500
    assert err_stream.yielded == 5
    assert err_stream.closed is True


@pytest.mark.asyncio
async def test_stream_connect_error_wrapped_as_503(mock_transport):
    def _boom(_req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    mock_transport["handler"] = _boom

    async with OVClient("top-secret-key") as client:
        with pytest.raises(OpenVikingError) as exc:
            async with client.stream("GET", "/api/v1/content/download"):
                pytest.fail("连接异常不应进入上下文")

    assert exc.value.status_code == 503
    assert exc.value.message == "OpenViking 连接失败: ConnectError"
    assert exc.value.path == "/api/v1/content/download"
    assert "top-secret-key" not in exc.value.message


@pytest.mark.asyncio
async def test_stream_midstream_transport_error_wrapped_as_503(mock_transport, make_stream):
    flaky_stream = make_stream(
        [b"ok-", b"boom"],
        fail_after=1,
        error=httpx.ReadTimeout("timed out mid-stream"),
    )
    mock_transport["handler"] = lambda req: httpx.Response(200, stream=flaky_stream)

    received: list[bytes] = []
    async with OVClient("k") as client:
        with pytest.raises(OpenVikingError) as exc:
            async with client.stream("GET", "/api/v1/content/download") as resp:
                async for chunk in resp.aiter_bytes():
                    received.append(chunk)

    assert received == [b"ok-"]
    assert exc.value.status_code == 503
    assert exc.value.message == "OpenViking 连接失败: ReadTimeout"
    assert flaky_stream.closed is True


# ---------- 日志脱敏红线 ----------


@pytest.mark.asyncio
async def test_logs_never_leak_secrets_headers_body_or_query_params(
    mock_transport, make_stream, caplog
):
    caplog.set_level(logging.INFO, logger="app.openviking")
    client = OVClient(
        "super-secret-api-key-999",
        account="secret-account-id",
        user="secret-user-id",
    )

    try:
        mock_transport["handler"] = lambda req: httpx.Response(200, json={"ok": True})
        await client.request(
            "POST",
            "/api/v1/search/grep",
            json={"pattern": "body-secret-token", "uri": "viking://private/doc"},
            params={"query_token": "param-secret-xyz"},
        )

        mock_transport["handler"] = lambda req: httpx.Response(
            200, stream=make_stream([b"stream-body-secret"])
        )
        async with client.stream(
            "GET",
            "/api/v1/content/download",
            params={"uri": "viking://private/file.bin", "sig": "sig-secret-123"},
        ) as resp:
            _ = [chunk async for chunk in resp.aiter_bytes()]

        def _err(_req: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timeout with secret-leak-check")

        mock_transport["handler"] = _err
        with pytest.raises(OpenVikingError):
            await client.request(
                "GET",
                "/api/v1/debug/health",
                params={"token": "err-param-secret"},
            )
    finally:
        await client.aclose()

    text = caplog.text
    assert "/api/v1/search/grep" in text
    assert "/api/v1/content/download" in text
    assert "/api/v1/debug/health" in text
    assert "status=200" in text
    assert "status=503" in text
    assert "error=ReadTimeout" in text

    forbidden = (
        "super-secret-api-key-999",
        "secret-account-id",
        "secret-user-id",
        "body-secret-token",
        "param-secret-xyz",
        "sig-secret-123",
        "err-param-secret",
        "viking://private/doc",
        "viking://private/file.bin",
        "stream-body-secret",
        "Authorization",
        "X-OpenViking-Account",
        "X-OpenViking-User",
    )
    for secret in forbidden:
        assert secret not in text, f"日志泄露敏感片段: {secret}"


# ---------- 配置解耦（仅经 _get_ov_config 缝）与工厂/API 冒烟 ----------


def test_client_defaults_come_from_config_seam():
    client = OVClient("k")

    assert client.base_url == "http://ov-unit.test:1933"
    assert client.timeout == 12.5


def test_client_explicit_base_url_and_timeout_skip_config_seam(monkeypatch):
    def _unexpected() -> tuple[str, str, float]:
        raise AssertionError("显式传入 base_url 与 timeout 时不应读取配置")

    monkeypatch.setattr(ov_client, "_get_ov_config", _unexpected)

    client = OVClient("k", base_url="http://explicit.test:1933/", timeout=3.0)

    assert client.base_url == "http://explicit.test:1933"
    assert client.timeout == 3.0


def test_root_client_uses_config_seam():
    client = root_client()

    assert client.api_key == "unit-test-root-key"
    assert client.base_url == "http://ov-unit.test:1933"
    assert client.timeout == 12.5


def test_root_client_raises_500_when_root_api_key_missing(monkeypatch):
    monkeypatch.setattr(
        ov_client, "_get_ov_config", lambda: ("http://ov-unit.test:1933", "   ", 12.5)
    )

    with pytest.raises(OpenVikingError) as exc:
        root_client()

    assert exc.value.status_code == 500
    assert exc.value.message == "未配置 OPENVIKING_ROOT_KEY"


def test_get_ov_config_prefers_fa_settings(real_ov_config, monkeypatch):
    """以 stub 模块替换 ``app.config.setting``（不触碰真实 settings 属性、不依赖 legacy 配置）。

    stub 只提供与现网 ``.env`` 同名的三个字段；超时取 33.0 这一非默认值，证明取自
    settings 而非硬编码回落。
    """
    stub = types.ModuleType("app.config.setting")
    stub.settings = types.SimpleNamespace(
        OPENVIKING_BASE_URL="http://ov-fa.test:1933",
        OPENVIKING_ROOT_KEY="fa-root-key-001",
        HTTP_TIMEOUT_SECONDS=33.0,
    )
    monkeypatch.setitem(sys.modules, "app.config.setting", stub)

    assert real_ov_config() == ("http://ov-fa.test:1933", "fa-root-key-001", 33.0)

    monkeypatch.setattr(ov_client, "_get_ov_config", real_ov_config)
    client = root_client()

    assert client.api_key == "fa-root-key-001"
    assert client.base_url == "http://ov-fa.test:1933"
    assert client.timeout == 33.0


@pytest.mark.asyncio
async def test_tenant_admin_client_sets_identity_headers(mock_transport):
    mock_transport["handler"] = lambda req: httpx.Response(200, json={"ok": True})

    async with tenant_admin_client("acct-1", "key-1", user="u-1") as client:
        await client.request("GET", "/api/v1/skills")

    req = mock_transport["request"]
    assert req.headers["authorization"] == "Bearer key-1"
    assert req.headers["x-openviking-account"] == "acct-1"
    assert req.headers["x-openviking-user"] == "u-1"


@pytest.mark.asyncio
async def test_admin_system_apis_and_package_exports(mock_transport):
    mock_transport["handler"] = lambda req: httpx.Response(200, json={"ok": True})

    # 顶层导出完整性检查
    for symbol in (
        "OVClient",
        "OpenVikingError",
        "root_client",
        "tenant_admin_client",
        "set_test_transport",
        "reset_test_transport",
        "aclose_shared_clients",
        "OVAdminAPI",
        "OVDataAPI",
        "OVSystemAPI",
        "OBSERVER_COMPONENTS",
    ):
        assert hasattr(ov_pkg, symbol)

    async with OVClient("root-k") as client:
        admin = OVAdminAPI(client)
        await admin.create_account("team-a", "admin-a")
        assert mock_transport["request"].method == "POST"
        assert mock_transport["request"].url.path == "/api/v1/admin/accounts"

        await admin.set_role("team-a", "u1", "admin")
        assert mock_transport["request"].method == "PUT"
        assert mock_transport["request"].url.path == "/api/v1/admin/accounts/team-a/users/u1/role"

        system = OVSystemAPI(client)
        for comp in OBSERVER_COMPONENTS:
            await system.observer(comp)
            assert mock_transport["request"].url.path == f"/api/v1/observer/{comp}"

        with pytest.raises(ValueError, match="未知 observer 组件"):
            await system.observer("invalid-component")
