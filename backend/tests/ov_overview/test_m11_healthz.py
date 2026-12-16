"""M11.1 ``GET /healthz``（对账表 #1，公开免鉴权、不走信封）。

行为与现网逐条一致（``pre-fa-migration:backend/app/services/health_service.py``）：

- 数据库探针 ``SELECT 1`` 自己取连接、捕获全部异常（**不经过 ``db_getter``**——它建会话
  失败时在进入处理函数前抛异常，会被全局处理器变成 500 信封，永远拿不到 503 四键响应体）；
- OpenViking 探针：一次性 root 客户端调 ``OVSystemAPI.health()``，任何异常只降级不外抛；
- 版本探测：``client.request("GET", "/health")`` 结果为字典且 ``version`` 是字符串才取用，
  任何失败只影响 ``version``；用完关闭自己创建的客户端；
- HTTP 状态码只看数据库（``db=true`` → 200，否则 503），响应体恒为四键。
"""

from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.config.setting import settings
from app.modules.system.log.model import OperationLogModel
from app.plugin.module_ov_openviking.client import OVClient, set_test_transport
from tests.ov_overview.conftest import ModuleEnv, _build_app

#: 一次探活会命中的两条 OV 路径
_DEBUG_HEALTH = "/api/v1/debug/health"
_ROOT_HEALTH = "/health"


def _ov_transport(routes: dict[str, httpx.Response | Exception]) -> tuple[httpx.MockTransport, list[str]]:
    """按路径分发响应的测试传输层：返回 (transport, 请求路径记录)。缺省路径返回 200 空对象。"""
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(f"{request.method} {request.url.path}")
        action = routes.get(request.url.path)
        if action is None:
            return httpx.Response(200, json={})
        if isinstance(action, Exception):
            raise action
        return action

    return httpx.MockTransport(handler), calls


def _healthy_routes(version_body: dict | list | None = None) -> dict[str, httpx.Response | Exception]:
    """全部健康的路由表：``/api/v1/debug/health`` 200；``/health`` 按入参给版本探测结果。"""
    if version_body is None:
        version_body = {"status": "ok", "healthy": True, "version": "0.5.4", "auth_mode": "root"}
    return {_DEBUG_HEALTH: httpx.Response(200, json={}), _ROOT_HEALTH: httpx.Response(200, json=version_body)}


# ---------------------------------------------------------------------------
# 探针结果矩阵
# ---------------------------------------------------------------------------


def test_healthz_all_healthy(synced_client: TestClient) -> None:
    """全部正常：200、四键齐全、status=ok、版本取自 OV 根路径 /health。"""
    transport, calls = _ov_transport(_healthy_routes())
    set_test_transport(transport)
    resp = synced_client.get("/healthz")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body == {"status": "ok", "db": True, "openviking": True, "version": "0.5.4"}
    assert sorted(calls) == [f"GET {_DEBUG_HEALTH}", f"GET {_ROOT_HEALTH}"]


def test_healthz_not_envelope(synced_client: TestClient) -> None:
    """响应不走信封：顶层没有 code / success / msg / data / status_code，只有四个字段。"""
    resp = synced_client.get("/healthz")
    assert resp.status_code in (200, 503)
    body = resp.json()
    assert set(body) == {"status", "db", "openviking", "version"}
    for forbidden in ("code", "success", "msg", "data", "status_code"):
        assert forbidden not in body


def test_healthz_db_down_returns_503_with_four_keys(
    synced_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """数据库不可用：503 且响应体仍是四键结构；这条用例必须在不用 db_getter 的前提下成立。

    让探针会话工厂在取连接时直接抛异常（等价「引擎指向不可达的库」）；探针必须把异常
    吞掉降级为 ``db=false``，响应里不得出现异常文本。
    """
    import app.core.database as database_module

    def _broken_session_factory():
        raise RuntimeError("boom-unreachable-db")

    monkeypatch.setattr(database_module, "async_db_session", _broken_session_factory)

    transport, _calls = _ov_transport(_healthy_routes())
    set_test_transport(transport)

    resp = synced_client.get("/healthz")
    assert resp.status_code == 503, resp.text
    body = resp.json()
    assert set(body) == {"status", "db", "openviking", "version"}
    assert body["db"] is False
    assert body["status"] == "degraded"
    assert body["openviking"] is True
    assert "boom" not in resp.text, "响应体不得外泄异常文本"


def test_healthz_ov_unavailable_degraded_but_200(synced_client: TestClient) -> None:
    """OV 不可用（HTTP 5xx）：200、openviking=false、status=degraded、db 不受影响。"""
    transport, _calls = _ov_transport({_DEBUG_HEALTH: httpx.Response(503, text="OV down")})
    set_test_transport(transport)
    resp = synced_client.get("/healthz")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["db"] is True
    assert body["openviking"] is False
    assert body["status"] == "degraded"
    assert body["version"] is None


def test_healthz_root_key_missing_degraded_but_200(
    synced_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """未配置 root key：OV 探针直接降级，不外抛；200 且 status=degraded。"""
    monkeypatch.setattr(settings, "OPENVIKING_ROOT_KEY", "")
    resp = synced_client.get("/healthz")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["openviking"] is False
    assert body["status"] == "degraded"
    assert body["db"] is True
    assert body["version"] is None


@pytest.mark.parametrize(
    "version_body",
    [
        [1, 2, 3],  # 非字典
        {"status": "ok"},  # 缺 version 键
        {"version": 123},  # version 不是字符串
    ],
    ids=["non-dict", "missing-version", "non-string-version"],
)
def test_healthz_version_probe_malformed_results_in_null(synced_client: TestClient, version_body: dict | list) -> None:
    """版本探测返回非字典 / 缺 version / version 非字符串：version=null，其余字段不变。"""
    transport, _calls = _ov_transport(_healthy_routes(version_body))
    set_test_transport(transport)
    resp = synced_client.get("/healthz")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["version"] is None
    assert body["openviking"] is True
    assert body["db"] is True
    assert body["status"] == "ok"


def test_healthz_version_probe_transport_failure_keeps_ov_ok(synced_client: TestClient) -> None:
    """OV 探活成功但版本探测失败（/health 抛传输错误）：openviking=true 且 version=null。"""
    transport, _calls = _ov_transport(
        {_DEBUG_HEALTH: httpx.Response(200, json={}), _ROOT_HEALTH: httpx.ConnectError("root path unreachable")}
    )
    set_test_transport(transport)
    resp = synced_client.get("/healthz")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["openviking"] is True
    assert body["version"] is None
    assert body["status"] == "ok"


def test_healthz_version_probe_unwraps_ov_envelope(synced_client: TestClient) -> None:
    """v0.5.4 信封形态的 /health（{status, result, error}）：剥壳后取 result.version。"""
    transport, _calls = _ov_transport(
        _healthy_routes({"status": "ok", "result": {"version": "9.9.9"}, "error": None})
    )
    set_test_transport(transport)
    body = synced_client.get("/healthz").json()
    assert body["version"] == "9.9.9"


# ---------------------------------------------------------------------------
# 免鉴权与门禁
# ---------------------------------------------------------------------------


def test_healthz_public_no_authorization_header(synced_client: TestClient) -> None:
    """不带任何请求头访问成功（公开免鉴权）。"""
    resp = synced_client.get("/healthz")
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "ok"


def test_healthz_reachable_with_must_change_password_identity(synced_client: TestClient, accounts: dict) -> None:
    """带 ``must_change_password=True`` 的身份访问不受改密门禁拦截。"""
    resp = synced_client.get("/healthz", headers=accounts["gate_user_headers"])
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body) == {"status", "db", "openviking", "version"}


def test_healthz_writes_no_operation_log(synced_env: ModuleEnv, synced_client: TestClient) -> None:
    """调用前后 ``sys_operation_log`` 行数不变（GET 不进操作日志）。"""

    async def _count() -> int:
        async with synced_env.session_factory() as db:
            return await db.scalar(select(func.count()).select_from(OperationLogModel)) or 0

    import asyncio

    before = asyncio.run(_count())
    for _ in range(3):
        resp = synced_client.get("/healthz")
        assert resp.status_code == 200
    assert asyncio.run(_count()) == before


# ---------------------------------------------------------------------------
# 注册顺序与客户端生命周期
# ---------------------------------------------------------------------------


def test_healthz_registered_before_frontend_mount(
    synced_env: ModuleEnv, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """让 ``FRONTEND_DIST_DIR`` 指向存在 index.html 的临时目录后重建应用：``/healthz`` 仍命中本端点。

    路由按注册顺序匹配：health_router 必须在 ``register_frontend()`` 把构建产物挂到 ``/``
    之前注册，否则会被吞掉成静态文件 404。
    """
    from app.config import path_conf

    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    (dist_dir / "index.html").write_text("<html><body>OV-DIST-MARKER</body></html>", encoding="utf-8")
    monkeypatch.setattr(path_conf, "FRONTEND_DIST_DIR", dist_dir)

    app = _build_app(synced_env.session_factory)
    with TestClient(app) as client:
        resp = client.get("/healthz")
        assert resp.status_code == 200, f"/healthz 应命中探活端点而非静态挂载: {resp.status_code} {resp.text[:200]}"
        body = resp.json()
        assert set(body) == {"status", "db", "openviking", "version"}
        # 前端挂载本身仍然生效：根路径返回构建产物
        index = client.get("/")
        assert index.status_code == 200
        assert "OV-DIST-MARKER" in index.text


def test_healthz_closes_clients_it_creates(synced_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """探活结束后，本端点创建的 ``OVClient`` 都已关闭。"""
    from app.plugin.module_ov_overview import health as health_module

    created: list[OVClient] = []
    real_root_client = health_module.root_client

    def _spy() -> OVClient:
        client = real_root_client()
        created.append(client)
        return client

    monkeypatch.setattr(health_module, "root_client", _spy)

    resp = synced_client.get("/healthz")
    assert resp.status_code == 200, resp.text
    assert len(created) == 1, "一次探活只应创建一个 OV 客户端"
    # aclose 后内部 httpx.AsyncClient 被置空并关闭
    for client in created:
        assert client._client is None, "探活创建的 OVClient 未关闭"  # noqa: SLF001 - 测试观察私有连接池状态
