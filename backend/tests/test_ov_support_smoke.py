"""_ov_support 共享测试基建 smoke 测试（M16.2）。

锁定 ``from _ov_support.xxx import ...`` 扁平 import 通路（与 ``_m3_support`` 同机制）与
共享件纯单元行为；fixture 按绑定名在各包 conftest 作用域的注册由七包换装回归逐包验证
（包级用例计数 ±0 即注册无缺漏），全量回归锁定本文件不被漏跑。
"""

import asyncio

import pytest
from _ov_support.b_support import iter_api_routes
from _ov_support.common import TrackingAsyncStream
from fastapi import APIRouter, FastAPI


def test_import_path_flat() -> None:
    """扁平 import 通路与关键导出存在性（M16.2 硬要求）。"""
    from _ov_support import a_support as _a  # noqa: F401 - smoke 本身即验证通路
    from _ov_support import b_support as _b
    from _ov_support import common as _c

    for name in ("make_pin_ov_root_key", "_ov_transport_sandbox", "install_redis_scan_support", "TrackingAsyncStream"):
        assert hasattr(_c, name), name
    for name in (
        "db",
        "ov_mock",
        "ov_calls",
        "make_tenant",
        "make_user",
        "login_headers",
        "auth_factory",
        "env_admin_username",
        "_ov_root_client_sandbox",
        "mock_redis_scan_support_root",
    ):
        assert hasattr(_a, name), name
    for name in (
        "ModuleEnv",
        "make_module_db_uri",
        "bootstrap_isolated_db",
        "build_isolated_app",
        "run_rbac_sync",
        "open_isolated_env",
        "login",
        "login_raw",
        "iter_api_routes",
        "make_accounts",
        "make_accounts_fixture",
        "mock_redis_scan_support_isolated",
    ):
        assert hasattr(_b, name), name

    # 共享夹具必须是 pytest fixture 对象（parsefactories 按 FixtureFunctionDefinition 类型识别）
    for obj in (_c._ov_transport_sandbox, _a.db, _a.ov_calls, _b.mock_redis_scan_support_isolated):
        assert type(obj).__name__ == "FixtureFunctionDefinition", obj


def test_tracking_async_stream_yields_counts_and_closes() -> None:
    """假流：分块计数与关闭状态按真实拉取路径记录（M4/M10 同款语义）。"""

    async def _run() -> None:
        stream = TrackingAsyncStream([b"ab", b"cd"])
        got = [chunk async for chunk in stream]
        assert got == [b"ab", b"cd"]
        assert stream.yielded == 2
        await stream.aclose()
        assert stream.closed

    asyncio.run(_run())


def test_tracking_async_stream_fail_after_raises() -> None:
    """假流：``fail_after`` 在第 N 块后主动抛错（模拟流中断）。"""

    async def _run() -> None:
        stream = TrackingAsyncStream([b"ab", b"cd"], fail_after=1, error=ValueError("boom"))
        got: list[bytes] = []
        with pytest.raises(ValueError, match="boom"):
            async for chunk in stream:
                got.append(chunk)
        assert got == [b"ab"]
        assert stream.yielded == 1

    asyncio.run(_run())


def test_iter_api_routes_expands_included_router() -> None:
    """路由递归展开：沿 ``include_router`` 前缀取到插件子路由的 (全路径, APIRoute)。"""
    parent = FastAPI()
    child = APIRouter()

    @child.get("/items/{item_id}")
    def _items(item_id: int) -> None: ...

    parent.include_router(child, prefix="/api")

    found = dict(iter_api_routes(parent.routes))
    assert "/api/items/{item_id}" in found
    route = found["/api/items/{item_id}"]
    assert route.path == "/items/{item_id}"
