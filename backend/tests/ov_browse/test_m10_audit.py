"""M10.3 代看审计：``browse.impersonate`` 只在「代看他人 + OV 调用成功」时落一条。

- 本人访问零审计（含显式自指 id）；
- 代看他人且 OV 失败零审计；
- 字段齐全：action / actor / tenant_id（操作人所属团队）/ target_type="dashboard_user" /
  target_id=str(目标 user_id) / detail={"endpoint", "as_user_id"} / ip；
- detail 不含 key 材料；
- 三角色（超管 / 团队管理员 / 普通用户）两两组合的放行与拒绝矩阵。
"""

import asyncio
import json

import httpx
import pytest
from sqlalchemy import select

from app.plugin.module_ov_audit.model import AuditLog

ACTION = "browse.impersonate"
TARGET_TYPE = "dashboard_user"


def audit_rows(db_session, *, action: str = ACTION, target_id=None, actor_user_id=None):
    """按 action+target_id（+ 可选 actor）联合定位审计行（PG 专项口径同款）。"""

    async def _run():
        async with db_session() as db:
            stmt = select(AuditLog).where(AuditLog.action == action)
            if target_id is not None:
                stmt = stmt.where(AuditLog.target_id == str(target_id))
            if actor_user_id is not None:
                stmt = stmt.where(AuditLog.actor_user_id == actor_user_id)
            return list((await db.scalars(stmt)).all())

    return asyncio.run(_run())


def impersonate(client, headers: dict, target_id: int, endpoint: str = "/ov_browse/sessions"):
    query = f"as_user_id={target_id}"
    if endpoint.startswith("/ov_browse/content/"):
        query += "&uri=viking://user/x/file.txt"
    return client.get(f"{endpoint}?{query}", headers=headers)


def test_self_view_writes_no_audit(synced_client, accounts, ov_calls, db_session):
    ov_calls["responses"].append((200, {"status": "ok", "result": {}}))
    resp = impersonate(synced_client, accounts["member_a"].headers, accounts["member_a"].id)
    assert resp.status_code == 200
    assert audit_rows(db_session, target_id=accounts["member_a"].id, actor_user_id=accounts["member_a"].id) == []


def test_no_param_self_view_writes_no_audit(synced_client, accounts, ov_calls, db_session):
    ov_calls["responses"].append((200, {"status": "ok", "result": {}}))
    resp = synced_client.get("/ov_browse/sessions", headers=accounts["member_a"].headers)
    assert resp.status_code == 200
    assert audit_rows(db_session, actor_user_id=accounts["member_a"].id) == []


def test_impersonation_success_writes_one_audit_row(synced_client, accounts, ov_calls, db_session):
    actor, target = accounts["team_admin_a"], accounts["member_a"]
    ov_calls["responses"].append((200, {"status": "ok", "result": {"ok": 1}}))
    resp = impersonate(synced_client, actor.headers, target.id)
    assert resp.status_code == 200

    rows = audit_rows(db_session, target_id=target.id, actor_user_id=actor.id)
    assert len(rows) == 1
    row = rows[0]
    assert row.action == ACTION
    assert row.target_type == TARGET_TYPE
    assert row.target_id == str(target.id)
    assert row.actor_user_id == actor.id
    assert row.actor_name == actor.username
    assert row.tenant_id == actor.tenant_id, "tenant_id 取操作人所属团队"
    assert row.ip, "ip 取客户端 IP，不应为空"
    detail = json.loads(row.detail_json)
    assert detail == {"endpoint": "/ov_browse/sessions", "as_user_id": target.id}


def test_audit_detail_contains_no_key_material(synced_client, accounts, ov_calls, db_session):
    """全部 browse.impersonate 审计行扫描：任何字段不得含 key 材料（明文/密文片段）。"""
    rows = audit_rows(db_session)
    for row in rows:
        text = json.dumps(
            {
                "detail": row.detail_json,
                "target": row.target_id,
                "actor": row.actor_name,
                "tenant": row.tenant_id,
            },
            default=str,
        )
        for fragment in ("plain-key", "ov-key", "fernet", "gAAAA"):
            assert fragment not in text, f"审计行疑似含 key 材料: {fragment}"


def test_impersonation_failure_writes_no_audit(synced_client, accounts, ov_calls, db_session):
    actor, target = accounts["team_admin_a"], accounts["member_a"]
    before = len(audit_rows(db_session, target_id=target.id, actor_user_id=actor.id))
    ov_calls["responses"].append((500, {"error": "boom"}))
    resp = impersonate(synced_client, actor.headers, target.id)
    assert resp.status_code == 500
    assert len(audit_rows(db_session, target_id=target.id, actor_user_id=actor.id)) == before


def test_forbidden_impersonation_writes_no_audit(synced_client, accounts, ov_calls, db_session):
    actor, target = accounts["member_a"], accounts["member_b"]
    resp = impersonate(synced_client, actor.headers, target.id)
    assert resp.status_code == 403
    assert ov_calls["calls"] == [], "越权请求不得触达 OV"
    assert audit_rows(db_session, target_id=target.id, actor_user_id=actor.id) == []


@pytest.mark.parametrize(("actor_key", "target_key", "expected"), [
    # admin → 本人：无 OV 身份（.env 超管形态）→ 409，零审计
    ("admin", "admin", 409),
    ("admin", "team_admin_a", 200),
    ("admin", "member_a", 200),
    ("team_admin_a", "admin", 403),
    ("team_admin_a", "team_admin_a", 200),
    ("team_admin_a", "member_a", 200),
    ("team_admin_a", "member_b", 403),
    ("member_a", "admin", 403),
    ("member_a", "team_admin_a", 403),
    ("member_a", "member_b", 403),
    ("member_a", "member_a", 200),
])
def test_three_role_impersonation_matrix(
    synced_client, accounts, ov_calls, db_session, actor_key: str, target_key: str, expected: int
):
    """三角色 × 目标矩阵：放行写一条审计，拒绝/本人（含 409 无身份）零审计。"""
    actor, target = accounts[actor_key], accounts[target_key]
    before = len(audit_rows(db_session, target_id=target.id, actor_user_id=actor.id))
    if expected == 200:
        ov_calls["responses"].append((200, {"status": "ok", "result": {}}))
    resp = impersonate(synced_client, actor.headers, target.id)
    assert resp.status_code == expected
    after_rows = audit_rows(db_session, target_id=target.id, actor_user_id=actor.id)
    if expected == 200 and actor.id != target.id:
        assert len(after_rows) == before + 1
    else:
        assert len(after_rows) == before, "拒绝与本人访问都不得写审计"


def test_download_impersonation_audits_after_stream_opens(synced_client, accounts, ov_calls, make_stream, db_session):
    """下载端点的代看审计同样只在流成功打开后写（OV 4xx 时零审计）。"""
    actor, target = accounts["admin"], accounts["member_a"]
    before = len(audit_rows(db_session, target_id=target.id, actor_user_id=actor.id))

    ov_calls["responses"].append(
        httpx.Response(200, headers={"content-type": "application/octet-stream"}, stream=make_stream([b"x" * 10]))
    )
    resp = impersonate(
        synced_client, actor.headers, target.id, endpoint="/ov_browse/content/download"
    )
    assert resp.status_code == 200
    assert len(audit_rows(db_session, target_id=target.id, actor_user_id=actor.id)) == before + 1

    # OV 404：零审计
    ov_calls["responses"].append(httpx.Response(404, json={"error": "missing"}))
    resp = impersonate(
        synced_client, actor.headers, target.id, endpoint="/ov_browse/content/download"
    )
    assert resp.status_code == 404
    assert len(audit_rows(db_session, target_id=target.id, actor_user_id=actor.id)) == before + 1


def test_each_impersonated_call_writes_one_row(synced_client, accounts, ov_calls, db_session):
    """逐条审计：同一 actor 对同一 target 连续两次成功调用 → 行数恰好 +2。"""
    actor, target = accounts["admin"], accounts["member_a"]
    before = len(audit_rows(db_session, target_id=target.id, actor_user_id=actor.id))
    ov_calls["responses"].append((200, {"status": "ok", "result": {}}))
    ov_calls["responses"].append((200, {"status": "ok", "result": {}}))
    for _ in range(2):
        resp = impersonate(synced_client, actor.headers, target.id)
        assert resp.status_code == 200
    assert len(audit_rows(db_session, target_id=target.id, actor_user_id=actor.id)) == before + 2
