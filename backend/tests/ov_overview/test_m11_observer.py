"""M11.2 ``GET /ov_overview/observer``（#33）与 ``GET /ov_overview/observer/{component}``（#34）。

- #33：对七个白名单组件 ``asyncio.gather`` 并发聚合；单组件失败只降级本组件
  （data=null、error=消息），全部失败仍是 200；
- #34：组件名不在白名单 → 404「未知 observer 组件」且不产生 OV 调用；在白名单 →
  ``{data: 原样, error: null}``；OV 出错不降级，``OpenVikingError`` 冒泡由全局处理器
  转成 ``ErrorResponse(data={"ov_status": ...})``；
- 权限 ``ov:overview:observer``：admin 专属，团队管理员与普通用户 403「无权限操作」。
"""

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from app.plugin.module_ov_openviking.client import set_test_transport
from app.plugin.module_ov_openviking.system import OBSERVER_COMPONENTS

_OBSERVER_PREFIX = "/api/v1/observer"


def _observer_transport(
    routes: dict[str, httpx.Response], *, gate: asyncio.Event | None = None, stats: dict | None = None
) -> httpx.MockTransport:
    """按完整路径分发响应的测试传输层；带闸门时记录在途峰值（并发观察）。

    handler 必须是 async：闸门逻辑要在同一事件循环内 ``await``，让七个组件请求真正
    并发在途（httpx.MockTransport 对 async handler 会正常 await）。
    """

    async def handler(request: httpx.Request) -> httpx.Response:
        route = routes.get(request.url.path)
        if gate is not None and stats is not None:
            stats["inflight"] += 1
            stats["peak"] = max(stats["peak"], stats["inflight"])
            if stats["inflight"] >= 2:
                gate.set()
            try:
                # 在闸门处等第二个请求到达；超时（实现不是并发）也放行返回 200，
                # 由调用方对 peak 的断言给出干净的失败信号
                await asyncio.wait_for(gate.wait(), timeout=2)
            except TimeoutError:  # asyncio.TimeoutError 在 3.12 即 TimeoutError
                pass
            finally:
                stats["inflight"] -= 1
        if route is None:
            return httpx.Response(200, json={})
        return route

    return httpx.MockTransport(handler)


# ---------------------------------------------------------------------------
# 七组件聚合（#33）
# ---------------------------------------------------------------------------


def test_observer_aggregate_has_all_seven_components(synced_client: TestClient, accounts: dict) -> None:
    """聚合响应的 components 键齐全且每个分节结构正确。"""
    resp = synced_client.get("/ov_overview/observer", headers=accounts["admin_headers"])
    assert resp.status_code == 200, resp.text
    envelope = resp.json()
    assert envelope["code"] == 0 and envelope["success"] is True
    components = envelope["data"]["components"]
    assert set(components) == set(OBSERVER_COMPONENTS)
    for name, section in components.items():
        assert section == {"data": {}, "error": None}, f"组件 {name} 分节结构不符: {section}"


def test_observer_aggregate_is_concurrent(synced_client: TestClient, accounts: dict) -> None:
    """确实并发：带闸门的假传输层观察在途峰值，必须大于 1。"""
    gate = asyncio.Event()
    stats = {"inflight": 0, "peak": 0}
    set_test_transport(_observer_transport({}, gate=gate, stats=stats))

    resp = synced_client.get("/ov_overview/observer", headers=accounts["admin_headers"])
    assert resp.status_code == 200, resp.text
    assert stats["peak"] > 1, f"七组件聚合未并发：在途峰值 {stats['peak']}"


def test_observer_aggregate_single_failure_degrades_only_that_component(
    synced_client: TestClient, accounts: dict
) -> None:
    """单组件失败只降级本组件（data=null、error 非空），其余组件照常。"""
    routes = {f"{_OBSERVER_PREFIX}/models": httpx.Response(500, text="OV observer down")}
    set_test_transport(_observer_transport(routes))

    resp = synced_client.get("/ov_overview/observer", headers=accounts["admin_headers"])
    assert resp.status_code == 200, resp.text
    components = resp.json()["data"]["components"]
    assert set(components) == set(OBSERVER_COMPONENTS)
    assert components["models"] == {"data": None, "error": "OV observer down"}
    for name in OBSERVER_COMPONENTS:
        if name != "models":
            assert components[name] == {"data": {}, "error": None}


def test_observer_aggregate_all_failures_still_200(synced_client: TestClient, accounts: dict) -> None:
    """全部组件失败：HTTP 仍是 200，components 每格 data=null 且 error 非空。"""
    routes = {
        f"{_OBSERVER_PREFIX}/{component}": httpx.Response(500, text=f"{component} down")
        for component in OBSERVER_COMPONENTS
    }
    set_test_transport(_observer_transport(routes))

    resp = synced_client.get("/ov_overview/observer", headers=accounts["admin_headers"])
    assert resp.status_code == 200, resp.text
    components = resp.json()["data"]["components"]
    for name, section in components.items():
        assert section["data"] is None
        assert section["error"] == f"{name} down"


def test_observer_aggregate_preserves_component_payload(synced_client: TestClient, accounts: dict) -> None:
    """组件原始数据按组件名原样透传（信封剥壳后的内层 result）。"""
    routes = {
        f"{_OBSERVER_PREFIX}/queue": httpx.Response(
            200, json={"status": "ok", "result": {"depth": 3, "workers": ["w1"]}, "error": None}
        )
    }
    set_test_transport(_observer_transport(routes))

    components = synced_client.get("/ov_overview/observer", headers=accounts["admin_headers"]).json()["data"]["components"]
    assert components["queue"] == {"data": {"depth": 3, "workers": ["w1"]}, "error": None}


# ---------------------------------------------------------------------------
# 单组件（#34）
# ---------------------------------------------------------------------------


def test_observer_component_returns_wrapped_data(synced_client: TestClient, accounts: dict) -> None:
    """白名单组件：信封 data 为 {data: 原样结果, error: null}。"""
    routes = {
        f"{_OBSERVER_PREFIX}/lock": httpx.Response(
            200, json={"status": "ok", "result": {"held": False}, "error": None}
        )
    }
    set_test_transport(_observer_transport(routes))

    resp = synced_client.get("/ov_overview/observer/lock", headers=accounts["admin_headers"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"] == {"data": {"held": False}, "error": None}


def test_observer_component_invalid_name_404_without_ov_call(synced_client: TestClient, accounts: dict) -> None:
    """白名单外组件名：404「未知 observer 组件」，且不产生任何 OV 调用。"""
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(200, json={})

    set_test_transport(httpx.MockTransport(handler))

    resp = synced_client.get("/ov_overview/observer/no-such-component", headers=accounts["admin_headers"])
    assert resp.status_code == 404, resp.text
    assert resp.json()["msg"] == "未知 observer 组件"
    assert calls == [], "非法组件名不得产生 OV 调用"


def test_observer_component_ov_error_bubbles_to_envelope(synced_client: TestClient, accounts: dict) -> None:
    """单组件端点 OV 出错不降级：错误信封且 data.ov_status 等于 OV 状态码。"""
    routes = {f"{_OBSERVER_PREFIX}/system": httpx.Response(500, text="OV system down")}
    set_test_transport(_observer_transport(routes))

    resp = synced_client.get("/ov_overview/observer/system", headers=accounts["admin_headers"])
    assert resp.status_code == 500, resp.text
    envelope = resp.json()
    assert envelope["success"] is False
    assert envelope["msg"] == "OV system down"
    assert envelope["data"] == {"ov_status": 500}


# ---------------------------------------------------------------------------
# 权限
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/ov_overview/observer", "/ov_overview/observer/queue"])
def test_observer_forbidden_for_team_admin_and_user(synced_client: TestClient, accounts: dict, path: str) -> None:
    """``ov:overview:observer`` 是 admin 专属：团队管理员与普通用户都 403「无权限操作」。"""
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(200, json={})

    set_test_transport(httpx.MockTransport(handler))

    for role in ("team_admin_a", "member_a"):
        resp = synced_client.get(path, headers=accounts[f"{role}_headers"])
        assert resp.status_code == 403, f"{role} × {path}: {resp.text[:200]}"
        assert resp.json()["msg"] == "无权限操作"
    assert calls == [], "权限点拒绝不得产生任何 OV 调用"
