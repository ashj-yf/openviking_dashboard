"""BRW 代理路由（B1）：RBAC 矩阵、代看审计、错误映射、参数白名单与 key 纪律。

契约源：backend/tests/fixtures/openapi-v0.5.4.json（数据面端点 method/params/body
以该快照为准）。OV 层经 httpx.MockTransport 注入（对齐 conftest ov_mock 风格）。
"""
import json

import httpx
import pytest
from sqlalchemy import select

from app.models import AuditLog


# ---------------------------------------------------------------------------
# 夹具：OV 请求探针（记录 method/path/params/body/auth 头）+ 用户世界
# ---------------------------------------------------------------------------


@pytest.fixture
def ov_probe(ov_mock):
    """记录全部 OV 请求并允许逐用例自定义响应。

    state["respond"](req) 返回 httpx.Response；默认返回 v0.5.4 包络成功。
    """
    state: dict = {"calls": [], "respond": None}

    def _default(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "ok", "result": {"echo": True}})

    state["respond"] = _default

    def _handler(req: httpx.Request) -> httpx.Response:
        try:
            body = json.loads(req.content) if req.content else None
        except Exception:
            body = None
        state["calls"].append(
            {
                "method": req.method,
                "path": req.url.path,
                "params": dict(req.url.params),
                "body": body,
                "authorization": req.headers.get("authorization", ""),
                "account": req.headers.get("x-openviking-account", ""),
                "ov_user": req.headers.get("x-openviking-user", ""),
            }
        )
        return state["respond"](req)

    ov_mock["handler"] = _handler
    return state


async def make_world(make_tenant, make_user) -> dict:
    """两团队用户世界：alice/bob（t1）、carol（t2）、dave 无 key、erin 无 OV 身份。"""
    t1 = await make_tenant("acct-one")
    t2 = await make_tenant("acct-two")
    return {
        "alice": await make_user(
            "alice", "Passw0rd!", "user", tenant=t1,
            ov_user_id="ov-alice", ov_key="ALICE-KEY-SECRET-0001",
        ),
        "bob": await make_user(
            "bob", "Passw0rd!", "user", tenant=t1,
            ov_user_id="ov-bob", ov_key="BOB-KEY-SECRET-0002",
        ),
        "carol": await make_user(
            "carol", "Passw0rd!", "user", tenant=t2,
            ov_user_id="ov-carol", ov_key="CAROL-KEY-SECRET-0003",
        ),
        "dave": await make_user(
            "dave", "Passw0rd!", "user", tenant=t1, ov_user_id="ov-dave"
        ),
        "erin": await make_user("erin", "Passw0rd!", "user", tenant=t1),
        "frank": await make_user(
            "frank", "Passw0rd!", "user", tenant=t1,
            ov_user_id="ov-frank", ov_key="FRANK-KEY-SECRET-0004",
            is_active=False,
        ),
        "ta": await make_user("ta-one", "Passw0rd!", "team_admin", tenant=t1),
        "admin": await make_user("rootadmin", "Admin#12345", "admin"),
    }


# ---------------------------------------------------------------------------
# RBAC 矩阵与视角
# ---------------------------------------------------------------------------


async def test_user_self_view_uses_retained_key_and_unwraps_envelope(
    client, ov_probe, make_tenant, make_user, auth_headers
):
    users = await make_world(make_tenant, make_user)
    r = await client.get("/api/v1/browse/skills", headers=auth_headers(users["alice"]))
    assert r.status_code == 200, r.text
    # 包络剥壳：前端只见内层 result
    assert r.json() == {"echo": True}
    call = ov_probe["calls"][0]
    assert call["method"] == "GET"
    assert call["path"] == "/api/v1/skills"
    assert call["authorization"] == "Bearer ALICE-KEY-SECRET-0001"
    assert call["account"] == "acct-one"
    assert call["ov_user"] == "ov-alice"
    # key 明文不出现在任何响应
    assert "ALICE-KEY-SECRET-0001" not in r.text


async def test_no_as_user_id_means_self(client, ov_probe, make_tenant, make_user, auth_headers):
    users = await make_world(make_tenant, make_user)
    r = await client.get("/api/v1/browse/skills", headers=auth_headers(users["bob"]))
    assert r.status_code == 200
    assert ov_probe["calls"][0]["ov_user"] == "ov-bob"


async def test_user_explicit_self_id_proxies_successfully(
    client, ov_probe, db, make_tenant, make_user, auth_headers
):
    """F1 API 级：user 传 ?as_user_id=自己的 id 成功代理（等同本人，零审计）。"""
    users = await make_world(make_tenant, make_user)
    r = await client.get(
        "/api/v1/browse/skills",
        params={"as_user_id": users["alice"].id},
        headers=auth_headers(users["alice"]),
    )
    assert r.status_code == 200, r.text
    assert r.json() == {"echo": True}
    call = ov_probe["calls"][0]
    assert call["authorization"] == "Bearer ALICE-KEY-SECRET-0001"
    assert call["ov_user"] == "ov-alice"
    rows = (
        await db.scalars(select(AuditLog).where(AuditLog.action == "browse.impersonate"))
    ).all()
    assert rows == []


async def test_user_cannot_impersonate_others(client, make_tenant, make_user, auth_headers):
    users = await make_world(make_tenant, make_user)
    for target in (users["bob"], users["carol"]):
        r = await client.get(
            "/api/v1/browse/skills",
            params={"as_user_id": target.id},
            headers=auth_headers(users["alice"]),
        )
        assert r.status_code == 403, r.text


async def test_team_admin_impersonates_same_tenant_only(
    client, make_tenant, make_user, auth_headers
):
    users = await make_world(make_tenant, make_user)
    r = await client.get(
        "/api/v1/browse/skills",
        params={"as_user_id": users["bob"].id},
        headers=auth_headers(users["ta"]),
    )
    assert r.status_code == 200, r.text
    r = await client.get(
        "/api/v1/browse/skills",
        params={"as_user_id": users["carol"].id},
        headers=auth_headers(users["ta"]),
    )
    assert r.status_code == 403


async def test_admin_impersonates_any_tenant(
    client, ov_probe, make_tenant, make_user, auth_headers
):
    users = await make_world(make_tenant, make_user)
    for target in (users["bob"], users["carol"]):
        r = await client.get(
            "/api/v1/browse/skills",
            params={"as_user_id": target.id},
            headers=auth_headers(users["admin"]),
        )
        assert r.status_code == 200, r.text
    # 两次代看分别命中 bob（t1）与 carol（t2）的留存身份
    assert ov_probe["calls"][0]["ov_user"] == "ov-bob"
    assert ov_probe["calls"][1]["ov_user"] == "ov-carol"


async def test_admin_impersonation_hits_target_identity(
    client, ov_probe, make_tenant, make_user, auth_headers
):
    users = await make_world(make_tenant, make_user)
    r = await client.get(
        "/api/v1/browse/skills",
        params={"as_user_id": users["carol"].id},
        headers=auth_headers(users["admin"]),
    )
    assert r.status_code == 200
    call = ov_probe["calls"][0]
    assert call["authorization"] == "Bearer CAROL-KEY-SECRET-0003"
    assert call["account"] == "acct-two"
    assert call["ov_user"] == "ov-carol"


async def test_as_user_id_unknown_returns_404(client, make_tenant, make_user, auth_headers):
    users = await make_world(make_tenant, make_user)
    r = await client.get(
        "/api/v1/browse/skills",
        params={"as_user_id": 99999},
        headers=auth_headers(users["admin"]),
    )
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# 目标用户异常（409 语义）
# ---------------------------------------------------------------------------


async def test_target_without_ov_identity_409(client, make_tenant, make_user, auth_headers):
    users = await make_world(make_tenant, make_user)
    r = await client.get(
        "/api/v1/browse/skills",
        params={"as_user_id": users["erin"].id},
        headers=auth_headers(users["admin"]),
    )
    assert r.status_code == 409


async def test_target_inactive_409(client, make_tenant, make_user, auth_headers):
    users = await make_world(make_tenant, make_user)
    r = await client.get(
        "/api/v1/browse/skills",
        params={"as_user_id": users["frank"].id},
        headers=auth_headers(users["admin"]),
    )
    assert r.status_code == 409


async def test_target_without_key_409_no_key_leak(client, make_tenant, make_user, auth_headers):
    users = await make_world(make_tenant, make_user)
    r = await client.get(
        "/api/v1/browse/skills",
        params={"as_user_id": users["dave"].id},
        headers=auth_headers(users["admin"]),
    )
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "OV_KEY_MISSING"
    assert "KEY-SECRET" not in r.text


# ---------------------------------------------------------------------------
# 代理透传：各端点 method/params/body 对齐 fixtures
# ---------------------------------------------------------------------------


async def test_skill_detail_params_forwarded(client, ov_probe, make_tenant, make_user, auth_headers):
    users = await make_world(make_tenant, make_user)
    r = await client.get(
        "/api/v1/browse/skills/my-skill",
        params={"include_content": True, "include_files": True, "level": 2},
        headers=auth_headers(users["alice"]),
    )
    assert r.status_code == 200, r.text
    call = ov_probe["calls"][0]
    assert call["path"] == "/api/v1/skills/my-skill"
    assert call["params"]["include_content"] == "true"
    assert call["params"]["include_files"] == "true"
    assert call["params"]["level"] == "2"


async def test_fs_tree_uri_and_level_limit(client, ov_probe, make_tenant, make_user, auth_headers):
    users = await make_world(make_tenant, make_user)
    r = await client.get(
        "/api/v1/browse/fs/tree",
        params={"uri": "viking://resources"},
        headers=auth_headers(users["alice"]),
    )
    assert r.status_code == 200, r.text
    call = ov_probe["calls"][0]
    assert call["path"] == "/api/v1/fs/tree"
    assert call["params"]["uri"] == "viking://resources"
    assert call["params"]["level_limit"] == "2"


async def test_fs_tree_rejects_non_viking_uri(client, make_tenant, make_user, auth_headers):
    users = await make_world(make_tenant, make_user)
    r = await client.get(
        "/api/v1/browse/fs/tree",
        params={"uri": "/etc/passwd"},
        headers=auth_headers(users["alice"]),
    )
    assert r.status_code == 422


async def test_fs_ls_stat_attrs_forward_uri(client, ov_probe, make_tenant, make_user, auth_headers):
    users = await make_world(make_tenant, make_user)
    headers = auth_headers(users["alice"])
    for endpoint in ("fs/ls", "fs/stat", "fs/attrs"):
        r = await client.get(
            f"/api/v1/browse/{endpoint}",
            params={"uri": "viking://user/u1"},
            headers=headers,
        )
        assert r.status_code == 200, r.text
        call = ov_probe["calls"][-1]
        assert call["path"] == f"/api/v1/{endpoint}"
        assert call["params"]["uri"] == "viking://user/u1"


async def test_fs_ls_missing_uri_422(client, make_tenant, make_user, auth_headers):
    users = await make_world(make_tenant, make_user)
    r = await client.get("/api/v1/browse/fs/ls", headers=auth_headers(users["alice"]))
    assert r.status_code == 422


async def test_content_read_ok(client, ov_probe, make_tenant, make_user, auth_headers):
    users = await make_world(make_tenant, make_user)
    r = await client.get(
        "/api/v1/browse/content/read",
        params={"uri": "viking://user/u1/notes.md", "offset": 0, "limit": 100, "raw": True},
        headers=auth_headers(users["alice"]),
    )
    assert r.status_code == 200, r.text
    call = ov_probe["calls"][0]
    assert call["path"] == "/api/v1/content/read"
    assert call["params"]["uri"] == "viking://user/u1/notes.md"
    assert call["params"]["offset"] == "0"
    assert call["params"]["limit"] == "100"
    assert call["params"]["raw"] == "true"


async def test_content_read_over_1mb_413(client, ov_probe, make_tenant, make_user, auth_headers):
    users = await make_world(make_tenant, make_user)
    big = "x" * (1024 * 1024 + 64)
    ov_probe["respond"] = lambda req: httpx.Response(
        200, json={"status": "ok", "result": {"content": big}}
    )
    r = await client.get(
        "/api/v1/browse/content/read",
        params={"uri": "viking://user/u1/big.bin"},
        headers=auth_headers(users["alice"]),
    )
    assert r.status_code == 413


async def test_content_download_stream_passthrough(
    client, ov_probe, make_tenant, make_user, auth_headers
):
    users = await make_world(make_tenant, make_user)
    payload = b"PK\x03\x04-fake-bytes"
    ov_probe["respond"] = lambda req: httpx.Response(
        200, content=payload, headers={"content-type": "application/pdf"}
    )
    r = await client.get(
        "/api/v1/browse/content/download",
        params={"uri": "viking://user/u1/report.pdf"},
        headers=auth_headers(users["alice"]),
    )
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith("attachment")
    assert "report.pdf" in r.headers["content-disposition"]
    assert r.content == payload
    call = ov_probe["calls"][0]
    assert call["path"] == "/api/v1/content/download"
    assert call["params"]["uri"] == "viking://user/u1/report.pdf"


async def test_sessions_endpoints_forward_paths(
    client, ov_probe, make_tenant, make_user, auth_headers
):
    users = await make_world(make_tenant, make_user)
    headers = auth_headers(users["alice"])
    expectations = [
        ("/api/v1/browse/sessions", "/api/v1/sessions"),
        ("/api/v1/browse/sessions/s1", "/api/v1/sessions/s1"),
        ("/api/v1/browse/sessions/s1/context", "/api/v1/sessions/s1/context"),
        ("/api/v1/browse/sessions/s1/tool-results", "/api/v1/sessions/s1/tool-results"),
    ]
    for browse_path, ov_path in expectations:
        r = await client.get(browse_path, headers=headers)
        assert r.status_code == 200, r.text
        assert ov_probe["calls"][-1]["path"] == ov_path


async def test_search_find_whitelist_forwarded(client, ov_probe, make_tenant, make_user, auth_headers):
    users = await make_world(make_tenant, make_user)
    body = {
        "query": "部署说明",
        "limit": 5,
        "score_threshold": 0.5,
        "filter": {"kind": "doc"},
        "tags": ["ops"],
        "level": 1,
        "read_content": True,
    }
    r = await client.post(
        "/api/v1/browse/search/find", json=body, headers=auth_headers(users["alice"])
    )
    assert r.status_code == 200, r.text
    call = ov_probe["calls"][0]
    assert call["method"] == "POST"
    assert call["path"] == "/api/v1/search/find"
    assert call["body"] == body


async def test_search_find_unknown_field_422(client, make_tenant, make_user, auth_headers):
    users = await make_world(make_tenant, make_user)
    r = await client.post(
        "/api/v1/browse/search/find",
        json={"query": "q", "evil_field": 1},
        headers=auth_headers(users["alice"]),
    )
    assert r.status_code == 422


async def test_search_find_missing_query_422(client, make_tenant, make_user, auth_headers):
    users = await make_world(make_tenant, make_user)
    r = await client.post(
        "/api/v1/browse/search/find", json={"limit": 3}, headers=auth_headers(users["alice"])
    )
    assert r.status_code == 422


async def test_search_grep_forwarded(client, ov_probe, make_tenant, make_user, auth_headers):
    users = await make_world(make_tenant, make_user)
    body = {"pattern": "TODO", "uri": "viking://user/u1", "case_insensitive": True}
    r = await client.post(
        "/api/v1/browse/search/grep", json=body, headers=auth_headers(users["alice"])
    )
    assert r.status_code == 200, r.text
    call = ov_probe["calls"][0]
    assert call["method"] == "POST"
    assert call["path"] == "/api/v1/search/grep"
    assert call["body"]["pattern"] == "TODO"
    assert call["body"]["uri"] == "viking://user/u1"
    assert call["body"]["case_insensitive"] is True


async def test_search_grep_missing_uri_422(client, make_tenant, make_user, auth_headers):
    users = await make_world(make_tenant, make_user)
    r = await client.post(
        "/api/v1/browse/search/grep", json={"pattern": "p"}, headers=auth_headers(users["alice"])
    )
    assert r.status_code == 422


async def test_search_grep_non_viking_uri_422(client, make_tenant, make_user, auth_headers):
    users = await make_world(make_tenant, make_user)
    r = await client.post(
        "/api/v1/browse/search/grep",
        json={"pattern": "p", "uri": "/home"},
        headers=auth_headers(users["alice"]),
    )
    assert r.status_code == 422


async def test_search_glob_forwarded(client, ov_probe, make_tenant, make_user, auth_headers):
    users = await make_world(make_tenant, make_user)
    body = {"pattern": "**/*.md", "uri": "viking://resources", "node_limit": 64}
    r = await client.post(
        "/api/v1/browse/search/glob", json=body, headers=auth_headers(users["alice"])
    )
    assert r.status_code == 200, r.text
    call = ov_probe["calls"][0]
    assert call["method"] == "POST"
    assert call["path"] == "/api/v1/search/glob"
    assert call["body"] == body


async def test_search_glob_missing_pattern_422(client, make_tenant, make_user, auth_headers):
    users = await make_world(make_tenant, make_user)
    r = await client.post(
        "/api/v1/browse/search/glob",
        json={"uri": "viking://resources"},
        headers=auth_headers(users["alice"]),
    )
    assert r.status_code == 422


# ---------------------------------------------------------------------------
# OV 错误映射：{detail, ov_status}
# ---------------------------------------------------------------------------


async def test_ov_error_maps_to_detail_and_ov_status(
    client, ov_probe, make_tenant, make_user, auth_headers
):
    users = await make_world(make_tenant, make_user)
    ov_probe["respond"] = lambda req: httpx.Response(403, text="key invalid")
    r = await client.get("/api/v1/browse/skills", headers=auth_headers(users["alice"]))
    assert r.status_code == 403
    body = r.json()
    assert body["detail"] == "key invalid"
    assert body["ov_status"] == 403


async def test_download_ov_error_maps_to_detail_and_ov_status(
    client, ov_probe, make_tenant, make_user, auth_headers
):
    users = await make_world(make_tenant, make_user)
    ov_probe["respond"] = lambda req: httpx.Response(404, text="no such uri")
    r = await client.get(
        "/api/v1/browse/content/download",
        params={"uri": "viking://user/u1/none.bin"},
        headers=auth_headers(users["alice"]),
    )
    assert r.status_code == 404
    body = r.json()
    assert body["detail"] == "no such uri"
    assert body["ov_status"] == 404


# ---------------------------------------------------------------------------
# 代看审计
# ---------------------------------------------------------------------------


async def test_impersonation_success_audited(
    client, db, make_tenant, make_user, auth_headers
):
    users = await make_world(make_tenant, make_user)
    r = await client.get(
        "/api/v1/browse/skills",
        params={"as_user_id": users["bob"].id},
        headers=auth_headers(users["admin"]),
    )
    assert r.status_code == 200
    rows = (
        await db.scalars(select(AuditLog).where(AuditLog.action == "browse.impersonate"))
    ).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.actor_user_id == users["admin"].id
    assert row.target_type == "dashboard_user"
    assert row.target_id == str(users["bob"].id)
    detail = json.loads(row.detail_json)
    assert detail["endpoint"] == "/api/v1/browse/skills"
    assert detail["as_user_id"] == users["bob"].id


async def test_impersonation_audited_per_call(
    client, db, make_tenant, make_user, auth_headers
):
    users = await make_world(make_tenant, make_user)
    headers = auth_headers(users["ta"])
    for path in ("/api/v1/browse/skills", "/api/v1/browse/sessions"):
        r = await client.get(path, params={"as_user_id": users["bob"].id}, headers=headers)
        assert r.status_code == 200
    rows = (
        await db.scalars(select(AuditLog).where(AuditLog.action == "browse.impersonate"))
    ).all()
    assert len(rows) == 2
    assert {json.loads(r.detail_json)["endpoint"] for r in rows} == {
        "/api/v1/browse/skills",
        "/api/v1/browse/sessions",
    }


async def test_self_view_not_audited(client, db, make_tenant, make_user, auth_headers):
    users = await make_world(make_tenant, make_user)
    r = await client.get("/api/v1/browse/skills", headers=auth_headers(users["alice"]))
    assert r.status_code == 200
    rows = (
        await db.scalars(select(AuditLog).where(AuditLog.action == "browse.impersonate"))
    ).all()
    assert rows == []


async def test_impersonation_failure_not_audited(
    client, db, make_tenant, make_user, auth_headers
):
    """OV 调用失败时不应产生代看审计（审计只在成功调用后逐条记录）。"""
    users = await make_world(make_tenant, make_user)
    r = await client.get(
        "/api/v1/browse/skills",
        params={"as_user_id": users["dave"].id},  # 无 key → 409，未到 OV 调用
        headers=auth_headers(users["admin"]),
    )
    assert r.status_code == 409
    rows = (
        await db.scalars(select(AuditLog).where(AuditLog.action == "browse.impersonate"))
    ).all()
    assert rows == []
