"""M6.2 ``/ov_user/me`` 与 ``/ov_user/change-password``（对账表 #3 / #4）。

- ``/me`` 仅需登录态，对任何已登录用户返回 200（DEC-054）：无 ``ov_user_profile`` 行的
  合法用户各字段取空值，绝不返回 403 / 404（FA 前端把非 200 当认证失败送回登录页）；
- 改密：旧口令走 M3a 兼容校验（bcrypt 存量可改）、不做强度检查；新口令走 FA 强度规则
  （DEC-026）；``.env`` 超管 403；成功后 ``must_change_password=False`` 且吊销该用户全部
  在线会话（含发起本次请求的那一个，DEC-054）；审计与现网一致（``auth.password.change``）。
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.system.user.model import UserModel
from app.plugin.module_ov_audit.model import AuditLog
from app.utils.password_util import PwdUtil

# M3a 的现网 bcrypt 黄金样本（存量用户改密兼容）
GOLDEN_PASSWORD = "Golden-Pass-123"
GOLDEN_BCRYPT_HASH = "$2b$12$QkHvbkP.vqWPe.M6Pl92gOCQvdjCrbrTPHcaq5ocPHvYpKNJVbthC"


def _login_tokens(test_client: TestClient, username: str, password: str) -> dict:
    resp = test_client.post("/system/auth/login", data={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


# ---------------------------------------------------------------------------
# /me
# ---------------------------------------------------------------------------


async def test_me_provisioned_team_admin_fields(
    test_client: TestClient, db: AsyncSession, make_tenant, make_user, login_headers
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    username = f"me-{uuid.uuid4().hex[:8]}"
    user = await make_user(
        username,
        "Passw0rd!",
        tenant=tenant,
        ov_user_id=username,
        ov_role="admin",
        ov_key="ov-team-key-123456",
        must_change_password=True,
    )
    r = test_client.get("/ov_user/me", headers=login_headers(username, "Passw0rd!"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["code"] == 0 and body["success"] is True
    data = body["data"]
    assert data["id"] == user.id
    assert data["username"] == username
    assert data["role"] == "team_admin"
    assert data["is_active"] is True
    assert data["tenant_id"] == tenant.id
    assert data["account_id"] == tenant.ov_account_id
    assert data["ov_user_id"] == username
    assert data["ov_role"] == "admin"
    assert data["has_ov_key"] is True
    assert data["must_change_password"] is True
    assert data["is_env_admin"] is False


async def test_me_without_profile_returns_200_with_nulls(
    test_client: TestClient, make_user, login_headers
) -> None:  # noqa: ANN001
    """DEC-054：无 ov_user_profile 行的合法用户（如系统用户页建的账号）也必须 200。"""
    username = f"plain-{uuid.uuid4().hex[:8]}"
    await make_user(username, "Passw0rd!")
    r = test_client.get("/ov_user/me", headers=login_headers(username, "Passw0rd!"))
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["tenant_id"] is None
    assert data["account_id"] is None
    assert data["ov_user_id"] is None
    assert data["ov_role"] is None
    assert data["key_synced_at"] is None
    assert data["role"] == "user"
    assert data["has_ov_key"] is False
    assert data["must_change_password"] is False


async def test_me_unprovisioned_profile_row_returns_nulls(
    test_client: TestClient, make_user, login_headers
) -> None:  # noqa: ANN001
    """两段式开通前的档案行（tenant/ov 字段全空）与无档案行同口径。"""
    username = f"unprov-{uuid.uuid4().hex[:8]}"
    await make_user(username, "Passw0rd!", must_change_password=True)
    r = test_client.get("/ov_user/me", headers=login_headers(username, "Passw0rd!"))
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["tenant_id"] is None and data["ov_user_id"] is None and data["ov_role"] is None
    assert data["role"] == "user" and data["has_ov_key"] is False
    assert data["must_change_password"] is True


async def test_me_anonymous_rejected(test_client: TestClient) -> None:
    assert test_client.get("/ov_user/me").status_code == 401


async def test_me_never_leaks_key_material(
    test_client: TestClient, make_tenant, make_user, login_headers
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    username = f"keyed-{uuid.uuid4().hex[:8]}"
    await make_user(username, "Passw0rd!", tenant=tenant, ov_user_id=username, ov_role="user", ov_key="ov-secret-key-99")
    r = test_client.get("/ov_user/me", headers=login_headers(username, "Passw0rd!"))
    assert r.status_code == 200
    text = r.text
    assert "ov-secret-key-99" not in text
    assert "ov_user_key_encrypted" not in text
    assert "key_synced_at" in text  # 布尔位与时间戳仍在
    assert r.json()["data"]["has_ov_key"] is True


async def test_me_superuser_role_admin_and_env_flag(
    test_client: TestClient, auth_headers: dict[str, str], env_admin_username: str, make_user
) -> None:  # noqa: ANN001
    """超管派生 role=admin；``.env`` 超管标记按用户名判定（is_env_admin）。"""
    r = test_client.get("/ov_user/me", headers=auth_headers)
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["role"] == "admin"
    assert data["is_env_admin"] is False  # 根 conftest 未配置 FIRST_ADMIN_USERNAME

    await make_user(env_admin_username, "EnvAdmin#123", is_superuser=True)
    r2 = test_client.get(
        "/ov_user/me", headers=_bearer(_login_tokens(test_client, env_admin_username, "EnvAdmin#123")["access_token"])
    )
    assert r2.status_code == 200
    assert r2.json()["data"]["is_env_admin"] is True


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# change-password
# ---------------------------------------------------------------------------


async def test_change_password_happy_flow_and_must_change_unlock(
    test_client: TestClient, db: AsyncSession, make_user
) -> None:  # noqa: ANN001
    username = f"cp-{uuid.uuid4().hex[:8]}"
    await make_user(username, "OldPass#123", must_change_password=True)
    tokens = _login_tokens(test_client, username, "OldPass#123")
    assert test_client.get("/ov_user/me", headers=_bearer(tokens["access_token"])).json()["data"]["must_change_password"] is True

    r = test_client.post(
        "/ov_user/change-password",
        json={"old_password": "OldPass#123", "new_password": "NewPass#456"},
        headers=_bearer(tokens["access_token"]),
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["code"] == 0 and body["success"] is True and body["data"] is None

    # 新口令可登录、must_change_password 解除
    fresh = _login_tokens(test_client, username, "NewPass#456")
    me = test_client.get("/ov_user/me", headers=_bearer(fresh["access_token"]))
    assert me.status_code == 200
    assert me.json()["data"]["must_change_password"] is False

    row = (await db.scalars(select(UserModel).where(UserModel.username == username))).one()
    assert await PwdUtil.averify_password("OldPass#123", row.password) is False
    assert await PwdUtil.averify_password("NewPass#456", row.password) is True


async def test_change_password_old_wrong_400(
    test_client: TestClient, make_user, login_headers
) -> None:  # noqa: ANN001
    username = f"cpw-{uuid.uuid4().hex[:8]}"
    await make_user(username, "Right#12345")
    r = test_client.post(
        "/ov_user/change-password",
        json={"old_password": "Wrong#12345", "new_password": "NewPass#456"},
        headers=login_headers(username, "Right#12345"),
    )
    assert r.status_code == 400
    body = r.json()
    assert body["success"] is False and body["msg"] == "旧密码不正确"


async def test_change_password_same_rejected_400(
    test_client: TestClient, make_user, login_headers
) -> None:  # noqa: ANN001
    username = f"cps-{uuid.uuid4().hex[:8]}"
    await make_user(username, "Same#12345")
    r = test_client.post(
        "/ov_user/change-password",
        json={"old_password": "Same#12345", "new_password": "Same#12345"},
        headers=login_headers(username, "Same#12345"),
    )
    assert r.status_code == 400
    assert r.json()["msg"] == "新密码不能与旧密码相同"


async def test_change_password_weak_new_password_400(
    test_client: TestClient, make_user, login_headers
) -> None:  # noqa: ANN001
    """新口令走 FA 强度规则（字母/数字/符号至少两类，DEC-026）；旧口令不做强度检查。"""
    username = f"cpk-{uuid.uuid4().hex[:8]}"
    await make_user(username, "weakold")  # 旧口令弱（存量）：仍可过校验
    r = test_client.post(
        "/ov_user/change-password",
        json={"old_password": "weakold", "new_password": "12345678"},
        headers=login_headers(username, "weakold"),
    )
    assert r.status_code == 400
    assert r.json()["msg"] == "密码需包含字母、数字、符号中的至少两类"


async def test_change_password_env_admin_403(
    test_client: TestClient, env_admin_username: str, make_user
) -> None:  # noqa: ANN001
    await make_user(env_admin_username, "EnvAdmin#123", is_superuser=True)
    headers = _bearer(_login_tokens(test_client, env_admin_username, "EnvAdmin#123")["access_token"])
    r = test_client.post(
        "/ov_user/change-password",
        json={"old_password": "EnvAdmin#123", "new_password": "NewPass#456"},
        headers=headers,
    )
    assert r.status_code == 403
    assert r.json()["msg"] == "超管账号密码仅可通过 .env 配置修改，重启服务后生效"


async def test_change_password_bcrypt_legacy_user(
    test_client: TestClient, db: AsyncSession, make_user
) -> None:  # noqa: ANN001
    """M3a 黄金样本：存量 bcrypt 口令用户可改密，改密后哈希升级为 pbkdf2。"""
    username = f"bcp-{uuid.uuid4().hex[:8]}"
    user = await make_user(username, "Placeholder#1")
    user.password = GOLDEN_BCRYPT_HASH
    await db.commit()
    assert await PwdUtil.averify_password(GOLDEN_PASSWORD, user.password) is True

    headers = _bearer(_login_tokens(test_client, username, GOLDEN_PASSWORD)["access_token"])
    r = test_client.post(
        "/ov_user/change-password",
        json={"old_password": GOLDEN_PASSWORD, "new_password": "BrandNew#789"},
        headers=headers,
    )
    assert r.status_code == 200, r.text

    await db.refresh(user)
    assert user.password.startswith("$pbkdf2-sha256$")
    assert await PwdUtil.averify_password("BrandNew#789", user.password) is True
    assert await PwdUtil.averify_password(GOLDEN_PASSWORD, user.password) is False


async def test_change_password_revokes_all_sessions_including_current(
    test_client: TestClient, make_user
) -> None:  # noqa: ANN001
    """DEC-054：改密成功后该用户全部在线会话（含当前）失效——访问令牌与刷新令牌都作废。"""
    username = f"rev-{uuid.uuid4().hex[:8]}"
    await make_user(username, "OldPass#123")
    tokens = _login_tokens(test_client, username, "OldPass#123")
    assert test_client.get("/ov_user/me", headers=_bearer(tokens["access_token"])).status_code == 200

    r = test_client.post(
        "/ov_user/change-password",
        json={"old_password": "OldPass#123", "new_password": "NewPass#456"},
        headers=_bearer(tokens["access_token"]),
    )
    assert r.status_code == 200

    # 当前访问令牌已死（含发起本次请求的那一个）
    assert test_client.get("/ov_user/me", headers=_bearer(tokens["access_token"])).status_code == 401
    # 改密前签发的刷新令牌同样失效
    refresh = test_client.post("/system/auth/token/refresh", json=tokens["refresh_token"])
    assert refresh.status_code != 200, refresh.text


async def test_change_password_requires_login(test_client: TestClient) -> None:
    r = test_client.post("/ov_user/change-password", json={"old_password": "a", "new_password": "b"})
    assert r.status_code == 401


async def test_change_password_audits_without_secrets(
    test_client: TestClient, db: AsyncSession, make_user
) -> None:  # noqa: ANN001
    """审计行为与现网一致（auth.password.change）；审计不留口令。"""
    username = f"cpa-{uuid.uuid4().hex[:8]}"
    user = await make_user(username, "OldPass#123")
    headers = _bearer(_login_tokens(test_client, username, "OldPass#123")["access_token"])
    r = test_client.post(
        "/ov_user/change-password",
        json={"old_password": "OldPass#123", "new_password": "NewPass#456"},
        headers=headers,
    )
    assert r.status_code == 200
    rows = (
        (await db.execute(select(AuditLog).where(AuditLog.action == "auth.password.change"))).scalars().all()
    )
    mine = [row for row in rows if row.actor_user_id == user.id]
    assert len(mine) == 1
    assert mine[0].detail_json is None or "OldPass#123" not in mine[0].detail_json
    assert "OldPass#123" not in (mine[0].detail_json or "")
