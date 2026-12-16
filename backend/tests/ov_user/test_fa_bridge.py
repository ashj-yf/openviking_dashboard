"""D-02：FA ``/system/user/*`` 接入 OV 开通生命周期、团队隔离与密钥脱敏。

测试走真实 HTTP 路径（根 conftest 的共享应用与超管会话），团队管理员通过临时授予
``module_system:user:*`` 菜单权限的真实登录会话覆盖三角色矩阵；OV 调用经 M4 的
``set_test_transport`` 缝注入 MockTransport，绝不访问真实网络。
"""

import json
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import CustomException
from app.modules.system.log.model import OperationLogModel
from app.modules.system.menu.model import MenuModel
from app.modules.system.position.model import PositionModel
from app.modules.system.role.model import RoleMenusModel, RoleModel
from app.modules.system.user.model import UserModel, UserPositionsModel, UserRolesModel
from app.plugin.module_ov_audit.model import AuditLog
from app.plugin.module_ov_user.model import KeyRecord, OVUserProfile
from app.utils.password_util import PwdUtil

STRONG = "Passw0rd!"
FA_USER_PERMISSIONS = (
    "module_system:user:query",
    "module_system:user:create",
    "module_system:user:update",
    "module_system:user:delete",
    "module_system:user:patch",
    "module_system:user:detail",
)


def _u(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


async def _ensure_role(db: AsyncSession, code: str, name: str) -> int:
    row = (await db.execute(select(RoleModel).where(RoleModel.code == code))).scalars().first()
    if row is None:
        row = RoleModel(name=name, code=code, order=90, status=0, data_scope=1)
        db.add(row)
        await db.flush()
    await db.commit()
    return row.id


async def _ensure_position(db: AsyncSession) -> int:
    row = PositionModel(name=_u("岗位"), code=_u("pos"), order=90, status=0)
    db.add(row)
    await db.flush()
    await db.commit()
    return row.id


async def _grant_fa_user_permissions(db: AsyncSession, user_id: int) -> None:
    """给 team_admin 会话角色授予 FA 用户管理页最小权限点（data_scope=1，验证桥接不依赖 FA data_scope）。"""
    menus = (
        await db.execute(select(MenuModel).where(MenuModel.permission.in_(FA_USER_PERMISSIONS)))
    ).scalars().all()
    assert menus, "FA 种子应包含用户管理权限点"
    role = RoleModel(
        name=f"fa-ta-{uuid.uuid4().hex[:6]}",
        code=f"fa_ta_{uuid.uuid4().hex[:8]}",
        order=95,
        status=0,
        data_scope=1,
    )
    db.add(role)
    await db.flush()
    for menu in menus:
        db.add(RoleMenusModel(role_id=role.id, menu_id=menu.id))
    db.add(UserRolesModel(user_id=user_id, role_id=role.id))
    await db.commit()


async def _make_team_admin(db: AsyncSession, make_user, make_tenant, login_headers, *, tenant=None):  # noqa: ANN001, ANN202
    team = tenant or await make_tenant()
    name = _u("ta")
    user = await make_user(name, STRONG, tenant=team, ov_user_id=name, ov_role="admin")
    await _grant_fa_user_permissions(db, user.id)
    return team, user, login_headers(name, STRONG)


async def _profile_of(db: AsyncSession, user_id: int) -> OVUserProfile | None:
    return (await db.scalars(select(OVUserProfile).where(OVUserProfile.user_id == user_id))).first()


# ---------------------------------------------------------------------------
# 1. 有团队创建：走 OV 注册 + 签发
# ---------------------------------------------------------------------------


async def test_fa_create_with_tenant_provisions_ov(
    test_client: TestClient, db: AsyncSession, auth_headers: dict[str, str], make_tenant, ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant(display_name="开通团队")
    tenant_id = tenant.id
    account_id = tenant.ov_account_id
    name = _u("carol")
    ov_uid = f"{name}-ov"
    plain_key = "user-key-bridge-123456"
    ov_calls["responses"].extend([(200, {"user_id": ov_uid}), (200, {"key": plain_key})])

    resp = test_client.post(
        "/system/user/create",
        json={
            "username": name,
            "password": "Carol#1234",
            "name": "Carol",
            "tenant_id": tenant.id,
            "ov_role": "user",
            "ov_user_id": ov_uid,
            "seed": "seed-abc",
        },
        headers=auth_headers,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status_code"] == 201 and body["success"] is True
    data = body["data"]
    assert data["tenant_id"] == tenant_id
    assert data["account_id"] == account_id
    assert data["ov_user_id"] == ov_uid
    assert data["ov_role"] == "user"
    assert data["ov_provisioned"] is True
    assert data["has_ov_key"] is True
    assert data["key_state"] == "current"
    assert data["name"] == "Carol"
    assert data["must_change_password"] is True
    assert plain_key not in resp.text
    assert "ov_user_key_encrypted" not in resp.text
    assert len(ov_calls["calls"]) == 2
    assert ov_calls["calls"][0]["method"] == "POST"
    assert ov_calls["calls"][0]["path"] == f"/api/v1/admin/accounts/{account_id}/users"
    assert ov_calls["calls"][0]["body"]["user_id"] == ov_uid
    assert ov_calls["calls"][1]["path"].endswith(f"/users/{ov_uid}/key")

    await db.rollback()
    row = (await db.scalars(select(UserModel).where(UserModel.username == name))).one()
    profile = await _profile_of(db, row.id)
    assert profile is not None and profile.tenant_id == tenant_id and profile.ov_user_id == ov_uid
    assert profile.ov_user_key_encrypted and plain_key not in profile.ov_user_key_encrypted
    records = (await db.scalars(select(KeyRecord).where(KeyRecord.user_id == row.id))).all()
    assert len(records) == 1 and records[0].is_current


# ---------------------------------------------------------------------------
# 2. 无团队创建：本地未开通，零 OV 调用
# ---------------------------------------------------------------------------


async def test_fa_create_without_tenant_is_local_unprovisioned(
    test_client: TestClient, db: AsyncSession, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    name = _u("dave")
    resp = test_client.post(
        "/system/user/create",
        json={"username": name, "password": "Dave#12345"},
        headers=auth_headers,
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()["data"]
    assert data["tenant_id"] is None
    assert data["ov_provisioned"] is False
    assert data["has_ov_key"] is False
    assert data["key_state"] == "pending"
    assert data["dashboard_role"] == "user"
    assert ov_calls["calls"] == []

    await db.rollback()
    row = (await db.scalars(select(UserModel).where(UserModel.username == name))).one()
    profile = await _profile_of(db, row.id)
    assert profile is not None
    assert profile.tenant_id is None and profile.ov_user_id is None and profile.ov_user_key_encrypted is None


@pytest.mark.parametrize("short_password", ["Abc12!", "Abc123!"])
async def test_fa_create_short_strong_password_400_no_secret_leak(
    test_client: TestClient,
    db: AsyncSession,
    auth_headers: dict[str, str],
    ov_calls,
    short_password: str,
) -> None:  # noqa: ANN001
    """FA schema 允许 6-7 位强密码，但 OV 请求模型要求 8-128：必须 400 中文错误且不回显明文。"""
    from app.core.logger import logger

    captured: list[str] = []
    sink_id = logger.add(lambda message: captured.append(str(message)), level="DEBUG")
    try:
        resp = test_client.post(
            "/system/user/create",
            json={"username": _u("short"), "password": short_password},
            headers=auth_headers,
        )
    finally:
        logger.remove(sink_id)
    assert resp.status_code == 400, resp.text
    assert resp.json()["msg"] == "密码长度需在 8-128 位之间"
    assert short_password not in resp.text
    assert all(short_password not in line for line in captured)
    assert ov_calls["calls"] == []

    await db.rollback()
    audit_rows = (await db.scalars(select(AuditLog))).all()
    assert all(short_password not in (row.detail_json or "") for row in audit_rows)
    op_rows = (
        await db.scalars(select(OperationLogModel).where(OperationLogModel.request_path.like("/system/user/%")))
    ).all()
    assert all(
        short_password not in ((row.request_payload or "") + (row.response_json or "")) for row in op_rows
    )


# ---------------------------------------------------------------------------
# 3. team_admin 建用户：强制本团队且只能普通成员
# ---------------------------------------------------------------------------


async def test_fa_create_team_admin_scoped_forced_user(
    test_client: TestClient,
    db: AsyncSession,
    make_tenant,
    make_user,
    login_headers,
    ov_calls,
) -> None:  # noqa: ANN001
    tenant_a = await make_tenant(display_name="团队A")
    tenant_b = await make_tenant(display_name="团队B")
    _, _ta, headers = await _make_team_admin(db, make_user, make_tenant, login_headers, tenant=tenant_a)
    other_name = _u("other")
    await make_user(other_name, STRONG, tenant=tenant_b, ov_user_id=other_name, ov_role="user")

    # 传 team_admin 角色：403，零 OV 调用
    denied = test_client.post(
        "/system/user/create",
        json={
            "username": _u("x"),
            "password": "Xxxx#12345",
            "tenant_id": tenant_b.id,
            "ov_role": "team_admin",
        },
        headers=headers,
    )
    assert denied.status_code == 403
    assert denied.json()["msg"] == "团队管理员只能开通普通成员"
    assert ov_calls["calls"] == []

    # 传他人团队但角色 user：强制归入本团队
    name = _u("member")
    ov_calls["responses"].extend([(200, {"user_id": name}), (200, {"key": "ta-key-12345678"})])
    created = test_client.post(
        "/system/user/create",
        json={"username": name, "password": "Member#12345", "tenant_id": tenant_b.id, "ov_role": "user"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    data = created.json()["data"]
    assert data["tenant_id"] == tenant_a.id
    assert data["ov_provisioned"] is True

    listed = test_client.get("/system/user/list", params={"page_no": 1, "page_size": 100}, headers=headers)
    assert listed.status_code == 200, listed.text
    names = {item["username"] for item in listed.json()["data"]["items"]}
    assert name in names
    assert other_name not in names
    assert all(item["tenant_id"] == tenant_a.id for item in listed.json()["data"]["items"])


async def test_fa_create_team_admin_cannot_assign_custom_role(
    test_client: TestClient,
    db: AsyncSession,
    make_tenant,
    make_user,
    login_headers,
    ov_calls,
) -> None:  # noqa: ANN001
    """team_admin 建成员时不得通过 role_ids 授予任何非受管角色（403，零 OV 调用）。"""
    tenant = await make_tenant()
    _, _ta, headers = await _make_team_admin(db, make_user, make_tenant, login_headers, tenant=tenant)
    custom_role_id = await _ensure_role(db, "ADMIN", "管理员")

    denied = test_client.post(
        "/system/user/create",
        json={
            "username": _u("rolebad"),
            "password": "Member#12345",
            "role_ids": [custom_role_id],
        },
        headers=headers,
    )
    assert denied.status_code == 403
    assert denied.json()["msg"] == "团队管理员不能变更角色或团队"
    assert ov_calls["calls"] == []


async def test_fa_create_team_admin_cannot_assign_position(
    test_client: TestClient,
    db: AsyncSession,
    make_tenant,
    make_user,
    login_headers,
    ov_calls,
) -> None:  # noqa: ANN001
    """team_admin 建成员时不得指定岗位（403，零 OV 调用），与编辑路径约束一致。"""
    tenant = await make_tenant()
    _, _ta, headers = await _make_team_admin(db, make_user, make_tenant, login_headers, tenant=tenant)
    position_id = await _ensure_position(db)

    denied = test_client.post(
        "/system/user/create",
        json={
            "username": _u("posbad"),
            "password": "Member#12345",
            "position_ids": [position_id],
        },
        headers=headers,
    )
    assert denied.status_code == 403
    assert denied.json()["msg"] == "团队管理员不能变更角色或团队"
    assert ov_calls["calls"] == []


# ---------------------------------------------------------------------------
# 4. team_admin 跨团队 / team_admin 席位目标：全端点 403 且零 OV 调用
# ---------------------------------------------------------------------------


async def test_fa_team_admin_cross_team_and_team_admin_target_forbidden(
    test_client: TestClient,
    db: AsyncSession,
    make_tenant,
    make_user,
    login_headers,
    ov_calls,
) -> None:  # noqa: ANN001
    tenant_a = await make_tenant()
    tenant_b = await make_tenant()
    _, _ta, headers = await _make_team_admin(db, make_user, make_tenant, login_headers, tenant=tenant_a)
    ta2_name = _u("ta2")
    ta2 = await make_user(ta2_name, STRONG, tenant=tenant_a, ov_user_id=ta2_name, ov_role="admin")
    other_name = _u("mb")
    other = await make_user(other_name, STRONG, tenant=tenant_b, ov_user_id=other_name, ov_role="user")

    for target in (other, ta2):
        cases = [
            ("GET", f"/system/user/detail/{target.id}", None),
            ("PUT", f"/system/user/update/{target.id}", {"name": "x"}),
            ("DELETE", "/system/user/delete", [target.id]),
            ("PUT", f"/system/user/password/reset/{target.id}", {"password": "NewPass#2026"}),
            ("PATCH", "/system/user/status/batch", {"ids": [target.id], "status": 1}),
        ]
        for method, path, body in cases:
            resp = test_client.request(method, path, json=body, headers=headers)
            assert resp.status_code == 403, f"{method} {path} 应 403: {resp.status_code} {resp.text[:200]}"
    assert ov_calls["calls"] == []


# ---------------------------------------------------------------------------
# 5. .env 超管目标保护
# ---------------------------------------------------------------------------


async def test_fa_env_admin_target_protected(
    test_client: TestClient,
    db: AsyncSession,
    make_user,
    auth_headers: dict[str, str],
    env_admin_username: str,
    ov_calls,
) -> None:  # noqa: ANN001
    env_admin = await make_user(env_admin_username, STRONG, is_superuser=True)
    uid = env_admin.id
    cases = [
        ("PUT", f"/system/user/update/{uid}", {"name": "x"}),
        ("DELETE", "/system/user/delete", [uid]),
        ("PUT", f"/system/user/password/reset/{uid}", {"password": "NewPass#2026"}),
        ("PATCH", "/system/user/status/batch", {"ids": [uid], "status": 1}),
    ]
    for method, path, body in cases:
        resp = test_client.request(method, path, json=body, headers=auth_headers)
        assert resp.status_code == 403, f"{method} {path}: {resp.status_code} {resp.text[:200]}"
        assert resp.json()["msg"] == "超管账号受环境配置保护，无法在界面修改"
    assert ov_calls["calls"] == []

    same_name = test_client.post(
        "/system/user/create",
        json={"username": env_admin_username, "password": "Xxxx#12345"},
        headers=auth_headers,
    )
    assert same_name.status_code == 400
    assert "超管" in same_name.json()["msg"]
    assert ov_calls["calls"] == []


# ---------------------------------------------------------------------------
# 6. 编辑：改角色、已开通禁改团队、未开通补团队开通
# ---------------------------------------------------------------------------


async def test_fa_update_role_and_provision_and_team_change_rejected(
    test_client: TestClient,
    db: AsyncSession,
    make_tenant,
    make_user,
    auth_headers: dict[str, str],
    ov_calls,
) -> None:  # noqa: ANN001
    tenant1 = await make_tenant(display_name="团队1")
    tenant2 = await make_tenant(display_name="团队2")
    tenant1_id = tenant1.id
    tenant2_id = tenant2.id
    ov_team_admin_role_id = await _ensure_role(db, "ov_team_admin", "团队管理员")
    await _ensure_role(db, "ov_user", "OV 普通用户")
    name = _u("alice")
    target = await make_user(name, STRONG, tenant=tenant1, ov_user_id=name, ov_role="user", ov_key="old-key-123456")
    target_id = target.id

    ov_calls["responses"].append((200, {}))
    resp = test_client.put(f"/system/user/update/{target_id}", json={"ov_role": "team_admin"}, headers=auth_headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["ov_role"] == "admin"
    assert data["dashboard_role"] == "team_admin"
    assert data["ov_provisioned"] is True
    assert len(ov_calls["calls"]) == 1
    assert ov_calls["calls"][0]["path"].endswith(f"/users/{name}/role")
    assert ov_calls["calls"][0]["body"] == {"role": "admin"}
    await db.rollback()
    profile = await _profile_of(db, target_id)
    assert profile is not None and profile.ov_role == "admin"
    role_ids = set((await db.scalars(select(UserRolesModel.role_id).where(UserRolesModel.user_id == target_id))).all())
    assert ov_team_admin_role_id in role_ids

    calls_before = len(ov_calls["calls"])
    rejected = test_client.put(f"/system/user/update/{target_id}", json={"tenant_id": tenant2_id}, headers=auth_headers)
    assert rejected.status_code == 400
    assert rejected.json()["msg"] == "已开通用户不支持变更团队"
    assert len(ov_calls["calls"]) == calls_before

    # 未开通本地用户编辑补团队 → provision_user
    local_name = _u("dave")
    created = test_client.post(
        "/system/user/create",
        json={"username": local_name, "password": "Dave#12345"},
        headers=auth_headers,
    )
    assert created.status_code == 201, created.text
    local_id = created.json()["data"]["id"]
    ov_uid = f"{local_name}-ov"
    ov_calls["responses"].extend([(200, {"user_id": ov_uid}), (200, {"key": "prov-key-12345678"})])
    provisioned = test_client.put(
        f"/system/user/update/{local_id}",
        json={"tenant_id": tenant1_id, "ov_role": "user", "ov_user_id": ov_uid, "seed": "s-1"},
        headers=auth_headers,
    )
    assert provisioned.status_code == 200, provisioned.text
    pdata = provisioned.json()["data"]
    assert pdata["tenant_id"] == tenant1_id
    assert pdata["ov_provisioned"] is True
    assert pdata["ov_user_id"] == ov_uid
    assert pdata["key_state"] == "current"
    assert "prov-key-12345678" not in provisioned.text
    paths = [c["path"] for c in ov_calls["calls"][calls_before:]]
    assert any(p.endswith("/users") for p in paths)
    assert any(p.endswith(f"/users/{ov_uid}/key") for p in paths)


@pytest.mark.parametrize(
    "field", ["tenant_id", "ov_role", "ov_user_id", "seed", "role_ids", "position_ids"]
)
async def test_fa_update_team_admin_forbidden_fields_403_zero_ov(
    test_client: TestClient,
    db: AsyncSession,
    make_tenant,
    make_user,
    login_headers,
    ov_calls,
    field: str,
) -> None:  # noqa: ANN001
    """team_admin 编辑本团队普通成员时，任何特权字段变更都 403 且零 OV 调用。"""
    tenant_a = await make_tenant()
    tenant_b = await make_tenant()
    _, _ta, headers = await _make_team_admin(db, make_user, make_tenant, login_headers, tenant=tenant_a)
    target_name = _u("member")
    target = await make_user(target_name, STRONG, tenant=tenant_a, ov_user_id=target_name, ov_role="user")

    if field == "role_ids":
        custom_role_id = await _ensure_role(db, f"ADMIN_{uuid.uuid4().hex[:6]}", "管理员")
        payload: dict = {"role_ids": [custom_role_id]}
    elif field == "position_ids":
        position_id = await _ensure_position(db)
        payload = {"position_ids": [position_id]}
    else:
        payload = {
            "tenant_id": {"tenant_id": tenant_b.id},
            "ov_role": {"ov_role": "team_admin"},
            "ov_user_id": {"ov_user_id": f"{target_name}-other"},
            "seed": {"seed": "team-admin-seed"},
        }[field]

    resp = test_client.put(f"/system/user/update/{target.id}", json=payload, headers=headers)
    assert resp.status_code == 403, resp.text
    assert resp.json()["msg"] == "团队管理员不能变更角色或团队"
    assert ov_calls["calls"] == []


async def test_fa_update_team_admin_base_fields_allowed(
    test_client: TestClient,
    db: AsyncSession,
    make_tenant,
    make_user,
    login_headers,
    ov_calls,
) -> None:  # noqa: ANN001
    """正向对照：team_admin 编辑本团队普通成员基础字段（含未变更岗位集合）成功且零 OV 调用。"""
    tenant = await make_tenant()
    _, _ta, headers = await _make_team_admin(db, make_user, make_tenant, login_headers, tenant=tenant)
    target_name = _u("member")
    target = await make_user(target_name, STRONG, tenant=tenant, ov_user_id=target_name, ov_role="user")
    position_id = await _ensure_position(db)
    db.add(UserPositionsModel(user_id=target.id, position_id=position_id))
    await db.commit()

    resp = test_client.put(
        f"/system/user/update/{target.id}",
        json={"name": "新名字", "email": "member@example.com", "position_ids": [position_id]},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["name"] == "新名字"
    assert data["email"] == "member@example.com"
    assert data["position_ids"] == [position_id]
    assert ov_calls["calls"] == []


# ---------------------------------------------------------------------------
# 7. 删除：已开通走 OV DELETE，本地未开通不触 OV
# ---------------------------------------------------------------------------


async def test_fa_delete_calls_ov_and_removes_local(
    test_client: TestClient,
    db: AsyncSession,
    make_tenant,
    make_user,
    auth_headers: dict[str, str],
    ov_calls,
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    account_id = tenant.ov_account_id
    name = _u("dele")
    target = await make_user(name, STRONG, tenant=tenant, ov_user_id=name, ov_role="user", ov_key="k-12345678")
    target_id = target.id
    role_id = await _ensure_role(db, "USER", "普通用户")
    db.add(UserRolesModel(user_id=target_id, role_id=role_id))
    await db.commit()

    ov_calls["responses"].append((200, {}))
    resp = test_client.request("DELETE", "/system/user/delete", json=[target_id], headers=auth_headers)
    assert resp.status_code == 200, resp.text
    assert ov_calls["calls"][0]["method"] == "DELETE"
    assert ov_calls["calls"][0]["path"] == f"/api/v1/admin/accounts/{account_id}/users/{name}"
    await db.rollback()
    assert (await db.scalars(select(UserModel).where(UserModel.id == target_id))).first() is None
    assert await _profile_of(db, target_id) is None
    roles_count = await db.scalar(select(func.count()).select_from(UserRolesModel).where(UserRolesModel.user_id == target_id))
    assert roles_count == 0

    local_name = _u("local")
    created = test_client.post(
        "/system/user/create",
        json={"username": local_name, "password": "Local#12345"},
        headers=auth_headers,
    )
    local_id = created.json()["data"]["id"]
    baseline = len(ov_calls["calls"])
    deleted = test_client.request("DELETE", "/system/user/delete", json=[local_id], headers=auth_headers)
    assert deleted.status_code == 200, deleted.text
    assert len(ov_calls["calls"]) == baseline
    await db.rollback()
    assert (await db.scalars(select(UserModel).where(UserModel.id == local_id))).first() is None


# ---------------------------------------------------------------------------
# 8. 重置密码与批量启停
# ---------------------------------------------------------------------------


async def test_fa_reset_password_and_batch_status(
    test_client: TestClient,
    db: AsyncSession,
    make_tenant,
    make_user,
    auth_headers: dict[str, str],
    login_headers,
    auth_factory,
    ov_calls,
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("pwuser")
    target = await make_user(name, STRONG, tenant=tenant, ov_user_id=name, ov_role="user", ov_key="k-12345678")
    target_id = target.id
    member_name = _u("kick")
    member = await make_user(member_name, STRONG, tenant=tenant, ov_user_id=member_name, ov_role="user")
    member_id = member.id
    member_headers = login_headers(member_name, STRONG)
    assert test_client.get("/ov_user/me", headers=member_headers).status_code == 200

    reset = test_client.put(
        f"/system/user/password/reset/{target_id}",
        json={"password": "NewPass#2026"},
        headers=auth_headers,
    )
    assert reset.status_code == 200, reset.text
    assert reset.json()["data"]["must_change_password"] is True
    await db.rollback()
    row = (await db.scalars(select(UserModel).where(UserModel.id == target_id))).one()
    assert await PwdUtil.averify_password("NewPass#2026", row.password) is True
    assert ov_calls["calls"] == []  # 重置密码不触 OV（regenerate_key=False）

    # 弱密码走桥接的 OV 语义 400
    from app.plugin.module_ov_user import fa_bridge

    weak_auth = auth_factory(1, username="root", is_superuser=True)
    with pytest.raises(CustomException) as exc_info:
        await fa_bridge.reset_password(None, weak_auth, db, target_id, "12345678", ip=None)
    assert exc_info.value.status_code == 400
    assert "至少两类" in exc_info.value.msg

    weak_http = test_client.put(
        f"/system/user/password/reset/{target_id}",
        json={"password": "12345678"},
        headers=auth_headers,
    )
    assert weak_http.status_code == 400
    assert weak_http.json()["msg"] == "密码需包含字母、数字、符号中的至少两类"

    # 批量停用：status=1 且踢出在线会话
    batch = test_client.patch(
        "/system/user/status/batch",
        json={"ids": [member_id], "status": 1},
        headers=auth_headers,
    )
    assert batch.status_code == 200, batch.text
    await db.rollback()
    row = (await db.scalars(select(UserModel).where(UserModel.id == member_id))).one()
    assert row.status == 1
    assert test_client.get("/ov_user/me", headers=member_headers).status_code == 401


# ---------------------------------------------------------------------------
# 9. 列表 / 详情：富化 OV 字段且永不泄露密钥
# ---------------------------------------------------------------------------


async def test_fa_list_redacts_key_and_enriches_fields(
    test_client: TestClient,
    db: AsyncSession,
    make_tenant,
    make_user,
    auth_headers: dict[str, str],
) -> None:  # noqa: ANN001
    tenant = await make_tenant(display_name="富化团队")
    name = _u("enrich")
    live_key = "ov-live-key-xyz-123"
    user = await make_user(name, STRONG, tenant=tenant, ov_user_id=name, ov_role="user", ov_key=live_key)

    listed = test_client.get(
        "/system/user/list",
        params={"page_no": 1, "page_size": 10, "username": name},
        headers=auth_headers,
    )
    assert listed.status_code == 200, listed.text
    assert live_key not in listed.text
    assert "ov_user_key_encrypted" not in listed.text
    items = [i for i in listed.json()["data"]["items"] if i["username"] == name]
    assert len(items) == 1
    item = items[0]
    assert item["tenant_id"] == tenant.id
    assert item["tenant_name"] == "富化团队"
    assert item["account_id"] == tenant.ov_account_id
    assert item["ov_user_id"] == name
    assert item["ov_role"] == "user"
    assert item["dashboard_role"] == "user"
    assert item["ov_provisioned"] is True
    assert item["has_ov_key"] is True
    assert item["key_state"] == "current"
    assert item["is_env_admin"] is False

    detail = test_client.get(f"/system/user/detail/{user.id}", headers=auth_headers)
    assert detail.status_code == 200, detail.text
    assert live_key not in detail.text
    assert "ov_user_key_encrypted" not in detail.text
    d = detail.json()["data"]
    assert d["tenant_id"] == tenant.id
    assert d["tenant_name"] == "富化团队"
    assert d["has_ov_key"] is True and d["key_state"] == "current"


# ---------------------------------------------------------------------------
# 10. 审计 / 操作日志不含明文口令与 key
# ---------------------------------------------------------------------------


async def test_fa_bridge_audit_no_secret(
    test_client: TestClient,
    db: AsyncSession,
    auth_headers: dict[str, str],
    make_tenant,
    ov_calls,
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("secret")
    password = "Create#Pass1"
    new_password = "Reset#Pass2"
    plain_key = "bridge-secret-key-123456"
    seed = "bridge-seed-secret-987654"
    ov_calls["responses"].extend([(200, {"user_id": name}), (200, {"key": plain_key})])

    created = test_client.post(
        "/system/user/create",
        json={"username": name, "password": password, "tenant_id": tenant.id, "seed": seed},
        headers=auth_headers,
    )
    assert created.status_code == 201, created.text
    assert seed not in created.text
    user_id = created.json()["data"]["id"]
    reset = test_client.put(
        f"/system/user/password/reset/{user_id}",
        json={"password": new_password},
        headers=auth_headers,
    )
    assert reset.status_code == 200, reset.text

    await db.rollback()
    audit_rows = (await db.scalars(select(AuditLog))).all()
    audit_blob = "\n".join((row.detail_json or "") + (row.target_id or "") for row in audit_rows)
    for secret in (password, new_password, plain_key, seed):
        assert secret not in audit_blob

    op_rows = (
        await db.scalars(select(OperationLogModel).where(OperationLogModel.request_path.like("/system/user/%")))
    ).all()
    op_blob = "\n".join((row.request_payload or "") + (row.response_json or "") for row in op_rows)
    for secret in (password, new_password, plain_key, seed):
        assert secret not in op_blob
    assert "******" in op_blob
    seed_payloads = [json.loads(row.request_payload) for row in op_rows if '"seed"' in (row.request_payload or "")]
    assert seed_payloads, "创建请求的操作日志应记录 seed 字段（脱敏后）"
    assert all(item["body"]["seed"] == "******" for item in seed_payloads)
