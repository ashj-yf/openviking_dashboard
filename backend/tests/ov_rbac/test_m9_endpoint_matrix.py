"""M9.4-3 端点权限矩阵：路由依赖树里的 AuthPermission 与端点矩阵逐条一致 + HTTP 级三角色矩阵。

- 路由层：遍历 ``create_app()`` 的路由表，从每个 ``ov_*`` 路由的依赖树里取出
  ``AuthPermission`` 实例逐条对账；出现任何不在 19 个标识内的 ``ov:`` 权限点即失败。
- HTTP 层：对每个 ``(角色, 操作)`` 组合发最小合法请求——「禁止」断言 403 且
  ``msg == "无权限操作"``；「允许」断言响应不是权限点拒绝（状态码由业务校验决定，
  OV 调用命中测试传输层或被输入校验拦下）。

写操作一律打在一次性靶子（独立成员 / 独立团队）上，避免矩阵自身的数据变更污染后续
组合（重置密码置位门禁、停用吊销会话、删除级联等）。
"""

import asyncio
import uuid
from typing import Any

import httpx
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.dependencies import AuthPermission
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.plugin.module_ov_tenant.model import Tenant
from app.plugin.module_ov_user.model import OVUserProfile
from app.plugin.ov_rbac import ALL_PERMISSIONS, ENDPOINT_PERMISSION_MATRIX
from app.utils.password_util import PwdUtil
from tests.ov_rbac.conftest import ModuleEnv

#: 对账表 3.2 矩阵的「允许」集合（独立硬编码对照，勿从实现导入）
_TEAM_ADMIN_ALLOWED = {
    "ov:user:query",
    "ov:user:create",
    "ov:user:reset_password",
    "ov:user:status",
    "ov:user:regenerate_key",
    "ov:user:delete",
    "ov:credential:view",
    "ov:audit:query",
    "ov:overview:summary",
    "ov:browse:view",
}
_USER_ALLOWED = {"ov:credential:view", "ov:browse:view"}

#: M10/M11 完成后对账表内全部操作已实现（tenant 6 + user 12 + credential 4 + audit 2 + overview 3 + browse 15 = 42）
IMPLEMENTED_OPERATIONS = frozenset(
    (method, path)
    for method, path, _permission in ENDPOINT_PERMISSION_MATRIX
    if path.startswith(("/ov_tenant", "/ov_user", "/ov_credential", "/ov_audit", "/ov_overview", "/ov_browse"))
)

#: M10/M11 已全部交付：待补清单清空。未来新增 ov_* 操作须在此登记，交付后并入 IMPLEMENTED。
PENDING_OPERATIONS: frozenset = frozenset()


def _collect_auth_permissions(node: Any) -> list[AuthPermission]:
    """从路由依赖树（含子依赖）收集 AuthPermission 实例。"""
    found: list[AuthPermission] = []
    if isinstance(node.call, AuthPermission):
        found.append(node.call)
    for sub in node.dependencies:
        found.extend(_collect_auth_permissions(sub))
    return found


def _route_map(app: Any) -> dict[tuple[str, str], APIRoute]:
    """(METHOD, 全路径) → 路由（沿 _IncludedRouter 惰性树递归展开，只取 APIRoute）。"""
    from tests.ov_rbac.conftest import iter_api_routes

    result: dict[tuple[str, str], APIRoute] = {}
    for path, route in iter_api_routes(app.routes):
        for method in route.methods:
            result[(method, path)] = route
    return result


def test_route_table_matches_endpoint_matrix(synced_client: TestClient) -> None:
    """路由表逐条对账：42 个已实现操作必须存在且 AuthPermission 与矩阵一致；待补操作存在则必须一致。"""
    routes = _route_map(synced_client.app)
    for method, path, permission in ENDPOINT_PERMISSION_MATRIX:
        route = routes.get((method, path))
        if (method, path) in PENDING_OPERATIONS and route is None:
            continue  # 待补清单已清空（M10/M11 全部交付）；若未来 PENDING 登记新操作，缺席可接受（断言同下）
        assert route is not None, f"{method} {path} 应已注册"
        gates = _collect_auth_permissions(route.dependant)
        if permission is None:
            assert not gates, f"{method} {path} 仅需登录态，不应绑定权限点门禁: {gates}"
        else:
            assert len(gates) == 1, f"{method} {path} 应绑定且仅绑定一个权限点门禁: {gates}"
            assert list(gates[0].permissions) == [permission], f"{method} {path} 权限点不符"


def test_no_unregistered_ov_permissions(synced_client: TestClient) -> None:
    """任何 ov_* 路由绑定的权限点都必须在 19 个标识内且与矩阵一致。"""
    for (method, path), route in _route_map(synced_client.app).items():
        if not path.startswith("/ov_"):
            continue
        for gate in _collect_auth_permissions(route.dependant):
            for permission in gate.permissions:
                assert permission in ALL_PERMISSIONS, f"{method} {path} 出现对账表之外的权限点 {permission}"
                matrix_permissions = {p for m, q, p in ENDPOINT_PERMISSION_MATRIX if (m, q) == (method, path)}
                assert permission in matrix_permissions, f"{method} {path} 绑定了矩阵之外的权限点 {permission}"


def test_implemented_operations_present(synced_client: TestClient) -> None:
    """M10/M11 完成后：tenant 6、user 12、credential 4、audit 2、overview 3、browse 15 共 42 个操作必须出现在路由表里。"""
    routes = _route_map(synced_client.app)
    missing = [(method, path) for method, path in IMPLEMENTED_OPERATIONS if (method, path) not in routes]
    assert not missing, f"已实现操作在路由表缺失: {missing}"
    assert len(IMPLEMENTED_OPERATIONS) == 42


def test_pending_operations_documented() -> None:
    """待补清单已清空：对账表内全部 ov_* 操作随 M10（browse 15）/M11（overview 3）交付并升级为必须存在。

    未来新增 ov_* 操作先在 PENDING_OPERATIONS 登记，交付时并入 IMPLEMENTED_OPERATIONS 并更新本断言。
    """
    assert len(PENDING_OPERATIONS) == 0


# ---------------------------------------------------------------------------
# HTTP 级三角色矩阵
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def matrix_targets(synced_env: ModuleEnv, accounts: dict) -> dict[str, dict]:
    """一次性靶子：两个目标团队、每角色一个目标成员、每角色一个改密用副本账号。"""
    suffix = uuid.uuid4().hex[:8]

    async def _make() -> dict[str, dict]:
        async with synced_env.session_factory() as db, db.begin():
            tenant_del = Tenant(ov_account_id=f"acme-del-{suffix}", admin_user_id="boss-del", display_name="删除靶子")
            tenant_sync = Tenant(ov_account_id=f"acme-sync-{suffix}", admin_user_id="boss-sync", display_name="同步靶子")
            # dash 账号独立成团：tenant_del 会被矩阵的删除团队组合级联清理本地用户
            tenant_dash = Tenant(ov_account_id=f"acme-dash-{suffix}", admin_user_id="boss-dash", display_name="改密靶子")
            db.add_all([tenant_del, tenant_sync, tenant_dash])
            await db.flush()
            role_rows = (await db.execute(select(RoleModel.code, RoleModel.id))).all()
            role_map = dict(role_rows)

            async def _member(username: str, tenant, role_code: str) -> UserModel:
                user = UserModel(
                    username=username,
                    password=await PwdUtil.ahash_password("Passw0rd!x"),
                    name=username,
                    is_superuser=False,
                    status=0,
                )
                db.add(user)
                await db.flush()
                db.add(OVUserProfile(user_id=user.id, tenant_id=tenant.id, ov_user_id=username, ov_role="user"))
                db.add(UserRolesModel(user_id=user.id, role_id=role_map[role_code]))
                return user

            admin_target = await _member(f"adm-target-{suffix}", tenant_del, "ov_user")
            ta_target = await _member(f"ta-target-{suffix}", tenant_del, "ov_user")
            # 改密组合的靶子账号（改密吊销自身全部会话，与矩阵主链路隔离；登录头惰性获取）
            dash_admin = await _member(f"dash-admin-{suffix}", tenant_dash, "ov_user")
            dash_ta = await _member(f"dash-ta-{suffix}", tenant_dash, "ov_team_admin")
            dash_user = await _member(f"dash-user-{suffix}", tenant_dash, "ov_user")

        return {
            "tenant_del_id": tenant_del.id,
            "tenant_sync_id": tenant_sync.id,
            "admin_target": {"id": admin_target.id, "username": admin_target.username},
            "ta_target": {"id": ta_target.id, "username": ta_target.username},
            "dash": {
                "admin": {"username": dash_admin.username},
                "team_admin": {"username": dash_ta.username},
                "user": {"username": dash_user.username},
            },
        }

    info = asyncio.run(_make())
    client = synced_env.client

    def _login(username: str) -> dict[str, str]:
        resp = client.post("/system/auth/login", data={"username": username, "password": "Passw0rd!x"})
        assert resp.status_code == 200, f"登录失败 {username}: {resp.text}"
        return {"Authorization": f"Bearer {resp.json()['data']['access_token']}"}

    info["admin_target_headers"] = _login(info["admin_target"]["username"])
    info["ta_target_headers"] = _login(info["ta_target"]["username"])
    return info


def _allowed(permission: str | None, role: str) -> bool:
    """矩阵判定：与对账表 3.2 逐条转写（独立硬编码，勿导入实现的常量）。"""
    if permission is None:
        return True
    if role == "admin":
        return True
    if role == "team_admin":
        return permission in _TEAM_ADMIN_ALLOWED
    return permission in _USER_ALLOWED


def _is_permission_rejected(resp: httpx.Response) -> bool:
    """权限点拒绝的判别：HTTP 403 且 msg 为「无权限操作」（业务层 403 的 msg 不同）。"""
    if resp.status_code != 403:
        return False
    try:
        return resp.json().get("msg") == "无权限操作"
    except Exception:  # noqa: BLE001 - 非 JSON 响应不算权限点拒绝
        return False


def test_http_three_role_matrix(
    synced_client: TestClient, accounts: dict, matrix_targets: dict
) -> None:
    """25 个带权限点的已实现操作 × 三角色，逐组合发最小合法请求。"""
    client = synced_client
    headers_by_role = {
        "admin": accounts["admin_headers"],
        "team_admin": accounts["team_admin_a_headers"],
        "user": accounts["member_a_headers"],
    }

    for method, path, permission in ENDPOINT_PERMISSION_MATRIX:
        if (method, path) not in IMPLEMENTED_OPERATIONS:
            continue
        if path in ("/ov_user/me", "/ov_user/change-password"):
            continue  # 仅登录态的两个自助端点单独用例覆盖
        for role, headers in headers_by_role.items():
            route_path, body = _resolve_request(method, path, role, accounts, matrix_targets)
            resp = client.request(method, route_path, headers=headers, json=body)
            if _allowed(permission, role):
                assert not _is_permission_rejected(resp), (
                    f"{role} × {method} {route_path} 矩阵允许，却得到权限点拒绝: {resp.status_code} {resp.text[:300]}"
                )
            else:
                assert resp.status_code == 403, f"{role} × {method} {route_path} 应 403: {resp.status_code} {resp.text[:300]}"
                assert resp.json()["msg"] == "无权限操作", f"{role} × {method} {route_path} 应为权限点文案: {resp.text[:300]}"


def _resolve_request(method: str, path: str, role: str, accounts: dict, targets: dict) -> tuple[str, dict[str, Any] | None]:
    """把矩阵路径落到一次性靶子上，并给出该组合的最小合法体。"""
    if path.startswith("/ov_overview"):
        # GET 只读端点：{component} 填白名单内的合法值；越权组合在权限门禁即被拦，路径值不影响 403
        return path.replace("{component}", "queue"), None
    if path.startswith("/ov_browse"):
        # M10：15 个 browse 操作的最小合法请求（允许组合的响应码由业务校验决定，
        # 三角色均不带 key / admin 无 OV 身份 → 409/353 业务错误都算「非权限点拒绝」）
        if method == "POST":
            body = {"query": "q"} if path.endswith("/find") else {"pattern": "p", "uri": "viking://user/x"}
            return path, body
        if "{skill_name}" in path:
            return path.replace("{skill_name}", "demo"), None
        if "{session_id}" in path:
            return path.replace("{session_id}", "sess-1"), None
        if "/fs/" in path or "/content/" in path:
            return f"{path}?uri=viking://user/x", None
        return path, None
    if path.startswith("/ov_tenant"):
        if path == "/ov_tenant/":
            return path, {} if method == "POST" else None
        tenant_id = targets["tenant_sync_id"] if path.endswith("/sync") else targets["tenant_del_id"]
        route_path = path.replace("{tenant_id}", str(tenant_id))
        body = {"confirm": True} if method == "DELETE" else ({} if method == "PATCH" else None)
        return route_path, body
    user_id = target_by_role_value(role, targets, accounts)
    route_path = path.replace("{user_id}", str(user_id))
    body = _user_op_body(method, path, user_id, role)
    return route_path, body


def target_by_role_value(role: str, targets: dict, accounts: dict) -> int:
    return targets["admin_target"]["id"] if role == "admin" else targets["ta_target"]["id"] if role == "team_admin" else accounts["member_a"]["id"]


def _user_op_body(method: str, path: str, user_id: int, role: str) -> dict[str, Any] | None:
    if method != "POST" and method != "PATCH":
        return None
    if path == "/ov_user/":
        return {}  # 允许组合走 422 输入校验；建用户链路由 M6 用例覆盖
    if path.endswith("/provision"):
        return {"tenant_id": 999999}  # 目标团队不存在 → 业务 404（admin）；其余角色权限点已拦
    if path.endswith("/role"):
        return {"role": "user"}
    if path.endswith("/reset-password"):
        return {"new_password": "NewPass0rd!x4"}
    if path.endswith("/regenerate-key"):
        return {}
    return None


def test_team_admin_role_endpoint_is_admin_only(synced_client: TestClient, accounts: dict) -> None:
    """M6 评审转交：播种后 team_admin 调 PATCH /ov_user/{id}/role 被权限门禁 403（矩阵 #9 admin 专属）。"""
    target_id = accounts["member_a"]["id"]
    resp = synced_client.patch(f"/ov_user/{target_id}/role", headers=accounts["team_admin_a_headers"], json={"role": "user"})
    assert resp.status_code == 403
    assert resp.json()["msg"] == "无权限操作", "必须是权限点门禁文案，而非业务层守护"


def test_login_only_endpoints_open_to_all_roles(synced_client: TestClient, accounts: dict, matrix_targets: dict) -> None:
    """``/ov_user/me`` 与 ``/ov_user/change-password`` 对三个角色都是 200（仅需登录态）。

    改密吊销自身全部会话，因此改密组合用矩阵模块新建的靶子账号在用例内惰性登录执行，
    不影响本模块其他用例的会话。
    """
    client = synced_client
    for key in ("admin_headers", "team_admin_a_headers", "member_a_headers"):
        me = client.get("/ov_user/me", headers=accounts[key])
        assert me.status_code == 200, f"{key} × /ov_user/me: {me.text[:200]}"

    new_password = f"Changed!{uuid.uuid4().hex[:6]}A1"
    for role in ("admin", "team_admin", "user"):
        dash = matrix_targets["dash"][role]
        headers = _login_dash(client, dash["username"])
        changed = client.post(
            "/ov_user/change-password",
            headers=headers,
            json={"old_password": "Passw0rd!x", "new_password": new_password},
        )
        assert changed.status_code == 200, f"{role} × /ov_user/change-password: {changed.text[:300]}"


def _login_dash(client: TestClient, username: str) -> dict[str, str]:
    resp = client.post("/system/auth/login", data={"username": username, "password": "Passw0rd!x"})
    assert resp.status_code == 200, f"登录失败 {username}: {resp.text}"
    return {"Authorization": f"Bearer {resp.json()['data']['access_token']}"}
