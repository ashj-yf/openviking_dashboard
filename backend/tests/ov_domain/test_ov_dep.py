"""M5.5 应用级 OV 客户端依赖：app.state 单例、不按请求关闭、缺 root key 时 503。

lifespan 接线用真实 ``app.lifespan`` 跑一遍（打桩外部依赖），断言单例创建时机与
停机时的 ``aclose_shared_clients()``。
"""

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.common.enums import RET
from app.config.setting import settings
from app.core.exceptions import CustomException
from app.plugin.module_ov_openviking.dep import get_root_admin_api, pop_root_client_singleton
from tests.ov_domain.conftest import TEST_ROOT_KEY


def _request_with_app(app: Any) -> Request:
    return Request({"type": "http", "app": app, "headers": [], "query_string": b""})


def test_get_root_admin_api_returns_app_level_singleton(test_client: TestClient) -> None:
    req = _request_with_app(test_client.app)
    api1 = get_root_admin_api(req)
    api2 = get_root_admin_api(req)
    # 同一单例：不按请求重建；key 取自应用配置
    assert api1.c is api2.c
    assert api1.c.api_key == TEST_ROOT_KEY


def test_singleton_stored_on_app_state(test_client: TestClient) -> None:
    api = get_root_admin_api(_request_with_app(test_client.app))
    assert test_client.app.state.ov_root_client is api.c


def test_get_root_admin_api_raises_503_without_root_key(test_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "OPENVIKING_ROOT_KEY", "")
    pop_root_client_singleton(test_client.app)
    with pytest.raises(CustomException) as exc_info:
        get_root_admin_api(_request_with_app(test_client.app))
    assert exc_info.value.msg == "未配置 OPENVIKING_ROOT_KEY"
    assert exc_info.value.code == RET.SERVICE_UNAVAILABLE.code


def test_singleton_rebuilds_lazily_after_pop(test_client: TestClient) -> None:
    api1 = get_root_admin_api(_request_with_app(test_client.app))
    pop_root_client_singleton(test_client.app)
    api2 = get_root_admin_api(_request_with_app(test_client.app))
    assert api1.c is not api2.c


def test_http_503_envelope_without_root_key(
    test_client: TestClient, auth_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """缺 root key 的 503 信封打在用到 OV 依赖的接口上（列表接口本就不触达 OV，返回 200）。"""
    monkeypatch.setattr(settings, "OPENVIKING_ROOT_KEY", "")
    pop_root_client_singleton(test_client.app)
    assert test_client.get("/ov_tenant", headers=auth_headers).status_code == 200  # 列表零 OV 依赖
    resp = test_client.get("/ov_tenant/99999999", headers=auth_headers)
    assert resp.status_code == 503  # 依赖在 handler 之前解析：还没到 404 判定就先 503
    body = resp.json()
    assert body["code"] == 503
    assert body["success"] is False
    assert body["msg"] == "未配置 OPENVIKING_ROOT_KEY"


async def test_lifespan_creates_root_client_and_closes_shared_clients_on_shutdown() -> None:
    from app import lifespan

    order: list[str] = []
    from app.plugin.module_ov_openviking import dep

    real_create = dep.create_root_client_singleton

    async def _init_db(self: Any) -> None:
        order.append("init_db")

    async def _sync_env_admin() -> None:
        order.append("sync_env_admin")

    def _create(app: Any) -> Any:
        order.append("create_root_client")
        return real_create(app)

    app = SimpleNamespace(state=SimpleNamespace(redis=object()))
    with (
        patch("app.validate_settings"),
        patch("app.scripts.initialize.InitializeData.init_db", new=_init_db),
        patch("app.scripts.ov_bootstrap.sync_env_admin", new=_sync_env_admin),
        patch("app.scripts.ov_bootstrap.sync_ov_rbac_on_startup", new=AsyncMock()),
        patch("app.core.redis_crud.redis_connect", new=AsyncMock()),
        patch("app.modules.system.params.service.ParamsService.init_cache", new=AsyncMock()),
        patch("app.modules.system.dict.service.DictDataService.init_cache", new=AsyncMock()),
        patch("app.core.database.async_engine") as engine,
        patch("app.console_start", new=MagicMock()),
        patch("app.console_end", new=MagicMock()),
        patch.object(dep, "create_root_client_singleton", _create),
        patch.object(dep, "aclose_shared_clients", new=AsyncMock()) as aclose_mock,
    ):
        engine.dispose = AsyncMock()
        async with lifespan(app):
            # 启动阶段就创建了单例（在数据库初始化与超管同步之后）
            assert order == ["init_db", "sync_env_admin", "create_root_client"]
            assert app.state.ov_root_client is not None
        # 停机阶段回收连接池，并清掉单例
        aclose_mock.assert_awaited_once()
        assert getattr(app.state, "ov_root_client", None) is None


def test_auth_dependency_order_on_list_route(
    test_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """未认证时 401 先于 503：根 key 缺失不能替代认证检查（DEC-051 的反面用例）。"""
    monkeypatch.setattr(settings, "OPENVIKING_ROOT_KEY", "")
    pop_root_client_singleton(test_client.app)
    resp = test_client.get("/ov_tenant")
    assert resp.status_code == 401
