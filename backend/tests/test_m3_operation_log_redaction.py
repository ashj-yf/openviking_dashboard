"""M3b.1 操作日志脱敏（C3 / DEC-009 / DEC-019）。

覆盖：
- 敏感键集合扩展为 22 个（含 D-02 补充的 seed），新增键在嵌套与大小写变体下都被脱敏；
- FA 内置 logout / token/refresh 的裸字符串令牌请求体不落明文（带与不带 /api/v1 前缀）；
- JWT 形态的裸字符串请求体在任意路径下都被脱敏；
- NoResponseBodyOperationLogRoute 的 response_json 恒为 "{}"，请求体照常脱敏；
- 普通路由类不回归（响应体脱敏后仍被记录）。
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any

import pytest
from fastapi import APIRouter, Body, Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.dependencies import get_current_user
from app.core.logger import logger
from app.core.router_class import NoResponseBodyOperationLogRoute, OperationLogRoute, _redact_sensitive
from app.modules.system.log.model import OperationLogModel

NEW_SENSITIVE_KEYS = (
    "key",
    "ov_user_key",
    "ov_user_key_encrypted",
    "bind_password",
    "admin_password",
    "bind_token",
    "seed",
)
UPSTREAM_SENSITIVE_KEYS = (
    "password",
    "passwd",
    "old_password",
    "new_password",
    "confirm_password",
    "captcha_key",
    "token",
    "access_token",
    "refresh_token",
    "api_key",
    "apikey",
    "secret",
    "client_secret",
    "secret_key",
    "authorization",
)
REDACTED = "******"
# 形如 header.payload.signature 的 JWT（三段都只含 \w 与 -）
JWT_LIKE = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJzZXNzaW9uLWlkLTEyMyJ9.c2lnbmF0dXJlLXZhbHVl-LW5vdC1hLXJlYWwta2V5"
PLAIN_OV_KEY = "plain-ov-user-key-7f3a9c"
PLAIN_TOKEN = "plain-access-token-91be"


# ---------------------------------------------------------------------------
# 探针路由（只装进测试进程共享的应用实例，不进仓库路由表）
# ---------------------------------------------------------------------------


def _install_probes(app: FastAPI) -> None:
    if getattr(app.state, "m3b1_probes_installed", False):
        return
    logged = APIRouter(route_class=OperationLogRoute)
    no_body = APIRouter(route_class=NoResponseBodyOperationLogRoute)

    @logged.post("/m3probe/echo")
    async def echo(payload: Annotated[str, Body()]):
        return {"ok": True}

    @logged.post("/m3probe/auth-echo")
    async def auth_echo(payload: Annotated[str, Body()], _auth: Annotated[object, Depends(get_current_user)]):
        return {"ok": True}

    @logged.post("/m3probe/normal")
    async def normal():
        return {"ov_user_key": PLAIN_OV_KEY, "access_token": PLAIN_TOKEN, "ok": 1}

    @no_body.post("/m3probe/no-body")
    async def no_body_route(payload: Annotated[dict[str, Any], Body()]):
        return {"ov_user_key": PLAIN_OV_KEY, "token": PLAIN_TOKEN, "ok": 1}

    # 插到路由表最前：应用尾部可能挂着前端静态目录（"/"），后追加的路由会被它遮蔽
    app.router.routes[0:0] = [*logged.routes, *no_body.routes]
    app.state.m3b1_probes_installed = True


def _install_nested_probes(app: FastAPI) -> None:
    """经两层 include_router 挂载的探针：与 FA 内置接口同样的嵌套结构。"""
    if getattr(app.state, "m3b1_nested_installed", False):
        return
    inner = APIRouter(route_class=OperationLogRoute)

    @inner.post("/token/refresh")
    async def nested_refresh(payload: Annotated[str, Body()]):
        return {"ok": True}

    outer = APIRouter(prefix="/m3nested")
    outer.include_router(inner)
    app.include_router(outer)
    app.state.m3b1_nested_installed = True


@pytest.fixture
def probe_client(test_client: TestClient) -> TestClient:
    _install_probes(test_client.app)
    return test_client


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------


def _login(client: TestClient) -> dict[str, str]:
    resp = client.post("/system/auth/login", data={"username": "admin", "password": "admin123"})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    return {"access_token": data["access_token"], "refresh_token": data["refresh_token"]}


@contextmanager
def _captured_logs(level: str = "WARNING") -> Iterator[list[str]]:
    """捕获应用日志，连堆栈一起捕获。

    显式带出 ``{exception}`` 并开启 diagnose / backtrace（应用在非 PROD 下的 sink 也是这个设置），
    断言「不进日志」时连堆栈一并覆盖。
    """
    lines: list[str] = []
    sink_id = logger.add(lambda message: lines.append(str(message)), level=level, format="{level} {name}: {message}\n{exception}", diagnose=True, backtrace=True)
    try:
        yield lines
    finally:
        logger.remove(sink_id)


def _latest_operation_log(client: TestClient, method: str, path_suffix: str) -> dict[str, Any] | None:
    """取指定方法、路径后缀的最新一条操作日志（同步测试串行执行，最新一条即本次请求的记录）。"""

    async def _query() -> dict[str, Any] | None:
        from app.core.database import async_db_session

        async with async_db_session() as session:
            stmt = (
                select(OperationLogModel)
                .where(OperationLogModel.request_method == method, OperationLogModel.request_path.like(f"%{path_suffix}"))
                .order_by(OperationLogModel.id.desc())
                .limit(1)
            )
            row = (await session.execute(stmt)).scalars().first()
            if row is None:
                return None
            return {
                "username": row.username,
                "request_path": row.request_path,
                "request_payload": row.request_payload,
                "response_json": row.response_json,
                "response_code": row.response_code,
            }

    portal = client.portal
    assert portal is not None
    return portal.call(_query)


# ---------------------------------------------------------------------------
# 敏感键扩展
# ---------------------------------------------------------------------------


def test_sensitive_keys_is_a_22_key_constant_shared_with_router_class() -> None:
    """键集合本体在 app.core.sensitive_keys，router_class._SENSITIVE_KEYS 指向同一对象。"""
    import app.core.router_class as router_class
    from app.core.sensitive_keys import SENSITIVE_KEYS

    assert len(SENSITIVE_KEYS) == 22
    assert set(UPSTREAM_SENSITIVE_KEYS) <= SENSITIVE_KEYS
    assert set(NEW_SENSITIVE_KEYS) <= SENSITIVE_KEYS
    assert router_class._SENSITIVE_KEYS is SENSITIVE_KEYS


@pytest.mark.parametrize("key", NEW_SENSITIVE_KEYS)
def test_redact_sensitive_covers_new_keys_nested_and_case_variants(key: str) -> None:
    upper_key, mixed_key = key.upper(), key[:1].upper() + key[1:]
    payload = {
        key: "plain-value",
        upper_key: "plain-value",
        "items": [{key: "plain-value"}, {"Keep": "plain-value"}],
        "nested": {"deep": {mixed_key: "plain-value", "note": "plain-value"}},
    }
    out = _redact_sensitive(payload)
    assert out[key] == REDACTED
    assert out[upper_key] == REDACTED
    assert out["items"][0][key] == REDACTED
    assert out["nested"]["deep"][mixed_key] == REDACTED
    # 非敏感键的值原样保留
    assert out["items"][1]["Keep"] == "plain-value"
    assert out["nested"]["deep"]["note"] == "plain-value"


# ---------------------------------------------------------------------------
# 操作日志 username 来源（终审 Minor-4：request.state.ctx 由认证依赖设置）
# ---------------------------------------------------------------------------


def test_operation_log_username_comes_from_auth_ctx(probe_client: TestClient) -> None:
    """走认证依赖的请求：操作日志 username 取自登录用户名，不再恒落 "unknown"。"""
    tokens = _login(probe_client)
    resp = probe_client.post("/m3probe/auth-echo", json="who-am-i", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert resp.status_code == 200, resp.text

    row = _latest_operation_log(probe_client, "POST", "/m3probe/auth-echo")
    assert row is not None, "认证探针的操作日志未落库"
    assert row["username"] == "admin"


def test_operation_log_username_stays_unknown_without_auth_dependency(probe_client: TestClient) -> None:
    """不走认证依赖的请求（ctx 未设置）：username 兜底 "unknown"，与上游消费点形态一致。"""
    resp = probe_client.post("/m3probe/echo", json="anonymous")
    assert resp.status_code == 200, resp.text

    row = _latest_operation_log(probe_client, "POST", "/m3probe/echo")
    assert row is not None
    assert row["username"] == "unknown"


# ---------------------------------------------------------------------------
# 裸字符串令牌请求体
# ---------------------------------------------------------------------------


def test_logout_bare_access_token_is_masked(test_client: TestClient) -> None:
    tokens = _login(test_client)
    resp = test_client.post(
        "/system/auth/logout",
        json=tokens["access_token"],
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert resp.status_code == 200, resp.text

    row = _latest_operation_log(test_client, "POST", "/system/auth/logout")
    assert row is not None, "logout 的操作日志未落库"
    assert tokens["access_token"] not in (row["request_payload"] or "")
    assert json.loads(row["request_payload"]) == {"body": REDACTED}


def test_logout_bare_access_token_is_masked_with_api_v1_prefix(test_client: TestClient) -> None:
    tokens = _login(test_client)
    resp = test_client.post(
        "/api/v1/system/auth/logout",
        json=tokens["access_token"],
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert resp.status_code == 200, resp.text

    row = _latest_operation_log(test_client, "POST", "/system/auth/logout")
    assert row is not None, "logout 的操作日志未落库"
    assert row["request_path"].endswith("/system/auth/logout")
    assert tokens["access_token"] not in (row["request_payload"] or "")
    assert json.loads(row["request_payload"]) == {"body": REDACTED}


def test_refresh_bare_refresh_token_is_masked(test_client: TestClient) -> None:
    tokens = _login(test_client)
    resp = test_client.post("/system/auth/token/refresh", json=tokens["refresh_token"])
    assert resp.status_code == 200, resp.text
    issued = resp.json()["data"]

    row = _latest_operation_log(test_client, "POST", "/system/auth/token/refresh")
    assert row is not None, "token/refresh 的操作日志未落库"
    assert tokens["refresh_token"] not in (row["request_payload"] or "")
    assert json.loads(row["request_payload"]) == {"body": REDACTED}
    # 刷新响应里的新令牌同样不得落库（按敏感键名脱敏）
    recorded_response = json.loads(row["response_json"])
    assert recorded_response["data"]["access_token"] == REDACTED
    assert recorded_response["data"]["refresh_token"] == REDACTED
    assert issued["access_token"] not in row["response_json"]
    assert issued["refresh_token"] not in row["response_json"]


def test_login_credentials_and_tokens_are_masked_in_operation_log(test_client: TestClient) -> None:
    """FA 内置登录：请求里的口令与响应里的令牌都不得明文落库（C3 回归）。"""
    tokens = _login(test_client)

    row = _latest_operation_log(test_client, "POST", "/system/auth/login")
    assert row is not None, "登录的操作日志未落库"
    assert json.loads(row["request_payload"])["form"] == {"username": "admin", "password": REDACTED}
    recorded_response = json.loads(row["response_json"])
    assert recorded_response["data"]["access_token"] == REDACTED
    assert recorded_response["data"]["refresh_token"] == REDACTED
    assert tokens["access_token"] not in row["response_json"]


def test_refresh_bare_refresh_token_is_masked_with_api_v1_prefix(test_client: TestClient) -> None:
    tokens = _login(test_client)
    resp = test_client.post("/api/v1/system/auth/token/refresh", json=tokens["refresh_token"])
    assert resp.status_code == 200, resp.text

    row = _latest_operation_log(test_client, "POST", "/system/auth/token/refresh")
    assert row is not None, "token/refresh 的操作日志未落库"
    assert tokens["refresh_token"] not in (row["request_payload"] or "")
    assert json.loads(row["request_payload"]) == {"body": REDACTED}


def test_jwt_shaped_bare_string_is_masked_on_any_path(probe_client: TestClient) -> None:
    resp = probe_client.post("/m3probe/echo", json=JWT_LIKE)
    assert resp.status_code == 200, resp.text

    row = _latest_operation_log(probe_client, "POST", "/m3probe/echo")
    assert row is not None
    assert JWT_LIKE not in (row["request_payload"] or "")
    assert json.loads(row["request_payload"]) == {"body": REDACTED}


def test_plain_bare_string_on_other_paths_is_still_recorded(probe_client: TestClient) -> None:
    """非令牌路径上的普通裸字符串不属于脱敏范围，照常记录（限定 ② 的作用范围）。"""
    resp = probe_client.post("/m3probe/echo", json="just-a-name")
    assert resp.status_code == 200, resp.text

    row = _latest_operation_log(probe_client, "POST", "/m3probe/echo")
    assert row is not None
    assert json.loads(row["request_payload"]) == {"body": "just-a-name"}


@pytest.mark.parametrize("route_path", ["/system/auth/logout", "/system/auth/token/refresh"])
def test_token_routes_mask_any_bare_string(route_path: str) -> None:
    """令牌端点上的裸字符串一律屏蔽，不要求它长得像 JWT（路径规则独立于 JWT 形态规则）。

    这两个端点的服务层遇到无效令牌会直接抛 401，请求到不了落库那一步，所以该规则用纯函数锁定。
    """
    from app.core.router_class import _mask_bare_string_body

    assert _mask_bare_string_body(route_path, "not-a-jwt-value") == REDACTED
    assert _mask_bare_string_body(route_path, JWT_LIKE) == REDACTED


def test_token_route_rule_matches_full_path_of_nested_routers(test_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """路径规则按完整接口路径匹配，不依赖作用域里的路由对象。

    FastAPI 0.138 嵌套 include_router 时，``scope["route"].path`` 是未加前缀的原始路径
    （这里是 ``/token/refresh``，而不是 ``/m3nested/token/refresh``）；按它匹配会让令牌端点规则落空。
    """
    import app.core.router_class as router_class

    _install_nested_probes(test_client.app)
    monkeypatch.setattr(router_class, "_TOKEN_BODY_ROUTES", frozenset({"/m3nested/token/refresh"}))
    for url in ("/m3nested/token/refresh", "/api/v1/m3nested/token/refresh"):
        resp = test_client.post(url, json="not-a-jwt-value")
        assert resp.status_code == 200, resp.text

        row = _latest_operation_log(test_client, "POST", "/m3nested/token/refresh")
        assert row is not None, url
        assert row["request_path"].endswith("/m3nested/token/refresh")
        assert json.loads(row["request_payload"]) == {"body": REDACTED}, url


def test_other_routes_keep_ordinary_bare_string() -> None:
    """非令牌端点上的普通裸字符串、不符合 JWT 形态的值都不屏蔽（限定屏蔽范围）。"""
    from app.core.router_class import _mask_bare_string_body

    assert _mask_bare_string_body("/m3probe/echo", "just-a-name") == "just-a-name"
    # 与 JWT 形态相近但不完全一致的值不误伤
    assert _mask_bare_string_body("/m3probe/echo", "eyJabc.def") == "eyJabc.def"
    assert _mask_bare_string_body("/m3probe/echo", "prefix eyJabc.def.ghi") == "prefix eyJabc.def.ghi"
    assert _mask_bare_string_body("/m3probe/echo", "eyJabc.def.ghi=") == "eyJabc.def.ghi="


def test_jwt_shaped_plain_text_body_is_masked(probe_client: TestClient) -> None:
    """以 text/plain 发送的裸 JWT 不是合法 JSON，会走「原文兜底」分支，同样不得落明文。"""
    resp = probe_client.post("/m3probe/echo", content=JWT_LIKE, headers={"Content-Type": "text/plain"})
    assert resp.status_code == 200, resp.text

    row = _latest_operation_log(probe_client, "POST", "/m3probe/echo")
    assert row is not None
    assert JWT_LIKE not in (row["request_payload"] or "")
    assert json.loads(row["request_payload"]) == {"body": REDACTED}


def test_unquoted_token_on_token_route_plain_text_is_masked(test_client: TestClient) -> None:
    """FA 内置 logout 以 text/plain 收到不带引号的令牌时能正常登出，落库值仍必须是 "******"。"""
    tokens = _login(test_client)
    resp = test_client.post(
        "/system/auth/logout",
        content=tokens["access_token"],
        headers={"Content-Type": "text/plain", "Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert resp.status_code == 200, resp.text

    row = _latest_operation_log(test_client, "POST", "/system/auth/logout")
    assert row is not None
    assert tokens["access_token"] not in (row["request_payload"] or "")
    assert json.loads(row["request_payload"]) == {"body": REDACTED}


# ---------------------------------------------------------------------------
# 禁响应体落库路由
# ---------------------------------------------------------------------------


def test_no_response_body_route_writes_empty_response_json(probe_client: TestClient) -> None:
    resp = probe_client.post("/m3probe/no-body", json={"ov_user_key": PLAIN_OV_KEY, "name": "probe"})
    assert resp.status_code == 200, resp.text
    # 对客户端的响应不受影响（探针路由直接返回 dict，不套信封）
    assert resp.json()["ov_user_key"] == PLAIN_OV_KEY

    row = _latest_operation_log(probe_client, "POST", "/m3probe/no-body")
    assert row is not None
    assert row["response_json"] == "{}"
    # 请求体照常记录且已脱敏
    assert PLAIN_OV_KEY not in (row["request_payload"] or "")
    assert json.loads(row["request_payload"]) == {"body": {"ov_user_key": REDACTED, "name": "probe"}}
    assert PLAIN_TOKEN not in row["response_json"]


def test_normal_route_still_records_redacted_response_body(probe_client: TestClient) -> None:
    resp = probe_client.post("/m3probe/normal")
    assert resp.status_code == 200, resp.text

    row = _latest_operation_log(probe_client, "POST", "/m3probe/normal")
    assert row is not None
    assert json.loads(row["response_json"]) == {"ov_user_key": REDACTED, "access_token": REDACTED, "ok": 1}


def test_no_response_body_route_records_login_like_payload_without_leaking(probe_client: TestClient) -> None:
    """禁落库路由的请求体脱敏与父类一致：口令类键同样被屏蔽。"""
    body = {"username": "probe", "password": "Probe-Pass-123", "bind_token": "bind-plain-token"}
    resp = probe_client.post("/m3probe/no-body", json=body)
    assert resp.status_code == 200, resp.text

    row = _latest_operation_log(probe_client, "POST", "/m3probe/no-body")
    assert row is not None
    payload = row["request_payload"] or ""
    assert "Probe-Pass-123" not in payload
    assert "bind-plain-token" not in payload
    assert json.loads(payload)["body"] == {"username": "probe", "password": REDACTED, "bind_token": REDACTED}


# ---------------------------------------------------------------------------
# 日志卫生：脱敏过程自身不把明文带进应用日志
# ---------------------------------------------------------------------------


def test_redaction_never_logs_plaintext(probe_client: TestClient) -> None:
    with _captured_logs() as lines:
        probe_client.post("/m3probe/no-body", json={"ov_user_key": PLAIN_OV_KEY, "password": "Probe-Pass-123"})
    joined = "\n".join(lines)
    assert PLAIN_OV_KEY not in joined
    assert "Probe-Pass-123" not in joined
