"""M6.3 端到端移植：建团队 → 建用户 → 登录改密 → 启停 → 销户 → 删团队；RBAC 矩阵；OV 调用序列。

对现网 ``tests/test_e2e_provisioning.py`` 的适配：

- 凭证域步骤（GET /ov_credential、POST /ov_credential/regenerate）归 M7，本文件用
  ``/ov_user/me`` 的 ``must_change_password`` 位验证改密门禁闭环；
- 改密成功后吊销全部会话（DEC-054，现网无状态 JWT 做不到）：改密后旧令牌 401、需重新登录；
- 停用后旧令牌同样失效（现网断言「同一 JWT 恢复可用」改为「重新登录成功」）；
- team_admin 的 API 级断言：M9 播种前权限点门禁先行一律 403（服务层矩阵见
  ``test_user_service.py``）。
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.system.user.model import UserModel

STRONG = "Passw0rd!"


def _u(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _account_id() -> str:
    return f"acme-{uuid.uuid4().hex[:10]}"


def _login(test_client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = test_client.post("/system/auth/login", data={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['data']['access_token']}"}


async def test_full_provisioning_lifecycle(
    test_client: TestClient, db: AsyncSession, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    account = _account_id()
    boss_login = _u("bosslogin")
    ov_calls["responses"].extend(
        [
            (200, {"account_id": account, "admin_key": "boss-key-12345678"}),  # create account
            (200, {"user_id": "carol"}),  # register（不带 key）
            (200, {"key": "carol-key-12345678"}),  # issue key
        ]
    )
    r_tenant = test_client.post(
        "/ov_tenant",
        json={"account_id": account, "admin_user_id": "boss", "admin_username": boss_login, "admin_password": "Boss#12345"},
        headers=auth_headers,
    )
    assert r_tenant.status_code == 201, r_tenant.text
    tenant_id = r_tenant.json()["data"]["id"]

    carol = _u("carol")
    r_user = test_client.post(
        "/ov_user", json={"username": carol, "password": "Carol#1234", "tenant_id": tenant_id}, headers=auth_headers
    )
    assert r_user.status_code == 201, r_user.text
    carol_id = r_user.json()["data"]["id"]

    # carol 用初始密码登录；首登强制改密门禁——/me 可见 must_change_password
    carol_headers = _login(test_client, carol, "Carol#1234")
    me = test_client.get("/ov_user/me", headers=carol_headers)
    assert me.status_code == 200
    assert me.json()["data"]["must_change_password"] is True
    assert me.json()["data"]["has_ov_key"] is True

    # 改密成功 → 全部会话吊销（DEC-054）→ 重新登录后门禁解除
    changed = test_client.post(
        "/ov_user/change-password",
        json={"old_password": "Carol#1234", "new_password": "Carol#abcde"},
        headers=carol_headers,
    )
    assert changed.status_code == 200, changed.text
    assert test_client.get("/ov_user/me", headers=carol_headers).status_code == 401  # 改密前的令牌已死
    carol_headers = _login(test_client, carol, "Carol#abcde")
    me = test_client.get("/ov_user/me", headers=carol_headers)
    assert me.json()["data"]["must_change_password"] is False

    # 停用 → 持旧令牌下一请求立即 401；启用 → 重新登录成功
    assert test_client.post(f"/ov_user/{carol_id}/disable", headers=auth_headers).status_code == 200
    assert test_client.get("/ov_user/me", headers=carol_headers).status_code == 401
    assert test_client.post(f"/ov_user/{carol_id}/enable", headers=auth_headers).status_code == 200
    assert test_client.post("/system/auth/login", data={"username": carol, "password": "Carol#abcde"}).status_code == 200

    # 销户（普通成员）→ 删团队（OV 账户整体回收，本地级联）
    ov_calls["responses"].append((200, {}))  # delete user
    assert test_client.delete(f"/ov_user/{carol_id}", headers=auth_headers).status_code == 200
    ov_calls["responses"].append((200, {}))  # delete account
    assert test_client.request("DELETE", f"/ov_tenant/{tenant_id}", json={"confirm": True}, headers=auth_headers).status_code == 200

    # 全部 OV 调用均为 root key 管理面，零数据面
    assert ov_calls["calls"], "必须有 OV 调用"
    for c in ov_calls["calls"]:
        assert c["path"].startswith("/api/v1/admin/"), c["path"]
        assert c["authorization"] == "Bearer ov-user-test-root-key"
    # 调用序列：accounts(POST) → users(POST) → key(POST) → users/{id}(DELETE) → accounts/{id}(DELETE)
    assert [c["path"] for c in ov_calls["calls"]] == [
        "/api/v1/admin/accounts",
        f"/api/v1/admin/accounts/{account}/users",
        f"/api/v1/admin/accounts/{account}/users/{carol}/key",
        f"/api/v1/admin/accounts/{account}/users/{carol}",
        f"/api/v1/admin/accounts/{account}",
    ]


async def test_rbac_matrix_across_management_endpoints(
    test_client: TestClient, make_tenant, make_user, login_headers
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    user_name = _u("alice")
    await make_user(user_name, STRONG, tenant=tenant, ov_user_id=user_name, ov_role="user")
    user_headers = login_headers(user_name, STRONG)

    # user 对全部管理端点 403（M9 前权限点门禁先行，不触达 OV）
    assert test_client.get("/ov_tenant", headers=user_headers).status_code == 403
    assert test_client.get("/ov_user", headers=user_headers).status_code == 403
    assert (
        test_client.post(
            "/ov_user", json={"username": _u("z"), "password": "Xxxx#12345", "tenant_id": tenant.id}, headers=user_headers
        ).status_code
        == 403
    )

    # team_admin：M9 播种前权限点门禁先行一律 403（服务层矩阵见 test_user_service.py）
    ta_name = _u("boss")
    await make_user(ta_name, STRONG, tenant=tenant, ov_user_id=ta_name, ov_role="admin")
    ta_headers = login_headers(ta_name, STRONG)
    assert test_client.get("/ov_tenant", headers=ta_headers).status_code == 403


async def test_lifecycle_leaves_no_residue(
    test_client: TestClient, db: AsyncSession, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    """销户后 sys_user 行物理删除、同名可重建（DEC-034）。"""
    name = _u("dave")
    ov_calls["responses"].append((200, {}))  # delete user（未开通用户不触 OV；此响应仅为兜底）
    r0 = test_client.post("/ov_user", json={"username": name, "password": "Dave#12345"}, headers=auth_headers)
    assert r0.status_code == 201
    uid = r0.json()["data"]["id"]
    assert test_client.delete(f"/ov_user/{uid}", headers=auth_headers).status_code == 200
    assert (await db.scalars(UserModel.__table__.select().where(UserModel.username == name))).all() == []
    # 同名可重建（未开通路径，不触 OV）
    r1 = test_client.post("/ov_user", json={"username": name, "password": "Dave#12345"}, headers=auth_headers)
    assert r1.status_code == 201
