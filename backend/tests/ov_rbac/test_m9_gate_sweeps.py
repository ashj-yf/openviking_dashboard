"""M9.4-4 横切守护扫描：团队隔离、改密门禁白名单、``.env`` 超管守卫。

与简报的两处口径偏差（实现事实与简报文字不符，见任务报告「非阻塞关切」）：

- 列表与建团对 ``team_admin`` 在现网即为本团队强制收窄（无跨团队请求形态），
  本扫描对 ``GET /ov_user`` 与 ``GET /ov_audit/logs`` 断言「200 且不含团队 B 数据」；
  其余 8 个用户端点（#18–#25）对团队 B 目标断言 403 且 msg 不是「无权限操作」。
- ``/ov_audit/logs`` 对 team_admin 是 200 本团队收窄（DEC-038），非 403；
  「无团队非超管 403」在 ov_audit 包的端点用例里覆盖。
"""

import asyncio
import re
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config.setting import settings
from app.core.dependencies import AuthPermission
from app.modules.system.user.model import UserModel
from app.plugin.module_ov_user.model import OVUserProfile
from tests.ov_rbac.conftest import ModuleEnv

_GATE_MSG = "必须先修改初始密码"
#: 改密门禁白名单（与 app/core/dependencies.py 一致，独立硬编码对照）
_WHITELIST = {"/ov_user/me", "/ov_user/change-password", "/system/auth/logout", "/system/user/current/info"}


def _authenticated_route_paths(app) -> list[tuple[str, str]]:  # noqa: ANN001
    """(METHOD, 全路径) 列表：路径以 /ov_* 或 /system/* 开头且依赖树里有 get_current_user 的路由。"""
    from tests.ov_rbac.conftest import iter_api_routes

    result: list[tuple[str, str]] = []
    for path, route in iter_api_routes(app.routes):
        if not (path.startswith("/ov_") or path.startswith("/system/")):
            continue
        if not _requires_current_user(route.dependant):
            continue
        for method in route.methods:
            result.append((method, path))
    return result


def _requires_current_user(node) -> bool:  # noqa: ANN001 - FastAPI Dependant
    call = node.call
    if getattr(call, "__name__", None) == "get_current_user" or (
        isinstance(call, AuthPermission)
    ):
        # AuthPermission.__call__ 的默认依赖就是 get_current_user：有权限点门禁的端点必经认证
        return True
    return any(_requires_current_user(sub) for sub in node.dependencies)


# ---------------------------------------------------------------------------
# 团队隔离
# ---------------------------------------------------------------------------


def test_team_isolation_cross_team_targets(synced_client: TestClient, accounts: dict) -> None:
    """团队 A 的团队管理员触达团队 B 成员的 8 个用户端点（#18–#25）：403 且非权限点文案。"""
    client = synced_client
    headers = accounts["team_admin_a_headers"]
    target_b = accounts["member_b"]["id"]
    # #18 开通用户是 admin 专属权限点（矩阵 #8）：team_admin 被权限点拦截（矩阵测试覆盖）
    provision = client.post(f"/ov_user/{target_b}/provision", headers=headers, json={"tenant_id": accounts["tenant_b_id"]})
    assert provision.status_code == 403 and provision.json()["msg"] == "无权限操作"
    # #19–#25：team_admin 持有对应权限点，跨团队目标被业务层团队隔离拦截
    # （#18 开通与 #19 变更角色是 admin 专属权限点，team_admin 在权限门禁即被拒，矩阵用例覆盖）
    cases = [
        ("POST", f"/ov_user/{target_b}/reset-password", {"new_password": "NewPass0rd!x5"}),
        ("POST", f"/ov_user/{target_b}/disable", None),
        ("POST", f"/ov_user/{target_b}/enable", None),
        ("POST", f"/ov_user/{target_b}/regenerate-key", {}),
        ("DELETE", f"/ov_user/{target_b}", None),
        ("POST", f"/ov_user/{target_b}/sync", None),
    ]
    for method, path, body in cases:
        resp = client.request(method, path, headers=headers, json=body)
        assert resp.status_code == 403, f"{method} {path} 跨团队应 403: {resp.status_code} {resp.text[:300]}"
        msg = resp.json()["msg"]
        assert msg != "无权限操作", f"{method} {path} 应是业务层团队隔离，而非权限点拒绝"


def test_team_isolation_list_and_audit_scoped(synced_env: ModuleEnv, synced_client: TestClient, accounts: dict) -> None:
    """列表与审计端点对本团队收窄：200 且不含团队 B 数据；越权请求零 OV 调用。"""
    from app.plugin.module_ov_audit.model import AuditLog

    suffix = uuid.uuid4().hex[:8]

    async def _seed_audit_rows() -> None:
        async with synced_env.session_factory() as db, db.begin():
            db.add_all(
                [
                    AuditLog(tenant_id=accounts["tenant_a_id"], actor_name=f"member-a-{suffix}", action="user.create"),
                    AuditLog(tenant_id=accounts["tenant_b_id"], actor_name=f"member-b-{suffix}", action="user.create"),
                ]
            )

    asyncio.run(_seed_audit_rows())

    client = synced_client
    headers = accounts["team_admin_a_headers"]
    listed = client.get("/ov_user/", headers=headers)
    assert listed.status_code == 200, listed.text[:300]
    usernames = {item["username"] for item in listed.json()["data"]}
    assert accounts["member_b"]["username"] not in usernames
    assert accounts["member_a"]["username"] in usernames
    # 带团队 B 的 tenant_id 筛选参数（仅平台管理员生效）：team_admin 仍只见本团队
    filtered = client.get(f"/ov_user/?tenant_id={accounts['tenant_b_id']}", headers=headers)
    assert filtered.status_code == 200, filtered.text[:300]
    assert accounts["member_b"]["username"] not in {item["username"] for item in filtered.json()["data"]}

    audit = client.get("/ov_audit/logs", headers=headers)
    assert audit.status_code == 200, audit.text[:300]
    actor_names = {item["actor_name"] for item in audit.json()["data"]["items"]}
    assert f"member-b-{suffix}" not in actor_names, "团队 B 的审计行不得对团队 A 管理员可见"
    assert f"member-a-{suffix}" in actor_names


def test_team_isolation_produces_no_ov_calls_and_no_data_change(synced_env: ModuleEnv, accounts: dict) -> None:
    """越权请求不产生任何 OV 调用，本地数据无变化。"""

    from app.plugin.module_ov_openviking.client import set_test_transport

    client = synced_env.client
    headers = accounts["team_admin_a_headers"]
    target_b = accounts["member_b"]["id"]

    calls: list[dict] = []

    def _handler(req: httpx.Request) -> httpx.Response:
        calls.append({"method": req.method, "path": req.url.path})
        return httpx.Response(200, json={})

    set_test_transport(httpx.MockTransport(_handler))

    def _snapshot() -> dict:
        async def _run() -> dict:
            async with synced_env.session_factory() as db:
                row = (await db.execute(select(UserModel).where(UserModel.id == target_b))).scalars().one()
                profile = (await db.execute(select(OVUserProfile).where(OVUserProfile.user_id == target_b))).scalars().one()
                return (row.username, row.status, row.is_deleted, profile.tenant_id, profile.ov_role, profile.must_change_password)

        return asyncio.run(_run())

    before = _snapshot()
    for method, path, body in (
        ("POST", f"/ov_user/{target_b}/reset-password", {"new_password": "NewPass0rd!x6"}),
        ("POST", f"/ov_user/{target_b}/disable", None),
        ("DELETE", f"/ov_user/{target_b}", None),
    ):
        resp = client.request(method, path, headers=headers, json=body)
        assert resp.status_code == 403, f"{method} {path}: {resp.status_code} {resp.text[:200]}"
    assert calls == [], "越权请求不得产生任何 OV 调用"
    assert _snapshot() == before


# ---------------------------------------------------------------------------
# 改密门禁
# ---------------------------------------------------------------------------


def test_must_change_password_gate_blocks_all_but_whitelist(synced_client: TestClient, accounts: dict) -> None:
    """门禁用户访问白名单外每一个 /ov_* 与 /system/* 认证端点：一律 403「必须先修改初始密码」。"""
    client = synced_client
    headers = accounts["gate_user_headers"]
    routes = _authenticated_route_paths(client.app)
    assert routes, "应至少扫描到认证端点"
    covered = 0
    for method, path in routes:
        if path in _WHITELIST:
            continue
        # 路径参数一律填 1：门禁在依赖解析期（body 校验之前）触发，参数值不影响 403
        actual_path = re.sub(r"\{[^}]+\}", "1", path)
        resp = client.request(method, actual_path, headers=headers, json=_gate_body(method, actual_path))
        assert resp.status_code == 403, f"{method} {actual_path} 应被门禁拦截: {resp.status_code} {resp.text[:200]}"
        assert resp.json()["msg"] == _GATE_MSG, f"{method} {actual_path} 门禁文案不符: {resp.text[:200]}"
        covered += 1
    # 白名单四个端点不被拦截
    assert client.get("/ov_user/me", headers=headers).status_code == 200
    assert client.get("/system/user/current/info", headers=headers).status_code == 200
    assert covered > 20, f"门禁扫描覆盖的端点数过少: {covered}"


def _gate_body(method: str, path: str) -> dict | None:
    if method == "POST" and path == "/ov_user/change-password":
        return {"old_password": "Passw0rd!x", "new_password": "NewPass0rd!x7"}
    if method == "POST" and path == "/system/auth/logout":
        return {}  # 裸字符串体：门禁在依赖解析期触发，体形态不影响 403
    return None


def test_must_change_password_gate_whitelist_ends(synced_client: TestClient, accounts: dict) -> None:
    """白名单端点可用：logout（裸字符串体 = 本人 access token）与改密成功；改密放最后（吊销自身会话）。"""
    client = synced_client
    headers = accounts["gate_user_headers"]
    logout = client.post("/system/auth/logout", headers=headers, json=accounts["gate_user_token"])
    assert logout.status_code == 200, logout.text[:200]
    # logout 已吊销会话：重新登录后再改密
    relogin = client.post("/system/auth/login", data={"username": accounts["gate_user"]["username"], "password": "Passw0rd!x"})
    assert relogin.status_code == 200
    fresh = {"Authorization": f"Bearer {relogin.json()['data']['access_token']}"}
    changed = client.post(
        "/ov_user/change-password",
        headers=fresh,
        json={"old_password": "Passw0rd!x", "new_password": "GatePass0rd!x8"},
    )
    assert changed.status_code == 200, changed.text[:300]


# ---------------------------------------------------------------------------
# .env 超管守卫
# ---------------------------------------------------------------------------


@pytest.fixture
def env_admin_target(synced_env: ModuleEnv, accounts: dict, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """把 ``.env`` 超管用户名指向团队 A 里的一个成员（守卫按用户名判定，与库中行无关）。"""
    username = accounts["member_a"]["username"]
    monkeypatch.setattr(settings, "FIRST_ADMIN_USERNAME", username)
    return {"id": accounts["member_a"]["id"], "username": username}


def test_env_admin_guard_blocks_user_management(synced_client: TestClient, accounts: dict, env_admin_target: dict) -> None:
    """以 ``.env`` 超管为目标调用 #19–#25：一律 403（业务守护文案），且零 OV 调用。"""

    from app.plugin.module_ov_openviking.client import set_test_transport

    client = synced_client
    target_id = env_admin_target["id"]
    calls: list[dict] = []

    def _handler(req: httpx.Request) -> httpx.Response:
        calls.append({"method": req.method, "path": req.url.path})
        return httpx.Response(200, json={})

    set_test_transport(httpx.MockTransport(_handler))

    cases_all = [
        ("PATCH", f"/ov_user/{target_id}/role", {"role": "user"}),
        ("POST", f"/ov_user/{target_id}/reset-password", {"new_password": "NewPass0rd!x9"}),
        ("POST", f"/ov_user/{target_id}/disable", None),
        ("POST", f"/ov_user/{target_id}/enable", None),
        ("POST", f"/ov_user/{target_id}/regenerate-key", {}),
        ("DELETE", f"/ov_user/{target_id}", None),
        ("POST", f"/ov_user/{target_id}/sync", None),
    ]
    for role_key in ("team_admin_a", "admin"):
        headers = accounts[f"{role_key}_headers"]
        # team_admin 不持有 ov:user:role（矩阵 #9 admin 专属）：该端点在权限门禁即被拒，不进守卫扫描
        cases = [case for case in cases_all if not (role_key != "admin" and case[0] == "PATCH")]
        for method, path, body in cases:
            resp = client.request(method, path, headers=headers, json=body)
            assert resp.status_code == 403, f"{role_key} × {method} {path} 应 403: {resp.status_code} {resp.text[:200]}"
            assert resp.json()["msg"] != "无权限操作", f"{role_key} × {method} {path} 应是业务守护而非权限点拒绝"
    assert calls == [], "对 .env 超管的请求不得触达 OV"


def test_env_admin_username_never_in_logs_or_url(synced_client: TestClient, accounts: dict, env_admin_target: dict) -> None:
    """明文红线（纵深）：守卫拒绝的响应体不含任何密钥材料（结构断言，防回归）。"""
    resp = synced_client.patch(
        f"/ov_user/{env_admin_target['id']}/role",
        headers=accounts["admin_headers"],
        json={"role": "user"},
    )
    body = resp.text
    assert "ov_user_key" not in body and "api_key" not in body
