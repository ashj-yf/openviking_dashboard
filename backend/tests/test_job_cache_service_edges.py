"""缓存浏览边缘。"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.core.exceptions import CustomException
import app.modules.monitor.cache.browser as B


async def test_cache_browser_edges() -> None:
    assert B._text(b"abc")[0] == "abc"
    with pytest.raises(CustomException):
        await B.RedisBrowserService.get_value(None, db=0, key="")
    class R:
        connection_pool = SimpleNamespace(connection_kwargs={"db": 0})
        async def aclose(self): pass
        async def type(self, k): return "set"
        async def sscan(self, k, count=200): return (0, [b"a", b"b"])
        async def get(self, k): return b"x"
        async def ttl(self, k): return -1
        async def memory_usage(self, k): return 1
    out = await B.RedisBrowserService.get_value(R(), db=0, key="k")
    assert out is not None
