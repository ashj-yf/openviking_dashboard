"""M6.3 API 层：用户管理 10 操作（对账表 #16–#25）状态码与信封、OV 透传、守卫与级联。

M9 播种前非超管在 FA 权限点门禁一律 403（超管不受限），所以 API 层的 happy path 全部走
超管会话；team_admin / user 的矩阵行为在 ``test_user_service.py`` 服务层覆盖。现网 204 写
接口统一改为 HTTP 200 + ``ResponseSchema[None]``，创建保持 201（C2）。
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ov_crypto import decrypt_secret
from app.modules.system.user.model import UserModel
from app.plugin.module_ov_audit.model import AuditLog
from app.plugin.module_ov_user.model import KeyRecord, OVUserProfile
from app.utils.password_util import PwdUtil

STRONG = "Passw0rd!"


def _u(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


async def _user_by_name(db: AsyncSession, username: str) -> UserModel:
    return (await db.scalars(select(UserModel).where(UserModel.username == username))).one()


async def _profile_of(db: AsyncSession, user_id: int) -> OVUserProfile:
    return (await db.scalars(select(OVUserProfile).where(OVUserProfile.user_id == user_id))).one()


# ---------------------------------------------------------------------------
# 建用户（POST /ov_user/，201）
# ---------------------------------------------------------------------------


async def test_create_user_api_full_flow_and_no_key_in_response(
    test_client: TestClient, db: AsyncSession, make_tenant, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("carol")
    ov_calls["responses"].extend([(200, {"user_id": name}), (200, {"key": "user-key-1234567890"})])
    r = test_client.post("/ov_user", json={"username": name, "password": "Carol#1234", "tenant_id": tenant.id}, headers=auth_headers)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["code"] == 0 and body["success"] is True and body["status_code"] == 201
    data = body["data"]
    assert data["username"] == name
    assert data["tenant_id"] == tenant.id
    assert data["account_id"] == tenant.ov_account_id
    assert data["ov_role"] == "user"
    assert data["role"] == "user"
    assert data["must_change_password"] is True
    assert data["is_active"] is True
    assert data["key_state"] == "current"
    assert "user-key-1234567890" not in r.text
    assert "ov_user_key_encrypted" not in r.text
    assert ov_calls["calls"][0]["path"] == f"/api/v1/admin/accounts/{tenant.ov_account_id}/users"
    assert ov_calls["calls"][1]["path"].endswith(f"/users/{name}/key")
    assert all(c["authorization"] == "Bearer ov-user-test-root-key" for c in ov_calls["calls"])


async def test_create_user_api_unprovisioned_local(
    test_client: TestClient, db: AsyncSession, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    name = _u("dave")
    r = test_client.post("/ov_user", json={"username": name, "password": "Dave#12345"}, headers=auth_headers)
    assert r.status_code == 201, r.text
    data = r.json()["data"]
    assert data["tenant_id"] is None
    assert data["ov_user_id"] is None
    assert data["role"] == "user"
    assert data["is_active"] is True
    assert data["key_state"] == "pending"
    row = await _user_by_name(db, name)
    assert row.password  # 可登录
    profile = await _profile_of(db, row.id)
    assert profile.ov_user_key_encrypted is None
    assert profile.must_change_password is True
    logs = (
        await db.scalars(select(AuditLog).where(AuditLog.action == "user.create").order_by(AuditLog.id))
    ).all()
    assert '"unprovisioned"' in (logs[-1].detail_json or "")
    assert ov_calls["calls"] == []  # 全程不触 OV


async def test_create_user_api_team_admin_role_without_tenant_400(
    test_client: TestClient, db: AsyncSession, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    r = test_client.post("/ov_user", json={"username": _u("dave"), "password": "Dave#12345", "role": "team_admin"}, headers=auth_headers)
    assert r.status_code == 400
    assert r.json()["msg"] == "未选择团队时角色只能为普通用户"
    assert ov_calls["calls"] == []


async def test_create_user_api_env_admin_username_400(
    test_client: TestClient, auth_headers: dict[str, str], env_admin_username: str
) -> None:  # noqa: ANN001
    r = test_client.post("/ov_user", json={"username": env_admin_username, "password": "Xxxx#12345"}, headers=auth_headers)
    assert r.status_code == 400
    assert "超管" in r.json()["msg"]


async def test_create_user_api_weak_password_400(
    test_client: TestClient, make_tenant, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    r = test_client.post(
        "/ov_user",
        json={"username": _u("weak"), "password": "12345678", "tenant_id": tenant.id},
        headers=auth_headers,
    )
    assert r.status_code == 400
    assert r.json()["msg"] == "密码需包含字母、数字、符号中的至少两类"
    assert ov_calls["calls"] == []  # 强度拦截先于 OV


async def test_create_user_api_duplicate_username_409(
    test_client: TestClient, make_tenant, make_user, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("carol")
    await make_user(name, "Carol#1234")
    r = test_client.post("/ov_user", json={"username": name, "password": "Carol#1234", "tenant_id": tenant.id}, headers=auth_headers)
    assert r.status_code == 409
    assert r.json()["msg"] == "登录名已存在"
    assert ov_calls["calls"] == []


# ---------------------------------------------------------------------------
# 列表（GET /ov_user/）
# ---------------------------------------------------------------------------


async def test_list_users_api_shape_and_tenant_filter(
    test_client: TestClient, make_tenant, make_user, auth_headers: dict[str, str]
) -> None:  # noqa: ANN001
    t1 = await make_tenant()
    t2 = await make_tenant()
    marker = uuid.uuid4().hex[:6]
    await make_user(f"a1-{marker}", STRONG, tenant=t1, ov_user_id=f"a1-{marker}", ov_role="user", ov_key="key-a-1")
    await make_user(f"a2-{marker}", STRONG, tenant=t1, ov_user_id=f"a2-{marker}", ov_role="user")
    await make_user(f"b1-{marker}", STRONG, tenant=t2, ov_user_id=f"b1-{marker}", ov_role="user", ov_key="key-b-1")

    r = test_client.get("/ov_user", params={"keyword": marker}, headers=auth_headers)
    assert r.status_code == 200
    rows = [u for u in r.json()["data"] if marker in u["username"]]
    assert {u["username"] for u in rows} == {f"a1-{marker}", f"a2-{marker}", f"b1-{marker}"}
    for u in rows:
        assert "ov_user_key_encrypted" not in u
        assert "password" not in u
        assert u["key_state"] in ("current", "pending")
        assert u["auth_source"] == "local"
    assert next(u for u in rows if u["username"] == f"a1-{marker}")["key_state"] == "current"
    assert next(u for u in rows if u["username"] == f"a2-{marker}")["key_state"] == "pending"

    r2 = test_client.get("/ov_user", params={"tenant_id": t2.id}, headers=auth_headers)
    flagged = {u["username"]: u for u in r2.json()["data"] if marker in u["username"]}
    assert set(flagged) == {f"b1-{marker}"}
    assert flagged[f"b1-{marker}"]["tenant_id"] == t2.id


async def test_list_users_api_marks_env_admin(
    test_client: TestClient, make_user, auth_headers: dict[str, str], env_admin_username: str
) -> None:  # noqa: ANN001
    chief = _u("chief")
    await make_user(chief, STRONG)
    await make_user(env_admin_username, STRONG, is_superuser=True)
    r = test_client.get("/ov_user", headers=auth_headers)
    assert r.status_code == 200
    flagged = {u["username"]: u["is_env_admin"] for u in r.json()["data"]}
    assert flagged[env_admin_username] is True
    assert flagged[chief] is False


async def test_user_role_cannot_open_users(
    test_client: TestClient, make_tenant, make_user, login_headers
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    username = _u("alice")
    await make_user(username, STRONG, tenant=tenant, ov_user_id=username, ov_role="user")
    headers = login_headers(username, STRONG)
    assert test_client.get("/ov_user", headers=headers).status_code == 403
    assert (
        test_client.post("/ov_user", json={"username": _u("x"), "password": "Xxxx#12345", "tenant_id": tenant.id}, headers=headers).status_code
        == 403
    )


# ---------------------------------------------------------------------------
# 角色变更（PATCH /ov_user/{user_id}/role）
# ---------------------------------------------------------------------------


async def test_set_role_api_happy_path(
    test_client: TestClient, db: AsyncSession, make_tenant, make_user, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("alice")
    await make_user(name, STRONG, tenant=tenant, ov_user_id=name, ov_role="user", ov_key="old-key-123")
    user = await _user_by_name(db, name)
    ov_calls["responses"].append((200, {}))
    r = test_client.patch(f"/ov_user/{user.id}/role", json={"role": "team_admin"}, headers=auth_headers)
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["role"] == "team_admin"
    assert data["ov_role"] == "admin"
    call = ov_calls["calls"][0]
    assert call["path"] == f"/api/v1/admin/accounts/{tenant.ov_account_id}/users/{name}/role"
    assert call["body"] == {"role": "admin"}


async def test_set_role_api_guardrails(
    test_client: TestClient, db: AsyncSession, make_tenant, make_user, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    chief = await make_user(_u("rootadmin"), "Admin#12345", is_superuser=True)
    tenant = await make_tenant()
    ta_name = _u("boss")
    await make_user(ta_name, STRONG, tenant=tenant, ov_user_id="boss", ov_role="admin")
    ta = await _user_by_name(db, ta_name)
    platform = await make_user(_u("root2"), "Admin#12345", is_superuser=True)
    member_name = _u("alice")
    await make_user(member_name, STRONG, tenant=tenant, ov_user_id=member_name, ov_role="user")
    member = await _user_by_name(db, member_name)

    # 不能改自己
    r_self = test_client.patch(f"/ov_user/{chief.id}/role", json={"role": "user"}, headers=auth_headers)
    assert r_self.status_code == 400
    # 平台账号无 OV 角色
    r_platform = test_client.patch(f"/ov_user/{platform.id}/role", json={"role": "team_admin"}, headers=auth_headers)
    assert r_platform.status_code == 400
    assert r_platform.json()["msg"] == "平台管理员没有 OpenViking 角色"
    # 团队最后一个 team_admin 不可降级
    r_last = test_client.patch(f"/ov_user/{ta.id}/role", json={"role": "user"}, headers=auth_headers)
    assert r_last.status_code == 409
    assert r_last.json()["msg"] == "团队最后一个团队管理员不可降级"
    assert ov_calls["calls"] == []
    assert member is not None


async def test_set_role_api_ov_failure_keeps_local(
    test_client: TestClient, db: AsyncSession, make_tenant, make_user, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("alice")
    await make_user(name, STRONG, tenant=tenant, ov_user_id=name, ov_role="user")
    user = await _user_by_name(db, name)
    ov_calls["responses"].append((500, {"detail": "boom"}))
    r = test_client.patch(f"/ov_user/{user.id}/role", json={"role": "team_admin"}, headers=auth_headers)
    assert r.status_code == 500
    body = r.json()
    assert body["success"] is False and body["data"] == {"ov_status": 500}
    profile = await _profile_of(db, user.id)
    assert profile.ov_role == "user"


async def test_set_role_api_local_unprovisioned_409(
    test_client: TestClient, db: AsyncSession, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    name = _u("dave")
    r0 = test_client.post("/ov_user", json={"username": name, "password": "Dave#12345"}, headers=auth_headers)
    assert r0.status_code == 201
    user_id = r0.json()["data"]["id"]
    r = test_client.patch(f"/ov_user/{user_id}/role", json={"role": "team_admin"}, headers=auth_headers)
    assert r.status_code == 409
    assert r.json()["msg"] == "该用户尚未开通，请先执行开通操作"
    assert ov_calls["calls"] == []


# ---------------------------------------------------------------------------
# 重置口令（POST /ov_user/{user_id}/reset-password）
# ---------------------------------------------------------------------------


async def test_reset_password_api_for_platform_admin(
    test_client: TestClient, db: AsyncSession, make_user, auth_headers: dict[str, str]
) -> None:  # noqa: ANN001
    name = _u("root2")
    target = await make_user(name, "Admin#12345", is_superuser=True)
    r = test_client.post(f"/ov_user/{target.id}/reset-password", json={"new_password": "New#123456"}, headers=auth_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["success"] is True and body["data"] is None
    row = await _user_by_name(db, name)
    assert await PwdUtil.averify_password("New#123456", row.password) is True


async def test_reset_password_api_with_key_rotation(
    test_client: TestClient, db: AsyncSession, make_tenant, make_user, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("alice")
    await make_user(name, STRONG, tenant=tenant, ov_user_id=name, ov_role="user", ov_key="old-key-1234567")
    user = await _user_by_name(db, name)
    ov_calls["responses"].append((200, {"key": "new-key-76543210"}))
    r = test_client.post(
        f"/ov_user/{user.id}/reset-password",
        json={"new_password": "New#123456", "regenerate_key": True},
        headers=auth_headers,
    )
    assert r.status_code == 200
    profile = await _profile_of(db, user.id)
    assert decrypt_secret(profile.ov_user_key_encrypted) == "new-key-76543210"
    assert ov_calls["calls"][0]["path"].endswith(f"/users/{name}/key")


async def test_reset_password_marks_must_change_password_gate_loop(
    test_client: TestClient, db: AsyncSession, make_user, auth_headers: dict[str, str]
) -> None:  # noqa: ANN001
    """改密门禁闭环：重置后 /me 的 must_change_password 为真，改密成功后为假。"""
    name = _u("bob")
    await make_user(name, STRONG, tenant=None, ov_user_id=name, ov_role="user")
    user = await _user_by_name(db, name)
    r = test_client.post(f"/ov_user/{user.id}/reset-password", json={"new_password": "New#123456"}, headers=auth_headers)
    assert r.status_code == 200

    resp = test_client.post("/system/auth/login", data={"username": name, "password": "New#123456"})
    token = resp.json()["data"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    me = test_client.get("/ov_user/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["data"]["must_change_password"] is True

    change = test_client.post(
        "/ov_user/change-password",
        json={"old_password": "New#123456", "new_password": "Third#4567"},
        headers=headers,
    )
    assert change.status_code == 200
    me2 = test_client.get("/ov_user/me", headers={"Authorization": f"Bearer {resp.json()['data']['access_token']}"})
    # 改密后原会话已被吊销（DEC-054），旧令牌 401；重新登录后标记为假
    assert me2.status_code == 401
    fresh = test_client.post("/system/auth/login", data={"username": name, "password": "Third#4567"})
    me3 = test_client.get("/ov_user/me", headers={"Authorization": f"Bearer {fresh.json()['data']['access_token']}"})
    assert me3.json()["data"]["must_change_password"] is False


async def test_reset_with_rotation_keeps_disabled_user_inactive(
    test_client: TestClient, db: AsyncSession, make_tenant, make_user, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("alice")
    await make_user(name, STRONG, tenant=tenant, ov_user_id=name, ov_role="user", ov_key="old-key-1234567", active=False)
    user = await _user_by_name(db, name)
    ov_calls["responses"].append((200, {"key": "new-key-76543210"}))
    r = test_client.post(
        f"/ov_user/{user.id}/reset-password",
        json={"new_password": "New#123456", "regenerate_key": True},
        headers=auth_headers,
    )
    assert r.status_code == 200
    row = await _user_by_name(db, name)
    assert row.status == 1
    profile = await _profile_of(db, user.id)
    assert decrypt_secret(profile.ov_user_key_encrypted) == "new-key-76543210"
    login = test_client.post("/system/auth/login", data={"username": name, "password": "New#123456"})
    assert login.status_code != 200  # 仍停用：登录被拒


async def test_reset_rotation_ov_failure_keeps_password_and_no_audit(
    test_client: TestClient, db: AsyncSession, make_tenant, make_user, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("alice")
    user = await make_user(name, STRONG, tenant=tenant, ov_user_id=name, ov_role="user", ov_key="old-key-1234567")
    old_hash = user.password
    ov_calls["responses"].append((500, {"detail": "boom"}))
    r = test_client.post(
        f"/ov_user/{user.id}/reset-password",
        json={"new_password": "New#123456", "regenerate_key": True},
        headers=auth_headers,
    )
    assert r.status_code == 500
    row = await _user_by_name(db, name)
    assert row.password == old_hash  # rotate 失败抛在改密之前
    logs = (await db.scalars(select(AuditLog).where(AuditLog.action == "user.password.reset"))).all()
    mine = [log for log in logs if log.target_id == str(user.id)]
    assert mine == []


# ---------------------------------------------------------------------------
# 启停（POST /ov_user/{user_id}/disable|enable）
# ---------------------------------------------------------------------------


async def test_disable_enable_api_lifecycle_with_session_kick(
    test_client: TestClient, db: AsyncSession, make_user, auth_headers: dict[str, str]
) -> None:  # noqa: ANN001
    name = _u("root2")
    target = await make_user(name, STRONG, is_superuser=True)
    resp = test_client.post("/system/auth/login", data={"username": name, "password": STRONG})
    target_headers = {"Authorization": f"Bearer {resp.json()['data']['access_token']}"}

    r = test_client.post(f"/ov_user/{target.id}/disable", headers=auth_headers)
    assert r.status_code == 200, r.text
    row = await _user_by_name(db, name)
    assert row.status == 1
    assert test_client.get("/ov_user/me", headers=target_headers).status_code == 401  # 在线会话被踢出

    r2 = test_client.post(f"/ov_user/{target.id}/enable", headers=auth_headers)
    assert r2.status_code == 200
    row = await _user_by_name(db, name)
    assert row.status == 0
    assert test_client.post("/system/auth/login", data={"username": name, "password": STRONG}).status_code == 200


async def test_disable_self_blocked_400(
    test_client: TestClient, db: AsyncSession, auth_headers: dict[str, str]
) -> None:  # noqa: ANN001
    admin_id = (await db.scalars(select(UserModel.id).where(UserModel.username == "admin"))).one()
    r = test_client.post(f"/ov_user/{admin_id}/disable", headers=auth_headers)
    assert r.status_code == 400  # 自我保护先于末位管理员检查（操作者停用自己）
    assert r.json()["msg"] == "不能对自己执行该操作"


# ---------------------------------------------------------------------------
# 重签 key（POST /ov_user/{user_id}/regenerate-key）
# ---------------------------------------------------------------------------


async def test_regenerate_key_api_rotates_records(
    test_client: TestClient, db: AsyncSession, make_tenant, make_user, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("alice")
    user = await make_user(name, STRONG, tenant=tenant, ov_user_id=name, ov_role="user", ov_key="old-key-1234567")
    db.add(KeyRecord(tenant_id=tenant.id, user_id=user.id, ov_user_id=name, key_kind="user", key_hint="old-key-"))
    await db.commit()
    ov_calls["responses"].append((200, {"api_key": "new-key-76543210"}))
    r = test_client.post(f"/ov_user/{user.id}/regenerate-key", json={}, headers=auth_headers)
    assert r.status_code == 200, r.text
    profile = await _profile_of(db, user.id)
    assert decrypt_secret(profile.ov_user_key_encrypted) == "new-key-76543210"
    recs = (await db.scalars(select(KeyRecord).where(KeyRecord.user_id == user.id).order_by(KeyRecord.id))).all()
    assert [x.is_current for x in recs] == [False, True]
    assert recs[-1].key_hint == "new-key-"[:8]
    assert recs[-1].key_kind == "user"
    assert "new-key-76543210" not in r.text  # 明文 key 不出接口


async def test_regenerate_key_api_revives_half_product(
    test_client: TestClient, db: AsyncSession, make_tenant, make_user, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("erin")
    await make_user(name, STRONG, tenant=tenant, ov_user_id=name, ov_role="user", active=False)  # 半成品
    user = await _user_by_name(db, name)
    ov_calls["responses"].append((200, {"key": "revive-key-12345"}))
    r = test_client.post(f"/ov_user/{user.id}/regenerate-key", json={}, headers=auth_headers)
    assert r.status_code == 200
    row = await _user_by_name(db, name)
    assert row.status == 0
    profile = await _profile_of(db, user.id)
    assert profile.ov_user_key_encrypted is not None


async def test_regenerate_key_api_ov_failure_keeps_old_key(
    test_client: TestClient, db: AsyncSession, make_tenant, make_user, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("alice")
    await make_user(name, STRONG, tenant=tenant, ov_user_id=name, ov_role="user", ov_key="old-key-1234567")
    user = await _user_by_name(db, name)
    ov_calls["responses"].append((500, {"detail": "boom"}))
    r = test_client.post(f"/ov_user/{user.id}/regenerate-key", json={}, headers=auth_headers)
    assert r.status_code == 500
    profile = await _profile_of(db, user.id)
    assert decrypt_secret(profile.ov_user_key_encrypted) == "old-key-1234567"


async def test_regenerate_key_api_does_not_revive_disabled_with_key(
    test_client: TestClient, db: AsyncSession, make_tenant, make_user, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    """USER-5：有密文的正常停用账号重签不改变启用位。"""
    tenant = await make_tenant()
    name = _u("alice")
    await make_user(
        name, STRONG, tenant=tenant, ov_user_id=name, ov_role="user", ov_key="old-key-1234567", active=False
    )
    user = await _user_by_name(db, name)
    ov_calls["responses"].append((200, {"key": "new-key-76543210"}))
    r = test_client.post(f"/ov_user/{user.id}/regenerate-key", json={}, headers=auth_headers)
    assert r.status_code == 200
    row = await _user_by_name(db, name)
    assert row.status == 1


# ---------------------------------------------------------------------------
# 销户（DELETE /ov_user/{user_id}）
# ---------------------------------------------------------------------------


async def test_delete_user_api_hard_deletes_with_audit(
    test_client: TestClient, db: AsyncSession, make_tenant, make_user, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("alice")
    user = await make_user(name, STRONG, tenant=tenant, ov_user_id=name, ov_role="user", ov_key="k-12345678")
    db.add(KeyRecord(tenant_id=tenant.id, user_id=user.id, ov_user_id=name, key_kind="user", key_hint="k-123456"))
    db.add(AuditLog(actor_user_id=user.id, actor_name=name, action="key.view"))
    await db.commit()
    ov_calls["responses"].append((200, {}))
    r = test_client.delete(f"/ov_user/{user.id}", headers=auth_headers)
    assert r.status_code == 200, r.text
    assert (await db.scalars(select(KeyRecord).where(KeyRecord.user_id == user.id))).all() == []
    assert (await db.scalars(select(OVUserProfile).where(OVUserProfile.user_id == user.id))).all() == []
    log = (await db.scalars(select(AuditLog).where(AuditLog.action == "key.view", AuditLog.actor_name == name))).one()
    assert log.actor_user_id is None and log.actor_name == name  # 外键置空、姓名保留（DEC-034）
    actions = [a.action for a in (await db.scalars(select(AuditLog))).all()]
    assert "user.delete" in actions
    assert (await db.scalars(select(UserModel).where(UserModel.id == user.id))).all() == []


async def test_delete_api_guardrails(
    test_client: TestClient, db: AsyncSession, make_tenant, make_user, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    # 自删：操作者是根 conftest 的种子超管 admin
    admin_id = (await db.scalars(select(UserModel.id).where(UserModel.username == "admin"))).one()
    tenant = await make_tenant()  # admin_user_id 默认 "boss"
    initial_name = _u("bosslogin")
    await make_user(initial_name, STRONG, tenant=tenant, ov_user_id="boss", ov_role="admin")
    initial = await _user_by_name(db, initial_name)
    platform = await make_user(_u("root2"), "Admin#12345", is_superuser=True)

    # 不能删自己
    assert test_client.delete(f"/ov_user/{admin_id}", headers=auth_headers).status_code == 400
    # 平台管理员账号不支持销户
    r_platform = test_client.delete(f"/ov_user/{platform.id}", headers=auth_headers)
    assert r_platform.status_code == 403
    assert r_platform.json()["msg"] == "平台管理员账号不支持销户"
    # 账户初始管理员
    r_initial = test_client.delete(f"/ov_user/{initial.id}", headers=auth_headers)
    assert r_initial.status_code == 409
    assert r_initial.json()["msg"] == "账户初始管理员不可删除"
    # 团队最后一个 team_admin
    t2 = await make_tenant()
    solo_name = _u("soloboss")
    await make_user(solo_name, STRONG, tenant=t2, ov_user_id="soloboss", ov_role="admin")
    solo = await _user_by_name(db, solo_name)
    r_solo = test_client.delete(f"/ov_user/{solo.id}", headers=auth_headers)
    assert r_solo.status_code == 409
    assert r_solo.json()["msg"] == "团队最后一个团队管理员不可删除"
    assert ov_calls["calls"] == []


async def test_delete_api_ov_refused_local_untouched(
    test_client: TestClient, db: AsyncSession, make_tenant, make_user, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("alice")
    user = await make_user(name, STRONG, tenant=tenant, ov_user_id=name, ov_role="user")
    ov_calls["responses"].append((400, {"detail": "last admin"}))
    r = test_client.delete(f"/ov_user/{user.id}", headers=auth_headers)
    assert r.status_code == 400
    assert await db.get(UserModel, user.id) is not None
    fail_logs = (await db.scalars(select(AuditLog).where(AuditLog.action == "user.delete.fail"))).all()
    assert any(log.target_id == str(user.id) for log in fail_logs)  # fail 审计已先 commit 落库


# ---------------------------------------------------------------------------
# 同步（POST /ov_user/{user_id}/sync）
# ---------------------------------------------------------------------------


async def test_sync_api_report(
    test_client: TestClient, make_tenant, make_user, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("alice")
    user = await make_user(name, STRONG, tenant=tenant, ov_user_id=name, ov_role="user")
    ov_calls["responses"].append((200, {"users": [{"user_id": name, "role": "admin"}]}))
    r = test_client.post(f"/ov_user/{user.id}/sync", headers=auth_headers)
    assert r.status_code == 200
    body = r.json()["data"]
    assert body["ov_exists"] is True
    assert body["consistent"] is False
    assert body["ov_role"] == "admin" and body["local_ov_role"] == "user"
    assert body["account_id"] == tenant.ov_account_id


async def test_sync_api_missing_remote(
    test_client: TestClient, make_tenant, make_user, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("alice")
    user = await make_user(name, STRONG, tenant=tenant, ov_user_id=name, ov_role="user")
    ov_calls["responses"].append((200, {"users": []}))
    r = test_client.post(f"/ov_user/{user.id}/sync", headers=auth_headers)
    assert r.status_code == 200
    body = r.json()["data"]
    assert body["ov_exists"] is False and body["consistent"] is False


async def test_sync_api_consistent_when_remote_role_matches(
    test_client: TestClient, make_tenant, make_user, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("alice")
    user = await make_user(name, STRONG, tenant=tenant, ov_user_id=name, ov_role="user")
    ov_calls["responses"].append((200, {"users": [{"user_id": name, "role": "user"}]}))
    r = test_client.post(f"/ov_user/{user.id}/sync", headers=auth_headers)
    assert r.status_code == 200
    assert r.json()["data"]["consistent"] is True


async def test_sync_api_platform_admin_target_409(
    test_client: TestClient, make_user, auth_headers: dict[str, str]
) -> None:  # noqa: ANN001
    platform = await make_user(_u("root2"), "Admin#12345", is_superuser=True)
    r = test_client.post(f"/ov_user/{platform.id}/sync", headers=auth_headers)
    assert r.status_code == 409
    assert r.json()["msg"] == "该账号没有 OpenViking 身份"


# ---------------------------------------------------------------------------
# 开通（POST /ov_user/{user_id}/provision）
# ---------------------------------------------------------------------------


async def test_provision_api_local_unprovisioned_success(
    test_client: TestClient, db: AsyncSession, make_tenant, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("dave")
    r0 = test_client.post("/ov_user", json={"username": name, "password": "Dave#12345"}, headers=auth_headers)
    assert r0.status_code == 201
    dave_id = r0.json()["data"]["id"]
    ov_calls["responses"].extend([(200, {"user_id": name}), (200, {"key": "prov-key-12345678"})])
    r = test_client.post(f"/ov_user/{dave_id}/provision", json={"tenant_id": tenant.id, "role": "user"}, headers=auth_headers)
    assert r.status_code == 200, r.text
    body = r.json()["data"]
    assert body["tenant_id"] == tenant.id
    assert body["ov_user_id"] == name  # 未显式指定时取登录名
    assert body["has_key"] is True
    assert body["is_active"] is True
    assert body["key_state"] == "current"
    assert body["must_change_password"] is True  # local 用户保留创建时的首登改密语义
    assert "prov-key-12345678" not in r.text
    assert ov_calls["calls"][0]["path"] == f"/api/v1/admin/accounts/{tenant.ov_account_id}/users"
    assert ov_calls["calls"][0]["body"] == {"user_id": name, "role": "user"}
    assert ov_calls["calls"][1]["path"].endswith(f"/users/{name}/key")
    row = await _user_by_name(db, name)
    profile = await _profile_of(db, row.id)
    assert profile.ov_user_key_encrypted is not None
    log = (
        await db.scalars(select(AuditLog).where(AuditLog.action == "user.provision", AuditLog.target_id == str(dave_id)))
    ).one()
    assert log.actor_user_id is not None
    assert f'"{tenant.ov_account_id}"' in (log.detail_json or "")


async def test_provision_api_already_provisioned_409(
    test_client: TestClient, make_tenant, make_user, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("alice")
    user = await make_user(name, STRONG, tenant=tenant, ov_user_id=name, ov_role="user")
    r = test_client.post(f"/ov_user/{user.id}/provision", json={"tenant_id": tenant.id}, headers=auth_headers)
    assert r.status_code == 409
    assert r.json()["msg"] == "该用户已开通"
    assert ov_calls["calls"] == []


async def test_provision_api_unknown_tenant_404(
    test_client: TestClient, db: AsyncSession, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    name = _u("dave")
    r0 = test_client.post("/ov_user", json={"username": name, "password": "Dave#12345"}, headers=auth_headers)
    dave_id = r0.json()["data"]["id"]
    r = test_client.post(f"/ov_user/{dave_id}/provision", json={"tenant_id": 99999999}, headers=auth_headers)
    assert r.status_code == 404
    assert r.json()["msg"] == "团队不存在"
    assert ov_calls["calls"] == []


async def test_provision_api_ov_failure_local_untouched(
    test_client: TestClient, db: AsyncSession, make_tenant, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("dave")
    r0 = test_client.post("/ov_user", json={"username": name, "password": "Dave#12345"}, headers=auth_headers)
    dave_id = r0.json()["data"]["id"]
    ov_calls["responses"].append((502, {"detail": "boom"}))
    r = test_client.post(f"/ov_user/{dave_id}/provision", json={"tenant_id": tenant.id}, headers=auth_headers)
    assert r.status_code == 502
    row = await _user_by_name(db, name)
    profile = await _profile_of(db, row.id)
    assert profile.tenant_id is None  # 本地零写入
    assert profile.ov_user_id is None
    assert (await db.scalars(select(KeyRecord).where(KeyRecord.user_id == row.id))).all() == []
    assert (await db.scalars(select(AuditLog).where(AuditLog.action == "user.provision", AuditLog.target_id == str(dave_id)))).all() == []


async def test_provision_api_requires_platform_admin(
    test_client: TestClient, make_tenant, make_user, login_headers
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    ta_name = _u("boss")
    await make_user(ta_name, STRONG, tenant=tenant, ov_user_id=ta_name, ov_role="admin")
    jit = await make_user(_u("zhangsan"), STRONG)
    r = test_client.post(f"/ov_user/{jit.id}/provision", json={"tenant_id": tenant.id}, headers=login_headers(ta_name, STRONG))
    assert r.status_code == 403  # M9 前权限点门禁先行；服务层语义在 test_user_service.py


async def test_provision_api_key_issue_failed_persists_half_product(
    test_client: TestClient, db: AsyncSession, make_tenant, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("dave")
    r0 = test_client.post("/ov_user", json={"username": name, "password": "Dave#12345"}, headers=auth_headers)
    dave_id = r0.json()["data"]["id"]
    ov_calls["responses"].extend([(200, {"user_id": name}), (500, {"detail": "boom"})])
    r = test_client.post(f"/ov_user/{dave_id}/provision", json={"tenant_id": tenant.id}, headers=auth_headers)
    assert r.status_code == 502
    body = r.json()
    assert body["data"]["user_id"] == dave_id
    assert body["data"]["ov_user_id"] == name
    # 半成品落库：OV 归属保留，停用且无密文（对齐 create_user 半成品不变量）
    row = await _user_by_name(db, name)
    profile = await _profile_of(db, row.id)
    assert profile.tenant_id == tenant.id
    assert profile.ov_user_id == name
    assert profile.ov_role == "user"
    assert profile.must_change_password is True
    assert row.status == 1
    assert profile.ov_user_key_encrypted is None
    provision_logs = (
        await db.scalars(select(AuditLog).where(AuditLog.action == "user.provision", AuditLog.target_id == str(dave_id)))
    ).all()
    assert provision_logs == []
    fail_log = (
        await db.scalars(
            select(AuditLog).where(AuditLog.action == "user.key.issue_failed", AuditLog.target_id == str(dave_id))
        )
    ).one()
    assert f'"{name}"' in (fail_log.detail_json or "")
    # 复活机制：重签 key 即复活半成品
    ov_calls["responses"].append((200, {"key": "revive-key-123456"}))
    r2 = test_client.post(f"/ov_user/{dave_id}/regenerate-key", json={}, headers=auth_headers)
    assert r2.status_code == 200
    row = await _user_by_name(db, name)
    assert row.status == 0
    profile = await _profile_of(db, row.id)
    assert profile.ov_user_key_encrypted is not None


async def test_provision_api_env_admin_target_403(
    test_client: TestClient, db: AsyncSession, make_tenant, make_user, auth_headers: dict[str, str], ov_calls, env_admin_username: str
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    env_admin = await make_user(env_admin_username, STRONG, is_superuser=True)
    r = test_client.post(f"/ov_user/{env_admin.id}/provision", json={"tenant_id": tenant.id}, headers=auth_headers)
    assert r.status_code == 403
    assert r.json()["msg"] == "超管账号受环境配置保护，无法在界面修改"
    assert ov_calls["calls"] == []
    profile = (await db.scalars(select(OVUserProfile).where(OVUserProfile.user_id == env_admin.id))).first()
    assert profile is None  # 无档案行：开通在触达服务守卫前被拒，未创建档案


# ---------------------------------------------------------------------------
# .env 超管目标保护 + 路由面
# ---------------------------------------------------------------------------


async def test_env_admin_target_protected_from_all_ops(
    test_client: TestClient, make_user, auth_headers: dict[str, str], env_admin_username: str
) -> None:  # noqa: ANN001
    env_admin = await make_user(env_admin_username, STRONG, is_superuser=True)
    uid = env_admin.id
    results = {
        "role": test_client.patch(f"/ov_user/{uid}/role", json={"role": "user"}, headers=auth_headers),
        "reset": test_client.post(f"/ov_user/{uid}/reset-password", json={"new_password": "NewPass#2026"}, headers=auth_headers),
        "disable": test_client.post(f"/ov_user/{uid}/disable", headers=auth_headers),
        "enable": test_client.post(f"/ov_user/{uid}/enable", headers=auth_headers),
        "rotate": test_client.post(f"/ov_user/{uid}/regenerate-key", json={}, headers=auth_headers),
        "delete": test_client.delete(f"/ov_user/{uid}", headers=auth_headers),
        "sync": test_client.post(f"/ov_user/{uid}/sync", headers=auth_headers),
    }
    for op, resp in results.items():
        assert resp.status_code == 403, f"{op}: {resp.status_code} {resp.text}"
        assert "超管" in resp.json()["msg"]


async def test_collection_routes_accept_both_slash_forms(test_client: TestClient, auth_headers: dict[str, str]) -> None:
    redirect = test_client.post("/ov_user", json={"username": "x", "password": "Xxxx#12345"}, headers=auth_headers, follow_redirects=False)
    assert redirect.status_code == 307
    assert redirect.headers["location"].endswith("/ov_user/")
    assert test_client.get("/ov_user", headers=auth_headers).status_code in (200, 307)
    assert test_client.get("/ov_user/", headers=auth_headers).status_code == 200


async def test_openapi_surface(test_client: TestClient) -> None:
    spec = test_client.get("/openapi.json").json()
    paths = set(spec["paths"])
    expected = {
        "/ov_user/",
        "/ov_user/me",
        "/ov_user/change-password",
        "/ov_user/{user_id}",
        "/ov_user/{user_id}/provision",
        "/ov_user/{user_id}/role",
        "/ov_user/{user_id}/reset-password",
        "/ov_user/{user_id}/disable",
        "/ov_user/{user_id}/enable",
        "/ov_user/{user_id}/regenerate-key",
        "/ov_user/{user_id}/sync",
    }
    assert expected <= paths
