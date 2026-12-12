"""OV 测试共享件——六包共用原语（M16 共享测试基建）。

收拢来源（对账基准见 BLUEPRINT.md §2.1）：

- ``_pin_ov_root_key``：六包逐字一致，仅 root key 常量值不同 → :func:`make_pin_ov_root_key` 工厂；
- ``_ov_transport_sandbox``：六包逐字一致；
- mock Redis ``scan_iter``/``mget`` 补齐：五种实现（B 形三包直取 ``Redis.from_url`` patch、
  A 形两包经 ``test_client.app.state.redis``）收拢为一个核心 + 两个 autouse 夹具变体；
- ``TrackingAsyncStream``：ov_browse 的假流（ov_openviking 的拷贝按 C 类零改动保留）。
"""

from collections.abc import AsyncGenerator, AsyncIterator
from unittest.mock import AsyncMock

import httpx
import pytest

from app.config.setting import settings
from app.plugin.module_ov_openviking.client import reset_test_transport, set_test_transport


def make_pin_ov_root_key(root_key: str):
    """生成把 ``settings.OPENVIKING_ROOT_KEY`` 钉死为给定值的 autouse 夹具。

    每个包用自己的 ``TEST_ROOT_KEY`` 常量调用本工厂，包 conftest 绑定 ``_pin_ov_root_key``。
    """

    @pytest.fixture(autouse=True)
    def _pin_ov_root_key(monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(settings, "OPENVIKING_ROOT_KEY", root_key)

    return _pin_ov_root_key


@pytest.fixture(autouse=True)
def _ov_transport_sandbox() -> AsyncGenerator[None, None]:
    """包内所有测试默认注入 MockTransport（200 空对象），杜绝真实网络。"""
    set_test_transport(httpx.MockTransport(lambda req: httpx.Response(200, json={})))
    yield
    reset_test_transport()


def install_redis_scan_support(redis_mock) -> None:  # noqa: ANN001 - mock 实例由调用方取得
    """给 mock Redis 补 ``scan_iter`` 与 ``mget``（AsyncMock 未配置这两个命令）。

    改密 / 停用 / 登出会吊销在线会话（``OnlineService`` 按 SCAN ``access_token:*`` +
    ``mget`` 枚举）；mock 缺这两个命令时每处吊销留下一条 unawaited coroutine 的
    RuntimeWarning（``-W error`` 门禁会放大成失败），扫描也静默空转、吊销成为空操作。
    补齐后按真实语义工作；其余命令不受影响（该 mock 的 ``keys`` 仅对 ``b"*"`` 精确模式
    可用，这里在生成器里按前缀过滤）。
    """

    async def _scan_iter(match: str = "*", count: int = 100):  # noqa: ARG001 - 与 redis-py 签名一致
        prefix = str(match).replace("*", "")
        for key in await redis_mock.keys(b"*"):
            key_str = key.decode() if isinstance(key, bytes) else key
            if key_str.startswith(prefix):
                yield key_str

    async def _mget(*keys):
        return [await redis_mock.get(key) for key in keys]

    redis_mock.scan_iter = _scan_iter
    redis_mock.mget = AsyncMock(side_effect=_mget)


class TrackingAsyncStream(httpx.AsyncByteStream):
    """记录分块拉取次数与关闭状态的测试字节流，用于断言零整包预缓冲（M4/M10 同款）。"""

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
