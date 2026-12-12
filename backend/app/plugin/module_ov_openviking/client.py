"""OpenViking HTTP 客户端基座。

认证约定（来自 v0.4.x / v0.5.4 OpenAPI 与 ov CLI 二进制）：
- 密钥通过 ``Authorization: Bearer <api_key>`` 传递（服务端亦接受 X-API-Key）。
- 数据面可通过 ``X-OpenViking-Account`` / ``X-OpenViking-User`` 断言身份；
  请求按账户自动隔离，非 ROOT 密钥不能跨账户检索。
- ROOT 密钥只能访问 /admin/* 与 /console/*，访问数据面返回 403。
"""

import logging
import time
import weakref
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, Self

import httpx

logger = logging.getLogger("app.openviking")

_ERROR_PREVIEW_LIMIT = 500

# 测试注入缝：None 表示走真实网络；测试通过 set_test_transport 注入 MockTransport。
_test_transport: httpx.AsyncBaseTransport | None = None

# 弱引用跟踪进程内仍存活的 OVClient，供应用停机或测试收尾统一释放连接池，不影响 GC。
_active_clients: weakref.WeakSet["OVClient"] = weakref.WeakSet()


def set_test_transport(transport: httpx.AsyncBaseTransport | None) -> None:
    """注入测试用 httpx transport（如 ``httpx.MockTransport``）。

    Args:
        transport: 替代真实网络层的异步 transport，传 ``None`` 恢复真实网络。
    """
    global _test_transport
    _test_transport = transport


def reset_test_transport() -> None:
    """清除测试注入的 transport，恢复真实网络。"""
    global _test_transport
    _test_transport = None


async def aclose_shared_clients() -> None:
    """关闭当前进程内所有存活 ``OVClient`` 持有的 ``httpx.AsyncClient`` 连接池。"""
    for client in list(_active_clients):
        await client.aclose()


def _get_ov_config() -> tuple[str, str, float]:
    """读取 OpenViking 连接配置，返回 ``(base_url, root_key, timeout)``。

    优先读取 FastapiAdmin 的 ``app.config.setting.settings``，字段与现网 ``.env`` 同名：
    ``OPENVIKING_BASE_URL`` / ``OPENVIKING_ROOT_KEY`` / ``HTTP_TIMEOUT_SECONDS``；在尚未
    合并 FA 骨架的隔离环境中回落读取旧配置 ``app.core.config.get_settings()``。
    """
    try:
        from app.config.setting import settings as fa_settings
    except ImportError:
        from app.core.config import get_settings

        legacy = get_settings()
        return (
            legacy.openviking_base_url,
            legacy.openviking_root_key,
            float(legacy.http_timeout_seconds),
        )
    return (
        fa_settings.OPENVIKING_BASE_URL,
        fa_settings.OPENVIKING_ROOT_KEY,
        float(fa_settings.HTTP_TIMEOUT_SECONDS),
    )


def _unwrap_envelope(payload: Any) -> Any:
    """剥壳 v0.5.4 统一响应包络。

    真机成功响应为 ``{"status": "ok", "result": <内层>, "error": null, ...}``，
    仅当 payload 同时含 ``result`` 与 ``status`` 两键时返回内层 ``result``；
    平铺 dict、list、裸值等其余形态原样返回，避免误伤旧契约的裸 JSON。
    仅判键存在不判 status 值；2xx + status:"error" 的形态未在真机观测到，
    若未来出现需升级为显式检查并抛错。
    """
    if isinstance(payload, dict) and "result" in payload and "status" in payload:
        return payload["result"]
    return payload


def _log_response(method: str, path: str, status_code: int, start: float) -> None:
    """记录上游响应摘要；严禁记录 headers、body、params 与 api_key。"""
    elapsed_ms = (time.monotonic() - start) * 1000
    logger.info(
        "ov_request method=%s path=%s status=%s elapsed_ms=%.1f",
        method,
        path,
        status_code,
        elapsed_ms,
    )


def _log_transport_error(
    method: str, path: str, start: float, exc: httpx.HTTPError
) -> None:
    """记录传输层异常摘要；仅含异常类型名，不含 URL 参数与密钥。"""
    elapsed_ms = (time.monotonic() - start) * 1000
    logger.warning(
        "ov_request method=%s path=%s status=503 elapsed_ms=%.1f error=%s",
        method,
        path,
        elapsed_ms,
        type(exc).__name__,
    )


async def _read_error_preview(
    resp: httpx.Response,
    max_bytes: int = _ERROR_PREVIEW_LIMIT,
) -> str:
    """流式读取非 2xx 响应的前 ``max_bytes`` 字节，避免大错误体整包缓冲。"""
    buf = bytearray()
    async for chunk in resp.aiter_bytes():
        remaining = max_bytes - len(buf)
        if remaining <= 0:
            break
        buf.extend(chunk[:remaining])
        if len(buf) >= max_bytes:
            break
    encoding = resp.encoding or "utf-8"
    try:
        return bytes(buf).decode(encoding, errors="replace")[:max_bytes]
    except LookupError:
        return bytes(buf).decode("utf-8", errors="replace")[:max_bytes]


class OpenVikingError(RuntimeError):
    """OpenViking 上游调用异常，携带状态码、脱敏消息与请求路径。"""

    def __init__(self, status_code: int, message: str, path: str = "") -> None:
        self.status_code = status_code
        self.message = message
        self.path = path
        super().__init__(f"OpenViking {status_code} {path}: {message}")


class OVClient:
    """OpenViking 异步 HTTP 客户端，复用持久化 ``httpx.AsyncClient`` 连接池。"""

    def __init__(
        self,
        api_key: str,
        *,
        account: str | None = None,
        user: str | None = None,
        base_url: str | None = None,
        timeout: float | None = None,
    ) -> None:
        if not base_url or timeout is None:
            default_base_url, _, default_timeout = _get_ov_config()
        else:
            default_base_url, default_timeout = "", 0.0
        self.base_url = (base_url or default_base_url).rstrip("/")
        self.api_key = api_key
        self.account = account
        self.user = user
        self.timeout = default_timeout if timeout is None else timeout
        self._client: httpx.AsyncClient | None = None
        self._client_transport: httpx.AsyncBaseTransport | None = None
        _active_clients.add(self)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    def _headers(self) -> dict[str, str]:
        headers = {"Authorization": f"Bearer {self.api_key}"}
        if self.account:
            headers["X-OpenViking-Account"] = self.account
        if self.user:
            headers["X-OpenViking-User"] = self.user
        return headers

    async def _ensure_client(self) -> httpx.AsyncClient:
        """返回复用的 ``httpx.AsyncClient``；未创建、已关闭或测试 transport 切换时重建。"""
        current_transport = _test_transport
        if (
            self._client is not None
            and not self._client.is_closed
            and self._client_transport is current_transport
        ):
            return self._client

        old_client = self._client
        new_client = httpx.AsyncClient(
            timeout=self.timeout,
            transport=current_transport,
        )
        # 先切换引用再异步关闭旧实例，避免并发协程在 await 期间重复重建。
        self._client = new_client
        self._client_transport = current_transport
        if old_client is not None and not old_client.is_closed:
            await old_client.aclose()
        return new_client

    async def request_raw(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: dict[str, Any] | None = None,
    ) -> httpx.Response:
        """发送请求并返回 ``httpx.Response`` 原始对象（不剥壳、不解析 JSON）。

        连接级异常包装为 ``OpenVikingError(503)``，HTTP >= 400 抛 ``OpenVikingError``
        （消息截断前 500 字符且不含密钥）。
        """
        url = f"{self.base_url}{path}"
        start = time.monotonic()
        client = await self._ensure_client()
        try:
            resp = await client.request(
                method, url, json=json, params=params, headers=self._headers()
            )
        except httpx.HTTPError as exc:
            _log_transport_error(method, path, start, exc)
            raise OpenVikingError(
                503, f"OpenViking 连接失败: {type(exc).__name__}", path
            ) from exc
        _log_response(method, path, resp.status_code, start)
        if resp.status_code >= 400:
            raise OpenVikingError(
                resp.status_code, resp.text[:_ERROR_PREVIEW_LIMIT], path
            )
        return resp

    async def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: dict[str, Any] | None = None,
    ) -> Any:
        """发送请求、校验状态码并剥壳 v0.5.4 统一响应包络；空响应体返回 ``None``。"""
        resp = await self.request_raw(method, path, json=json, params=params)
        if not resp.content:
            return None
        return _unwrap_envelope(resp.json())

    @asynccontextmanager
    async def stream(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: dict[str, Any] | None = None,
    ) -> AsyncIterator[httpx.Response]:
        """真流式透传上下文管理器，不整包缓冲响应体。

        调用方在 ``async with client.stream(...) as resp:`` 内迭代 ``resp.aiter_bytes()``
        读取分块内容；连接异常转 ``OpenVikingError(503)``，HTTP >= 400 仅流式读取前
        500 字节后抛 ``OpenVikingError``。
        """
        url = f"{self.base_url}{path}"
        start = time.monotonic()
        client = await self._ensure_client()
        try:
            async with client.stream(
                method, url, json=json, params=params, headers=self._headers()
            ) as resp:
                _log_response(method, path, resp.status_code, start)
                if resp.status_code >= 400:
                    message = await _read_error_preview(resp)
                    raise OpenVikingError(resp.status_code, message, path)
                yield resp
        except httpx.HTTPError as exc:
            _log_transport_error(method, path, start, exc)
            raise OpenVikingError(
                503, f"OpenViking 连接失败: {type(exc).__name__}", path
            ) from exc

    async def aclose(self) -> None:
        """关闭内部复用的 ``httpx.AsyncClient`` 并释放连接池。"""
        client = self._client
        self._client = None
        self._client_transport = None
        if client is not None and not client.is_closed:
            await client.aclose()


def root_client() -> OVClient:
    """构建使用服务端 root key 的管理面客户端。

    Returns:
        配置了服务端 root key 的 ``OVClient`` 实例。

    Raises:
        OpenVikingError: 未配置 ``OPENVIKING_ROOT_KEY`` 时抛出 500。
    """
    base_url, root_api_key, timeout = _get_ov_config()
    if not root_api_key.strip():
        raise OpenVikingError(500, "未配置 OPENVIKING_ROOT_KEY")
    return OVClient(root_api_key, base_url=base_url, timeout=timeout)


def tenant_admin_client(
    account: str, admin_key: str, *, user: str | None = None
) -> OVClient:
    """构建使用某账户密钥与身份断言头的数据面客户端。

    Args:
        account: OpenViking 账户标识，对应 ``X-OpenViking-Account``。
        admin_key: 账户管理员或用户 API Key。
        user: 可选用户标识，对应 ``X-OpenViking-User``。

    Returns:
        携带账户/用户身份断言头的 ``OVClient`` 实例。
    """
    return OVClient(admin_key, account=account, user=user)
