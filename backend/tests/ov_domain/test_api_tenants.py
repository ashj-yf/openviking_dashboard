"""M5.6 团队插件 6 个操作：状态码与信封、409 / 400 / 404、OV 错误透传与本地零写入、初始 team_admin、级联删除。

移植现网 ``tests/test_api_tenants.py`` 全部用例（对账表 #10–#15）：
现网 204 写接口改为 HTTP 200 + ``ResponseSchema[None]``，创建保持 201；RBAC 由 FA 权限点承担
（非超管无 ``ov:tenant:*`` 权限一律 403，权限种子在 M9 才授予角色）。
"""

import json
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ov_crypto import decrypt_secret
from app.modules.system.user.model import UserModel
from app.plugin.module_ov_audit.model import AuditLog
from app.plugin.module_ov_tenant import service as tenant_service
from app.plugin.module_ov_tenant.model import Tenant
from app.plugin.module_ov_user.model import KeyRecord, OVUserProfile
from app.utils.password_util import PwdUtil

ADMIN_PASSWORD = "Boss#12345"


def _account_id() -> str:
    return f"acme-{uuid.uuid4().hex[:10]}"


def _create_payload(account_id: str, **overrides) -> dict:  # noqa: ANN003 - 测试载荷
    """admin_username 带唯一后缀：测试库跨用例共享，sys_user.username 全局唯一。"""
    payload = {
        "account_id": account_id,
        "admin_user_id": "boss",
        "admin_username": f"bosslogin-{uuid.uuid4().hex[:8]}",
        "admin_password": ADMIN_PASSWORD,
        "display_name": "甲团队",
    }
    payload.update(overrides)
    return {k: v for k, v in payload.items() if v is not None}


async def _admin_user_id(db: AsyncSession) -> int:
    """根 conftest 的超管会话对应的 sys_user.id（审计断言用）。"""
    return (await db.scalars(select(UserModel.id).where(UserModel.username == "admin"))).one()


# ---------------------------------------------------------------------------
# 读侧：列表 / 详情 / 降级 / 404 / 匿名
# ---------------------------------------------------------------------------


async def test_tenant_routes_forbidden_for_non_admin(
    test_client: TestClient, make_tenant, make_user, login_headers
) -> None:  # noqa: ANN001
    """移植：team_admin / user 不能访问团队管理接口（FA 权限点门禁 → 403）。"""
    for role, ov_role in (("team_admin", "admin"), ("user", "user")):
        username = f"me-{role}-{uuid.uuid4().hex[:6]}"
        tenant = await make_tenant()
        await make_user(username, "Passw0rd!", tenant=tenant, ov_user_id=username, ov_role=ov_role)
        headers = login_headers(username, "Passw0rd!")
        r = test_client.get("/ov_tenant", headers=headers)
        assert r.status_code == 403
        body = r.json()
        assert body["success"] is False and body["code"] == 403


async def test_list_tenants_api(
    test_client: TestClient, auth_headers: dict[str, str], db: AsyncSession, make_tenant, make_user
) -> None:  # noqa: ANN001
    """移植：列表信封聚合本地用户数，不含 OV 聚合区。"""
    account = _account_id()
    tenant = await make_tenant(account, display_name="甲")
    suffix = uuid.uuid4().hex[:6]
    await make_user(f"a1-{suffix}", "Passw0rd!", tenant=tenant, ov_user_id=f"a1-{suffix}", ov_role="user")
    r = test_client.get("/ov_tenant", headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["code"] == 0 and body["success"] is True
    items = [i for i in body["data"] if i["account_id"] == account]
    assert len(items) == 1
    item = items[0]
    assert item["user_count"] == 1
    assert item["display_name"] == "甲"
    assert item["admin_user_id"] == "boss"
    assert item["id"] == tenant.id
    assert "ov_account" not in item  # 列表项不含 OV 聚合区


async def test_detail_api_degrades_200(
    test_client: TestClient, auth_headers: dict[str, str], make_tenant, ov_calls
) -> None:  # noqa: ANN001
    """移植：三个 OV 区块逐一失败时降级，整体仍 200 并写入 ov_error。"""
    account = _account_id()
    tenant = await make_tenant(account)
    ov_calls["responses"].extend([(502, {"detail": "bad"})] * 3)
    r = test_client.get(f"/ov_tenant/{tenant.id}", headers=auth_headers)
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["account_id"] == account
    assert data["ov_account"] is None
    assert data["configuration"] is None
    assert data["settings"] is None
    assert data["ov_error"]


async def test_detail_api_404(test_client: TestClient, auth_headers: dict[str, str]) -> None:
    r = test_client.get("/ov_tenant/99999999", headers=auth_headers)
    assert r.status_code == 404
    body = r.json()
    assert body["success"] is False and body["msg"] == "团队不存在"


async def test_anonymous_rejected(test_client: TestClient) -> None:
    assert test_client.get("/ov_tenant").status_code == 401


async def test_collection_routes_accept_both_slash_forms(test_client: TestClient, auth_headers: dict[str, str]) -> None:
    """集合路由的可达性（控制器裁定前的实现口径，见 controller.py 顶部说明）：

    path="/") 注册为 /ov_tenant/，不带尾斜杠的 /ov_tenant 由 Starlette 307 重定向
    （保留方法与请求体）；两种形式最终都可达。
    """
    redirect = test_client.get("/ov_tenant", headers=auth_headers, follow_redirects=False)
    assert redirect.status_code == 307
    assert redirect.headers["location"].endswith("/ov_tenant/")
    assert test_client.get("/ov_tenant/", headers=auth_headers).status_code == 200


# ---------------------------------------------------------------------------
# 创建：全链 / 初始 team_admin / 无 key / 查重 / OV 失败零写入 / seed
# ---------------------------------------------------------------------------


async def test_create_tenant_full_chain(
    test_client: TestClient, auth_headers: dict[str, str], db: AsyncSession, ov_calls
) -> None:  # noqa: ANN001
    """移植：创建全链——OV 调用契约、信封、审计、无明文泄漏。"""
    account = _account_id()
    payload = _create_payload(account)
    ov_calls["responses"].append((200, {"account_id": account, "admin_key": "ak-secret-1234"}))
    r = test_client.post("/ov_tenant", json=payload, headers=auth_headers)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["code"] == 0 and body["success"] is True and body["status_code"] == 201
    data = body["data"]
    assert data["account_id"] == account
    assert data["admin_user_id"] == "boss"
    assert data["team_admin_username"] == payload["admin_username"]
    assert data["key_provisioned"] is True
    assert data["team_admin_id"] > 0

    call = ov_calls["calls"][0]
    assert call["method"] == "POST"
    assert call["path"] == "/api/v1/admin/accounts"
    assert call["body"]["account_id"] == account
    assert call["body"]["admin_user_id"] == "boss"
    assert call["authorization"].startswith("Bearer ")
    assert call["authorization"].split(" ", 1)[1] not in str(call["body"])

    # 响应不得泄漏初始密码与 key
    assert "ak-secret-1234" not in r.text
    assert ADMIN_PASSWORD not in r.text

    tenant = (await db.scalars(select(Tenant).where(Tenant.ov_account_id == account))).one()
    assert tenant.display_name == "甲团队"
    # 审计行 tenant_id 取操作者团队（超管为 None，DEC-033/DEC-038）；按 action + target_id 取回
    create_log = (
        await db.scalars(select(AuditLog).where(AuditLog.action == "tenant.create", AuditLog.target_id == account))
    ).one()
    user_create_log = (
        await db.scalars(
            select(AuditLog).where(AuditLog.action == "user.create", AuditLog.target_id == str(data["team_admin_id"]))
        )
    ).one()
    assert {create_log.action, user_create_log.action} == {"tenant.create", "user.create"}
    assert create_log.actor_user_id == await _admin_user_id(db)  # 操作人是平台 admin，不是 anonymous
    assert json.loads(user_create_log.detail_json)["source"] == "tenant_init_admin"


async def test_created_team_admin_is_activated_and_key_stored(
    test_client: TestClient, auth_headers: dict[str, str], db: AsyncSession, ov_calls
) -> None:  # noqa: ANN001
    """移植：初始 team_admin 启用、须改密、OV 角色与身份正确、密文可解、key_records 只存 hint。"""
    account = _account_id()
    full_key = "ak-x0001-7c92-4f5a0-8b21"  # 非重复模式，前 8 位可稳定辨识
    ov_calls["responses"].append((200, {"account_id": account, "admin": {"key": full_key}}))
    r = test_client.post("/ov_tenant", json=_create_payload(account), headers=auth_headers)
    assert r.status_code == 201
    team_admin_id = r.json()["data"]["team_admin_id"]

    user = (await db.scalars(select(UserModel).where(UserModel.id == team_admin_id))).one()
    profile = (await db.scalars(select(OVUserProfile).where(OVUserProfile.user_id == user.id))).one()
    tenant_id = (await db.scalars(select(Tenant.id).where(Tenant.ov_account_id == account))).one()
    assert user.status == 0  # 启用：初始 team_admin 允许先登录改密
    assert PwdUtil.verify_password(ADMIN_PASSWORD, user.password) is True  # pbkdf2 校验
    assert profile.must_change_password is True
    assert profile.ov_role == "admin"
    assert profile.ov_user_id == "boss"
    assert profile.tenant_id == tenant_id
    assert profile.ov_user_key_encrypted is not None
    assert decrypt_secret(profile.ov_user_key_encrypted) == full_key
    assert profile.key_synced_at is not None

    rec = (await db.scalars(select(KeyRecord).where(KeyRecord.user_id == user.id))).one()
    assert rec.is_current is True
    assert rec.key_kind == "admin"
    assert rec.key_hint == full_key[:8]
    assert len(rec.key_hint) == 8
    assert full_key not in rec.key_hint  # 8 位 hint 容不下完整 key
    assert full_key not in r.text


async def test_create_tenant_without_admin_key_marks_pending(
    test_client: TestClient, auth_headers: dict[str, str], db: AsyncSession, ov_calls
) -> None:  # noqa: ANN001
    """移植：OV 响应没有 key → key_provisioned=False，不留密文与记录。"""
    account = _account_id()
    ov_calls["responses"].append((200, {"account_id": account}))  # 响应里没有 key
    r = test_client.post("/ov_tenant", json=_create_payload(account), headers=auth_headers)
    assert r.status_code == 201
    data = r.json()["data"]
    assert data["key_provisioned"] is False
    team_admin_id = data["team_admin_id"]
    profile = (await db.scalars(select(OVUserProfile).where(OVUserProfile.user_id == team_admin_id))).one()
    assert profile.ov_user_key_encrypted is None
    assert profile.key_synced_at is None
    assert (await db.scalars(select(KeyRecord).where(KeyRecord.user_id == team_admin_id))).all() == []


async def test_create_tenant_duplicate_local_blocked(
    test_client: TestClient, auth_headers: dict[str, str], db: AsyncSession, make_tenant, make_user, ov_calls
) -> None:  # noqa: ANN001
    """移植：account_id 重复本地拦截，不触达 OV；登录名重复同样 409。"""
    account = _account_id()
    await make_tenant(account)
    r = test_client.post(
        "/ov_tenant",
        json=_create_payload(account, admin_username=f"boss2-{uuid.uuid4().hex[:8]}"),
        headers=auth_headers,
    )
    assert r.status_code == 409
    body = r.json()
    assert body["success"] is False and body["msg"] == "团队 account_id 已存在"
    assert ov_calls["calls"] == []  # 本地重复不触达 OV

    # 登录名已存在（任意 sys_user 同名，含无团队用户）
    suffix = uuid.uuid4().hex[:8]
    await make_user(f"taken-{suffix}", "Passw0rd!")
    other = _account_id()
    r2 = test_client.post("/ov_tenant", json=_create_payload(other, admin_username=f"taken-{suffix}"), headers=auth_headers)
    assert r2.status_code == 409
    assert r2.json()["msg"] == "登录名已存在"
    assert ov_calls["calls"] == []


async def test_create_tenant_ov_conflict_passthrough(
    test_client: TestClient, auth_headers: dict[str, str], db: AsyncSession, ov_calls
) -> None:  # noqa: ANN001
    """移植：OV 拒绝时错误透传，本地零写入。"""
    account = _account_id()
    payload = _create_payload(account)
    ov_calls["responses"].append((409, {"detail": "account exists"}))
    r = test_client.post("/ov_tenant", json=payload, headers=auth_headers)
    assert r.status_code == 409
    body = r.json()
    assert body["success"] is False
    assert body["data"] == {"ov_status": 409}
    assert (await db.scalars(select(Tenant).where(Tenant.ov_account_id == account))).all() == []  # OV 失败本地零写入
    assert (
        await db.scalars(select(UserModel).where(UserModel.username == payload["admin_username"]))
    ).all() == []
    assert (await db.scalars(select(OVUserProfile).join(Tenant, OVUserProfile.tenant_id == Tenant.id).where(Tenant.ov_account_id == account))).all() == []
    assert (await db.scalars(select(KeyRecord).join(Tenant, KeyRecord.tenant_id == Tenant.id).where(Tenant.ov_account_id == account))).all() == []


async def test_seed_passthrough_but_not_audited(
    test_client: TestClient, auth_headers: dict[str, str], db: AsyncSession, ov_calls
) -> None:  # noqa: ANN001
    """移植：seed 原样透传给 OV，但不出现在审计里。"""
    account = _account_id()
    ov_calls["responses"].append((200, {"account_id": account, "admin_key": "ak-01234567"}))
    r = test_client.post(
        "/ov_tenant",
        json=_create_payload(account, seed="deterministic-seed-value"),
        headers=auth_headers,
    )
    assert r.status_code == 201
    assert ov_calls["calls"][0]["body"]["seed"] == "deterministic-seed-value"
    logs = (await db.scalars(select(AuditLog))).all()
    blob = " ".join(log.detail_json or "" for log in logs)
    assert "deterministic-seed-value" not in blob


async def test_create_tenant_local_failure_compensates(
    test_client: TestClient,
    auth_headers: dict[str, str],
    db: AsyncSession,
    ov_calls,
    monkeypatch,
) -> None:  # noqa: ANN001
    """修复轮 1（评审 Important / DEC-058）：OV 成功后的本地写失败统一走补偿语义。

    OV 调用成功 mock、本地写（初始 team_admin）抛 DB 异常 → 断言 500 补偿文案、
    请求事务回滚无半成品行、fail 审计经独立会话落库。
    """
    account = _account_id()
    payload = _create_payload(account)
    ov_calls["responses"].append((200, {"account_id": account, "admin_key": "ak-compensation-key"}))

    async def _boom(*args, **kwargs):  # noqa: ANN002, ANN003 - 模拟本地落库 DB 异常
        raise IntegrityError("INSERT INTO sys_user ...", {}, Exception("db down"))

    monkeypatch.setattr(tenant_service, "create_initial_team_admin", _boom)
    r = test_client.post("/ov_tenant", json=payload, headers=auth_headers)
    assert r.status_code == 500, r.text
    body = r.json()
    assert body["success"] is False
    assert body["msg"] == "OpenViking 账户已创建但本地记录失败，请在列表执行同步补偿"
    # OV 确实被成功调用过
    assert [c for c in ov_calls["calls"] if c["method"] == "POST" and c["path"] == "/api/v1/admin/accounts"]
    # 无半成品行：请求事务随异常回滚，本地零写入
    assert (await db.scalars(select(Tenant).where(Tenant.ov_account_id == account))).all() == []
    assert (await db.scalars(select(UserModel).where(UserModel.username == payload["admin_username"]))).all() == []
    # fail 审计经独立会话落库（不受请求事务回滚影响）
    log = (
        await db.scalars(select(AuditLog).where(AuditLog.action == "tenant.create.fail", AuditLog.target_id == account))
    ).one()
    assert log.target_type == "tenant"


async def test_create_tenant_with_63_char_admin_username(
    test_client: TestClient, auth_headers: dict[str, str], db: AsyncSession, ov_calls
) -> None:  # noqa: ANN001
    """修复轮 1（DEC-058 ②A）：sys_user.name 放宽到 64——63 字符登录名建团队必须成功。

    SQLite 不强制 varchar 长度（新旧宽度都能过）；该用例的强制力在 PostgreSQL 上
    （旧 String(32) 会触发 StringDataRightTruncation，新宽度落库成功）。
    """
    account = _account_id()
    long_name = "u" * 63  # String(64) 容量内；旧 String(32) 在 PG 上必溢出
    payload = _create_payload(account, admin_username=long_name)
    ov_calls["responses"].append((200, {"account_id": account, "admin_key": "ak-0123456789abcdef"}))
    r = test_client.post("/ov_tenant", json=payload, headers=auth_headers)
    assert r.status_code == 201, r.text
    user = (await db.scalars(select(UserModel).where(UserModel.username == long_name))).one()
    assert user.name == long_name
    profile = (await db.scalars(select(OVUserProfile).where(OVUserProfile.user_id == user.id))).one()
    assert profile.ov_role == "admin"


# ---------------------------------------------------------------------------
# 编辑 / 同步
# ---------------------------------------------------------------------------


async def test_patch_api_updates_local_fields_only(
    test_client: TestClient, auth_headers: dict[str, str], db: AsyncSession, make_tenant, ov_calls
) -> None:  # noqa: ANN001
    """移植：PATCH 只改本地 display_name / remark，审计 tenant.update。"""
    account = _account_id()
    tenant = await make_tenant(account)
    r = test_client.patch(
        f"/ov_tenant/{tenant.id}",
        json={"display_name": "新名", "remark": "备注"},
        headers=auth_headers,
    )
    assert r.status_code == 200
    body = r.json()
    assert body["code"] == 0 and body["success"] is True
    assert body["data"]["display_name"] == "新名"
    assert body["data"]["remark"] == "备注"
    assert ov_calls["calls"] == []  # 不触达 OV
    refreshed = (await db.scalars(select(Tenant).where(Tenant.id == tenant.id))).one()
    assert refreshed.display_name == "新名"
    # 审计 tenant_id 是操作者团队（DEC-033/038，超管为 None），按 action+target_id 定位
    log = (
        await db.scalars(
            select(AuditLog).where(AuditLog.action == "tenant.update", AuditLog.target_id == account)
        )
    ).one()
    assert log.target_type == "tenant"


async def test_patch_api_404(test_client: TestClient, auth_headers: dict[str, str]) -> None:
    r = test_client.patch("/ov_tenant/99999999", json={"display_name": "x"}, headers=auth_headers)
    assert r.status_code == 404


async def test_sync_api_reports_differences(
    test_client: TestClient,
    auth_headers: dict[str, str],
    db: AsyncSession,
    make_tenant,
    make_user,
    ov_calls,
) -> None:  # noqa: ANN001
    """移植：以 OV 用户列表校准本地映射，只报告差异、不自动建账。"""
    account = _account_id()
    tenant = await make_tenant(account)
    suffix = uuid.uuid4().hex[:6]
    await make_user(f"alice-{suffix}", "Passw0rd!", tenant=tenant, ov_user_id=f"alice-{suffix}", ov_role="user")
    ov_calls["responses"].append(
        (200, {"users": [{"user_id": f"alice-{suffix}", "role": "user"}, {"user_id": "ghost", "role": "admin"}]})
    )
    r = test_client.post(f"/ov_tenant/{tenant.id}/sync", headers=auth_headers)
    assert r.status_code == 200
    report = r.json()["data"]
    assert report["account_id"] == account
    assert report["ov_user_count"] == 2
    assert report["local_user_count"] == 1
    assert report["matched"] == 1
    assert [u["ov_user_id"] for u in report["missing_local"]] == ["ghost"]
    assert report["missing_local"][0]["ov_role"] == "admin"
    assert report["extra_local"] == []
    synced = (await db.scalars(select(Tenant).where(Tenant.id == tenant.id))).one()
    assert synced.synced_at is not None
    profiles = (await db.scalars(select(OVUserProfile).where(OVUserProfile.tenant_id == tenant.id))).all()
    assert len(profiles) == 1  # 只报告差异，不自动建账


async def test_sync_api_404(test_client: TestClient, auth_headers: dict[str, str]) -> None:
    r = test_client.post("/ov_tenant/99999999/sync", headers=auth_headers)
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# 删除：确认守卫 / 级联清理与审计 / OV 拒绝
# ---------------------------------------------------------------------------


async def test_delete_tenant_requires_confirm(
    test_client: TestClient, auth_headers: dict[str, str], make_tenant
) -> None:  # noqa: ANN001
    """移植：confirm 为假 → 400。"""
    tenant = await make_tenant()
    r = test_client.request("DELETE", f"/ov_tenant/{tenant.id}", json={}, headers=auth_headers)
    assert r.status_code == 400
    assert r.json()["msg"] == "请确认删除操作"


async def test_delete_tenant_404(test_client: TestClient, auth_headers: dict[str, str]) -> None:
    r = test_client.request("DELETE", "/ov_tenant/99999999", json={"confirm": True}, headers=auth_headers)
    assert r.status_code == 404


async def test_delete_tenant_cascades_and_audits(
    test_client: TestClient,
    auth_headers: dict[str, str],
    db: AsyncSession,
    make_tenant,
    make_user,
    ov_calls,
) -> None:  # noqa: ANN001
    """移植 + DEC-034：确认后先删 OV 账户，成功后物理删除本地记录并级联清理成员账号。"""
    account = _account_id()
    tenant = await make_tenant(account)
    suffix = uuid.uuid4().hex[:6]
    victim = await make_user(f"alice-{suffix}", "Passw0rd!", tenant=tenant, ov_user_id=f"alice-{suffix}", ov_role="user")
    db.add(KeyRecord(tenant_id=tenant.id, user_id=victim.id, ov_user_id=f"alice-{suffix}", key_kind="user", key_hint="k" * 8))
    await db.commit()
    ov_calls["responses"].append((200, {}))
    r = test_client.request("DELETE", f"/ov_tenant/{tenant.id}", json={"confirm": True}, headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["code"] == 0 and body["success"] is True and body["data"] is None  # 原 204 → 200 + 空信封
    assert [c for c in ov_calls["calls"] if c["method"] == "DELETE"][0]["path"] == f"/api/v1/admin/accounts/{account}"
    # 共享测试库：所有断言按本团队 ID 作用域化
    assert (await db.scalars(select(Tenant).where(Tenant.id == tenant.id))).all() == []
    assert (await db.scalars(select(OVUserProfile).where(OVUserProfile.tenant_id == tenant.id))).all() == []
    assert (await db.scalars(select(KeyRecord).where(KeyRecord.tenant_id == tenant.id))).all() == []
    # 团队成员的 sys_user 行物理删除（DEC-034；现网 dashboard_users 级联删除的等价物）
    assert (await db.scalars(select(UserModel).where(UserModel.id == victim.id))).all() == []
    log = (
        await db.scalars(select(AuditLog).where(AuditLog.action == "tenant.delete", AuditLog.target_id == account))
    ).one()
    assert json.loads(log.detail_json)["user_count"] == 1
    assert log.actor_name == "admin"


async def test_delete_tenant_ov_refused_local_untouched(
    test_client: TestClient,
    auth_headers: dict[str, str],
    db: AsyncSession,
    make_tenant,
    make_user,
    ov_calls,
) -> None:  # noqa: ANN001
    """移植：OV 拒绝删除 → 错误透传，团队与成员保持原状，fail 审计已落库。"""
    account = _account_id()
    tenant = await make_tenant(account)
    suffix = uuid.uuid4().hex[:6]
    victim = await make_user(f"alice-{suffix}", "Passw0rd!", tenant=tenant, ov_user_id=f"alice-{suffix}", ov_role="user")
    ov_calls["responses"].append((403, {"detail": "forbidden"}))
    r = test_client.request("DELETE", f"/ov_tenant/{tenant.id}", json={"confirm": True}, headers=auth_headers)
    assert r.status_code == 403
    body = r.json()
    assert body["success"] is False
    assert body["data"] == {"ov_status": 403}
    assert (await db.scalars(select(Tenant).where(Tenant.id == tenant.id))).one() is not None
    assert (await db.scalars(select(UserModel).where(UserModel.id == victim.id))).one() is not None
    fail_log = (
        await db.scalars(
            select(AuditLog).where(AuditLog.action == "tenant.delete.fail", AuditLog.target_id == account)
        )
    ).one()
    assert fail_log.target_id == account
