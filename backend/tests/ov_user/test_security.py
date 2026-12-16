"""M6 安全红线：响应不含密文与明文 key、操作日志口令脱敏、审计不含口令或 key。"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.system.log.model import OperationLogModel
from app.plugin.module_ov_audit.model import AuditLog
from app.plugin.module_ov_user.model import OVUserProfile

STRONG = "Passw0rd!"


def _u(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


async def test_list_and_provision_responses_never_contain_key_material(
    test_client: TestClient, db: AsyncSession, make_tenant, make_user, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("alice")
    await make_user(name, STRONG, tenant=tenant, ov_user_id=name, ov_role="user", ov_key="ov-live-key-xyz")

    r_list = test_client.get("/ov_user", params={"keyword": name}, headers=auth_headers)
    assert r_list.status_code == 200
    assert "ov-live-key-xyz" not in r_list.text
    assert "ov_user_key_encrypted" not in r_list.text

    ov_calls["responses"].extend([(200, {"user_id": "n1"}), (200, {"key": "fresh-key-12345678"})])
    r_create = test_client.post(
        "/ov_user", json={"username": _u("new"), "password": "New#123456", "tenant_id": tenant.id}, headers=auth_headers
    )
    assert r_create.status_code == 201
    assert "fresh-key-12345678" not in r_create.text


async def test_profile_column_never_exposed_via_me(
    test_client: TestClient, db: AsyncSession, make_tenant, make_user, login_headers
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    name = _u("keyed")
    await make_user(name, STRONG, tenant=tenant, ov_user_id=name, ov_role="user", ov_key="ov-secret-key-77")
    profile = (
        await db.execute(select(OVUserProfile).where(OVUserProfile.ov_user_id == name))
    ).scalars().one()
    r = test_client.get("/ov_user/me", headers=login_headers(name, STRONG))
    assert r.status_code == 200
    assert "ov-secret-key-77" not in r.text
    assert profile.ov_user_key_encrypted not in r.text


async def test_operation_log_masks_passwords_on_user_endpoints(
    test_client: TestClient, db: AsyncSession, make_tenant, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    tenant = await make_tenant()
    plain = "Secret#9x8y"
    ov_calls["responses"].extend([(200, {"user_id": "op1"}), (200, {"key": "op-key-12345678"})])
    name = _u("oplog")
    r = test_client.post("/ov_user", json={"username": name, "password": plain, "tenant_id": tenant.id}, headers=auth_headers)
    assert r.status_code == 201

    rows = (
        (await db.execute(select(OperationLogModel).where(OperationLogModel.request_path == "/ov_user/")))
        .scalars()
        .all()
    )
    assert rows, "创建用户请求应落操作日志（集合路由 307 规范化后的最终路径）"
    payload = rows[-1].request_payload or ""
    assert plain not in payload
    assert "******" in payload
    # 响应体里也无明文 key
    assert "op-key-12345678" not in (rows[-1].response_json or "")


async def test_operation_log_masks_change_password_body(
    test_client: TestClient, db: AsyncSession, make_user, login_headers
) -> None:  # noqa: ANN001
    name = _u("cplog")
    await make_user(name, "OldPass#123")
    headers = login_headers(name, "OldPass#123")
    r = test_client.post(
        "/ov_user/change-password",
        json={"old_password": "OldPass#123", "new_password": "NewPass#456"},
        headers=headers,
    )
    assert r.status_code == 200
    rows = (
        (await db.execute(select(OperationLogModel).where(OperationLogModel.request_path == "/ov_user/change-password")))
        .scalars()
        .all()
    )
    assert rows
    payload = rows[-1].request_payload or ""
    assert "OldPass#123" not in payload and "NewPass#456" not in payload
    assert "******" in payload


async def test_audit_details_never_contain_password_or_key(
    test_client: TestClient, db: AsyncSession, make_tenant, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    """建用户 / 开通 / 重签全链后：审计表里没有任何口令或 key 值。"""
    tenant = await make_tenant()
    ov_calls["responses"].extend(
        [
            (200, {"user_id": "aud1"}),
            (200, {"key": "audit-key-12345678"}),
            (200, {"key": "rotated-key-87654321"}),
        ]
    )
    name = _u("aud")
    r0 = test_client.post("/ov_user", json={"username": name, "password": "Aud#12345", "tenant_id": tenant.id}, headers=auth_headers)
    assert r0.status_code == 201
    uid = r0.json()["data"]["id"]
    r1 = test_client.post(f"/ov_user/{uid}/regenerate-key", json={}, headers=auth_headers)
    assert r1.status_code == 200

    rows = (await db.scalars(select(AuditLog))).all()
    for row in rows:
        blob = (row.detail_json or "") + (row.target_type or "") + (row.target_id or "")
        assert "Aud#12345" not in blob
        assert "audit-key-12345678" not in blob
        assert "rotated-key-87654321" not in blob
