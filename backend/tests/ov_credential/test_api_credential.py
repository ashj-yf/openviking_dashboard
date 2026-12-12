"""M7 API 层：门禁接线、未绑 409、C3 响应体红线与审计（对账表 #26–#29）。

M9 播种前非超管在 FA 权限点门禁（``ov:credential:view``）一律 403（超管不受限），API 层
happy path 用「带 OV 身份的超管」触发——契约口径：超管按 ``is_superuser`` 放行、未绑 OV 409；
非超管的矩阵行为在服务层覆盖（``test_credential_service.py``）。

C3 硬红线的锁定方式：三个 POST 的 ``sys_operation_log.response_json`` 恒为 ``"{}"``
（``NoResponseBodyOperationLogRoute``），明文 key 不得出现在操作日志任何字段；GET 不在
``OPERATION_RECORD_METHOD`` 内、不产生操作日志。
"""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.system.log.model import OperationLogModel
from app.modules.system.user.model import UserModel
from app.plugin.module_ov_audit.model import AuditLog
from app.plugin.module_ov_tenant.model import Tenant
from app.plugin.module_ov_user.model import KeyRecord
from tests.ov_credential.conftest import TEST_ROOT_KEY

STRONG = "Passw0rd!"


def _u(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _operation_logs_for(test_client: TestClient, method: str, path_suffix: str) -> list[dict[str, Any]]:
    """取指定方法、路径后缀的操作日志（最新在前，最多 5 条；串行执行下最新一条即本次请求）。"""

    async def _query() -> list[dict[str, Any]]:
        from app.core.database import async_db_session

        async with async_db_session() as session:
            stmt = (
                select(OperationLogModel)
                .where(
                    OperationLogModel.request_method == method,
                    OperationLogModel.request_path.like(f"%{path_suffix}"),
                )
                .order_by(OperationLogModel.id.desc())
                .limit(5)
            )
            rows = (await session.execute(stmt)).scalars().all()
            return [
                {
                    "request_path": row.request_path,
                    "request_payload": row.request_payload,
                    "response_json": row.response_json,
                    "response_code": row.response_code,
                }
                for row in rows
            ]

    portal = test_client.portal
    assert portal is not None
    return portal.call(_query)


async def _audit_rows(db: AsyncSession, action: str, target_id: str) -> list[AuditLog]:
    return list(
        (await db.scalars(select(AuditLog).where(AuditLog.action == action, AuditLog.target_id == target_id))).all()
    )


@pytest.fixture
async def keyed_superuser(
    db: AsyncSession, make_tenant, make_user, login_headers
) -> tuple[UserModel, Tenant, dict[str, str]]:
    """建一个带 OV 身份与托管 key 的超管并真实登录——API 层 happy path 的调用者。

    契约：超管按 ``is_superuser`` 放行权限点（M9 播种前唯一能过门的会话）、未绑 OV 409；
    已绑定的超管即「已开通的平台管理员」，可读/揭露/重签自己的凭证。
    """
    tenant = await make_tenant()
    username = _u("chief")
    user = await make_user(
        username,
        STRONG,
        is_superuser=True,
        tenant=tenant,
        ov_user_id=username,
        ov_role="admin",
        ov_key="ov-admin-key-1234567890",
    )
    db.add(
        KeyRecord(tenant_id=tenant.id, user_id=user.id, ov_user_id=username, key_kind="admin", key_hint="ov-admin-")
    )
    await db.commit()
    return user, tenant, login_headers(username, STRONG)


# ---------------------------------------------------------------------------
# 门禁与路由形态
# ---------------------------------------------------------------------------


async def test_credentials_require_auth(test_client: TestClient) -> None:
    """现网 test_credentials_require_auth：四端点匿名一律 401。"""
    assert test_client.get("/ov_credential/").status_code == 401
    assert test_client.post("/ov_credential/reveal").status_code == 401
    assert test_client.post("/ov_credential/copy").status_code == 401
    assert test_client.post("/ov_credential/regenerate", json={}).status_code == 401


async def test_credential_endpoints_require_permission_pre_m9(
    test_client: TestClient, make_user, login_headers
) -> None:  # noqa: ANN001
    """M9 播种前非超管过不了 ``ov:credential:view`` 权限点门禁：四端点一律 403。

    现网的非超管自助语义在 M9 播种后恢复；本用例锁定权限装饰器接线（M6 同款纪律）。
    """
    username = _u("alice")
    await make_user(username, STRONG)
    headers = login_headers(username, STRONG)
    assert test_client.get("/ov_credential/", headers=headers).status_code == 403
    assert test_client.post("/ov_credential/reveal", headers=headers).status_code == 403
    assert test_client.post("/ov_credential/copy", headers=headers).status_code == 403
    assert test_client.post("/ov_credential/regenerate", json={}, headers=headers).status_code == 403


async def test_collection_route_accepts_both_slash_forms(
    test_client: TestClient, keyed_superuser
) -> None:  # noqa: ANN001
    """DEC-058 口径：``/ov_credential`` 307（保方法）重定向到 ``/ov_credential/``。"""
    redirect = test_client.get("/ov_credential", headers=keyed_superuser[2], follow_redirects=False)
    assert redirect.status_code == 307
    assert redirect.headers["location"].endswith("/ov_credential/")
    assert test_client.get("/ov_credential/", headers=keyed_superuser[2]).status_code == 200


async def test_openapi_surface(test_client: TestClient) -> None:
    spec = test_client.get("/openapi.json").json()
    expected = {
        "/ov_credential/",
        "/ov_credential/reveal",
        "/ov_credential/copy",
        "/ov_credential/regenerate",
    }
    assert expected <= set(spec["paths"])


# ---------------------------------------------------------------------------
# 未绑 OV 身份 409（契约：超管放行、未绑 409）
# ---------------------------------------------------------------------------


async def test_unbound_platform_admin_credentials_409(
    test_client: TestClient, auth_headers: dict[str, str]
) -> None:  # noqa: ANN001
    """现网 test_platform_admin_credentials_conflict 的 API 层：未绑 OV 身份的超管 409（三端点同口径）。"""
    r = test_client.get("/ov_credential/", headers=auth_headers)
    assert r.status_code == 409, r.text
    assert r.json()["msg"] == "该账号没有 OpenViking 身份"
    assert test_client.post("/ov_credential/reveal", headers=auth_headers).status_code == 409
    assert test_client.post("/ov_credential/regenerate", json={}, headers=auth_headers).status_code == 409


async def test_view_success_envelope(test_client: TestClient, keyed_superuser) -> None:  # noqa: ANN001
    """GET /ov_credential/ 成功信封：打码字段在、明文与密文不在。"""
    user, tenant, headers = keyed_superuser
    r = test_client.get("/ov_credential/", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["code"] == 0 and body["success"] is True
    data = body["data"]
    assert data["account_id"] == tenant.ov_account_id
    assert data["ov_user_id"] == user.username
    assert data["has_key"] is True
    assert data["key_masked"] == "ov-a" + "*" * 12 + "7890"
    assert data["key_hint"] == "ov-admin-"
    assert "ov-admin-key-1234567890" not in r.text
    assert "ov_user_key_encrypted" not in r.text


# ---------------------------------------------------------------------------
# reveal / copy / regenerate happy path（带 OV 身份的超管）
# ---------------------------------------------------------------------------


async def test_reveal_and_copy_return_plaintext_via_api(
    test_client: TestClient, db: AsyncSession, keyed_superuser
) -> None:  # noqa: ANN001
    user, tenant, headers = keyed_superuser
    r1 = test_client.post("/ov_credential/reveal", headers=headers)
    assert r1.status_code == 200, r1.text
    assert r1.json()["data"]["key"] == "ov-admin-key-1234567890"
    r2 = test_client.post("/ov_credential/copy", headers=headers)
    assert r2.status_code == 200, r2.text
    assert r2.json()["data"]["key"] == "ov-admin-key-1234567890"
    view_rows = await _audit_rows(db, "key.view", str(user.id))
    copy_rows = await _audit_rows(db, "key.copy", str(user.id))
    assert len(view_rows) == 1
    assert len(copy_rows) == 1
    assert view_rows[0].detail_json is None
    assert copy_rows[0].detail_json is None


async def test_regenerate_via_api_rotates(
    test_client: TestClient, db: AsyncSession, keyed_superuser, ov_calls
) -> None:  # noqa: ANN001
    """重签 happy path：新明文进响应、密文轮转、OV 路径与 seed 透传、审计 key.regenerate。"""
    user, tenant, headers = keyed_superuser
    ov_calls["responses"].append((200, {"key": "api-new-key-9876"}))
    r = test_client.post("/ov_credential/regenerate", json={"seed": "mine"}, headers=headers)
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["key"] == "api-new-key-9876"
    assert data["seed_used"] is True
    assert "ov-admin-key-1234567890" not in r.text  # 旧明文不随响应出现
    recs = (await db.scalars(select(KeyRecord).where(KeyRecord.user_id == user.id).order_by(KeyRecord.id))).all()
    assert [x.is_current for x in recs] == [False, True]
    assert ov_calls["calls"][0]["path"] == f"/api/v1/admin/accounts/{tenant.ov_account_id}/users/{user.username}/key"
    assert ov_calls["calls"][0]["body"] == {"seed": "mine"}
    rows = await _audit_rows(db, "key.regenerate", str(user.id))
    assert len(rows) == 1
    assert "api-new-key-9876" not in (rows[0].detail_json or "")


# ---------------------------------------------------------------------------
# 现网 test_e2e_provisioning 的凭证域步骤（M6 报告 §7.3 明文归 M7）
# ---------------------------------------------------------------------------


async def test_credential_lifecycle_password_change_and_disable(
    test_client: TestClient, make_tenant, make_user, login_headers, auth_headers: dict[str, str], ov_calls
) -> None:  # noqa: ANN001
    """现网 e2e 生命周期的凭证段：改密→取打码视图→自助重签→停用 401→启用恢复。

    M9 播种前非超管过不了 ``ov:credential:view`` 门禁，凭证调用者用带 OV 身份的超管（契约
    允许：超管按 ``is_superuser`` 放行）；停用 / 启用操作者用 session 级 admin 会话（M6 守卫
    不允许自助停用）。改密与停用均吊销全部会话（DEC-054），旧令牌立即 401。
    """
    tenant = await make_tenant()
    name = _u("carol")
    user = await make_user(
        name, STRONG, is_superuser=True, tenant=tenant, ov_user_id=name, ov_role="admin", ov_key="carol-key-12345678"
    )
    headers = login_headers(name, STRONG)

    # 改密 → 全部会话吊销 → 重新登录后凭证视图可用、打码非空
    changed = test_client.post(
        "/ov_user/change-password", json={"old_password": STRONG, "new_password": "Carol#abcde"}, headers=headers
    )
    assert changed.status_code == 200, changed.text
    assert test_client.get("/ov_credential/", headers=headers).status_code == 401  # 改密前的令牌已死
    headers = login_headers(name, "Carol#abcde")
    view = test_client.get("/ov_credential/", headers=headers)
    assert view.status_code == 200
    assert view.json()["data"]["key_masked"]  # 打码非空

    # 自助重签（现网 Q5：默认允许；seed 缺省）
    ov_calls["responses"].append((200, {"key": "rotated-key-87654321"}))
    rotated = test_client.post("/ov_credential/regenerate", json={}, headers=headers)
    assert rotated.status_code == 200, rotated.text
    assert rotated.json()["data"]["key"] == "rotated-key-87654321"

    # 停用 → 持旧令牌下一请求立即 401；启用 → 重新登录后恢复
    assert test_client.post(f"/ov_user/{user.id}/disable", headers=auth_headers).status_code == 200
    assert test_client.get("/ov_credential/", headers=headers).status_code == 401
    assert test_client.post(f"/ov_user/{user.id}/enable", headers=auth_headers).status_code == 200
    assert test_client.get("/ov_credential/", headers=login_headers(name, "Carol#abcde")).status_code == 200


# ---------------------------------------------------------------------------
# C3 硬红线：响应体不落 sys_operation_log；明文 key 不进操作日志
# ---------------------------------------------------------------------------


async def test_revealing_posts_never_log_response_body(
    test_client: TestClient, keyed_superuser, ov_calls
) -> None:  # noqa: ANN001
    """三个 POST 的操作日志：response_json 恒为 "{}"、请求体与响应字段无明文 key。

    reveal/copy 无请求体；regenerate 请求体只含 seed（非敏感键）。
    """
    _user, _tenant, headers = keyed_superuser
    for path in ["/ov_credential/reveal", "/ov_credential/copy"]:
        r = test_client.post(path, headers=headers)
        assert r.status_code == 200, r.text
        rows = _operation_logs_for(test_client, "POST", path)
        assert rows, f"{path} 未产生操作日志"
        latest = rows[0]
        assert latest["response_code"] == 200  # 请求确实成功，断言不空转
        assert latest["response_json"] == "{}"
        assert "ov-admin-key-1234567890" not in str(latest)

    ov_calls["responses"].append((200, {"key": "c3-new-key-4242"}))
    r = test_client.post("/ov_credential/regenerate", json={"seed": "mine"}, headers=headers)
    assert r.status_code == 200, r.text
    rows = _operation_logs_for(test_client, "POST", "/ov_credential/regenerate")
    assert rows
    latest = rows[0]
    assert latest["response_code"] == 200
    assert latest["response_json"] == "{}"
    assert "c3-new-key-4242" not in str(latest)  # 该请求签出的新明文
    assert "ov-admin-key-1234567890" not in str(latest)  # 旧明文


async def test_get_view_never_produces_operation_log(
    test_client: TestClient, keyed_superuser
) -> None:  # noqa: ANN001
    """GET 不触发 OperationLogRoute（OPERATION_RECORD_METHOD 不含 GET）。"""
    _user, _tenant, headers = keyed_superuser
    assert test_client.get("/ov_credential/", headers=headers).status_code == 200
    assert _operation_logs_for(test_client, "GET", "/ov_credential") == []


# ---------------------------------------------------------------------------
# 现网 test_keys_never_leak_across_read_endpoints 移植
# ---------------------------------------------------------------------------


async def test_keys_never_leak_across_read_endpoints(
    test_client: TestClient, db: AsyncSession, make_tenant, make_user, login_headers, auth_headers: dict[str, str]
) -> None:  # noqa: ANN001
    """Review Focus 1：列表 / 详情 / 打码视图中 grep 不到 user key 与 root key。"""
    tenant = await make_tenant()
    secret = "leak-check-key-1234567"
    await make_user(
        _u("boss"), STRONG, tenant=tenant, ov_user_id="boss", ov_role="admin", ov_key=secret
    )
    await make_user(
        _u("alice"), STRONG, tenant=tenant, ov_user_id="alice", ov_role="user", ov_key=secret
    )
    bodies: list[str] = []
    for path in ["/ov_user/", "/ov_tenant/", f"/ov_tenant/{tenant.id}"]:
        r = test_client.get(path, headers=auth_headers)
        assert r.status_code == 200, (path, r.status_code, r.text)
        bodies.append(r.text)
    # 打码视图本身：用带 OV 身份的超管取自己的凭证视图
    chief_name = _u("chief")
    await make_user(
        chief_name,
        STRONG,
        is_superuser=True,
        tenant=tenant,
        ov_user_id=chief_name,
        ov_role="admin",
        ov_key=secret,
    )
    r = test_client.get("/ov_credential/", headers=login_headers(chief_name, STRONG))
    assert r.status_code == 200
    bodies.append(r.text)
    for blob in bodies:
        assert secret not in blob
        assert TEST_ROOT_KEY not in blob
