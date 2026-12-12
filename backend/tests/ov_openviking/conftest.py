"""module_ov_openviking 测试包共享夹具。

自包含约束（M4 集成要求）：本目录用例不得依赖根 ``backend/tests/conftest.py``、
legacy ``app.core.config`` 或 FA ``app.config.setting.settings`` 的真实状态——
配置一律经本包唯一的缝 ``client._get_ov_config`` 钉死；测试 transport 与
``OVClient`` 连接池在每个用例结束后统一复位，杜绝跨例串扰。
"""

import importlib
import sys
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio

# 根 conftest 负责把 backend/ 注入 sys.path；以 --confcutdir=tests/ov_openviking 运行时它
# 不会被加载，故本包须先引导 sys.path 再导入 app。用 importlib 而非 import 语句，
# 以免「导入位于语句之后」触发 E402。
_BACKEND_ROOT = str(Path(__file__).resolve().parents[2])
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

ov_client = importlib.import_module("app.plugin.module_ov_openviking.client")
OVDataAPI = importlib.import_module("app.plugin.module_ov_openviking.data").OVDataAPI

# 钉死配置三元组：(base_url, root_api_key, timeout)
PINNED_OV_CONFIG: tuple[str, str, float] = (
    "http://ov-unit.test:1933",
    "unit-test-root-key",
    12.5,
)
_REAL_GET_OV_CONFIG = ov_client._get_ov_config


class TrackingAsyncStream(httpx.AsyncByteStream):
    """记录分块拉取次数与关闭状态的测试字节流，用于断言零整包预缓冲。"""

    def __init__(
        self,
        chunks: list[bytes],
        *,
        fail_after: int | None = None,
        error: Exception | None = None,
    ) -> None:
        self._chunks = chunks
        self._fail_after = fail_after
        self._error = error
        self.yielded = 0
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for idx, chunk in enumerate(self._chunks):
            if self._fail_after is not None and idx >= self._fail_after:
                assert self._error is not None
                raise self._error
            self.yielded += 1
            yield chunk

    async def aclose(self) -> None:
        self.closed = True


@pytest.fixture(autouse=True)
def pinned_ov_config(monkeypatch) -> Iterator[tuple[str, str, float]]:
    """把配置读取缝钉死为固定三元组，隔离 legacy / FA 配置的真实状态。"""
    monkeypatch.setattr(ov_client, "_get_ov_config", lambda: PINNED_OV_CONFIG)
    yield PINNED_OV_CONFIG


@pytest.fixture
def real_ov_config() -> Callable[[], tuple[str, str, float]]:
    """返回未经钉死的真实配置读取函数，仅供专测配置解析的用例调用。"""
    return _REAL_GET_OV_CONFIG


@pytest_asyncio.fixture(autouse=True)
async def ov_sandbox() -> AsyncIterator[None]:
    """每例结束后关闭全部 OVClient 连接池并复位测试 transport。"""
    yield
    await ov_client.aclose_shared_clients()
    ov_client.reset_test_transport()


@pytest.fixture
def mock_transport() -> Iterator[dict[str, Any]]:
    """注入 MockTransport；测试向 holder 写入 ``handler``，并从 ``request`` 读取最近请求。"""
    holder: dict[str, Any] = {}

    def _handler(request: httpx.Request) -> httpx.Response:
        holder["request"] = request
        return holder["handler"](request)

    ov_client.set_test_transport(httpx.MockTransport(_handler))
    yield holder


@pytest.fixture
def api() -> OVDataAPI:
    """数据面封装实例；其底层 OVClient 连接池由 ``ov_sandbox`` 统一回收。"""
    return OVDataAPI(ov_client.OVClient("k"))


@pytest.fixture
def make_stream() -> type[TrackingAsyncStream]:
    """返回记录分块拉取与关闭状态的测试字节流类。"""
    return TrackingAsyncStream
