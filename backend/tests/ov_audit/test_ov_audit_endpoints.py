"""M9.4-5 审计端点：#30 ``GET /ov_audit/logs`` 的查询语义与三角色范围、#31 ``GET /ov_audit/ov`` 透传。"""

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.plugin.module_ov_audit.model import AuditLog
from app.plugin.module_ov_tenant.model import Tenant
from tests.ov_audit.conftest import AuditEnv

#: 审计行的时间基线（UTC 显式写库，与 M5 模型口径一致）
_T0 = datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC)
_T1 = _T0 + timedelta(hours=1)
_T2 = _T0 + timedelta(hours=2)

_ALL_ACTIONS_TEAM_A = {"user.create", "user.delete", "key.view", "tenant_x1", "tenantx2", "tenant.update", "tenant.sync", "tenant.delete"}


@pytest.fixture(scope="module")
def seeded_audit_rows(audit_env: AuditEnv, audit_accounts: dict) -> dict:
    """一次性写入跨团队 / 跨动作 / 三种 detail 形态的审计行；返回标签 → 行 id 的索引。"""
    suffix = uuid.uuid4().hex[:8]

    async def _make() -> dict[str, dict]:
        async with audit_env.session_factory() as db, db.begin():
            tenant_a_id = audit_accounts["tenant_a_id"]
            tenant_b = Tenant(ov_account_id=f"acme-b-{suffix}", admin_user_id="boss-b", display_name="审计团队B")
            db.add(tenant_b)
            await db.flush()
            labelled: list[tuple[str, AuditLog]] = [
                ("a_create", AuditLog(tenant_id=tenant_a_id, actor_name=f"alice-{suffix}", action="user.create", target_id=f"u1-{suffix}", detail_json=json.dumps({"note": "x"}), created_time=_T0, ip="10.0.0.1")),
                ("a_delete", AuditLog(tenant_id=tenant_a_id, actor_name=f"alice2-{suffix}", action="user.delete", target_id=f"u2-{suffix}", created_time=_T1)),
                ("a_keyview", AuditLog(tenant_id=tenant_a_id, actor_name=f"bob-{suffix}", action="key.view", created_time=_T2)),
                ("a_pct", AuditLog(tenant_id=tenant_a_id, actor_name=f"a%b-{suffix}", action="tenant_x1", created_time=_T0)),
                ("a_x", AuditLog(tenant_id=tenant_a_id, actor_name=f"axb-{suffix}", action="tenantx2", created_time=_T0)),
                ("a_badjson", AuditLog(tenant_id=tenant_a_id, actor_name=f"carol-{suffix}", action="tenant.update", detail_json="not-json", created_time=_T0)),
                ("a_listjson", AuditLog(tenant_id=tenant_a_id, actor_name=f"carol-{suffix}", action="tenant.sync", detail_json='["raw-list"]', created_time=_T1)),
                ("a_nulldetail", AuditLog(tenant_id=tenant_a_id, actor_name=f"carol-{suffix}", action="tenant.delete", detail_json=None, created_time=_T2)),
                ("noteam_keycopy", AuditLog(tenant_id=None, actor_name=f"deleted-actor-{suffix}", action="key.copy", created_time=_T0)),
                ("b_create", AuditLog(tenant_id=tenant_b.id, actor_name=f"dave-{suffix}", action="user.create", created_time=_T1)),
            ]
            db.add_all(row for _label, row in labelled)
            await db.flush()
            return {"ids": {label: row.id for label, row in labelled}, "tenant_b_id": tenant_b.id, "suffix": suffix}

    return asyncio.run(_make())


def _get_logs(client: TestClient, headers: dict[str, str], **params: object) -> httpx.Response:
    return client.get("/ov_audit/logs", headers=headers, params={k: v for k, v in params.items() if v is not None})


def test_logs_pagination_and_total(audit_env: AuditEnv, audit_accounts: dict, seeded_audit_rows: dict) -> None:
    """分页与 total：page/page_size 切片正确，total 恒为全量。"""
    client = audit_env.client
    headers = audit_accounts["admin_headers"]

    full = _get_logs(client, headers, page_size=100).json()["data"]
    assert full["total"] == 10, f"超管应见全部 10 行: {full['total']}"

    page1 = _get_logs(client, headers, page=1, page_size=5).json()["data"]
    page2 = _get_logs(client, headers, page=2, page_size=5).json()["data"]
    page3 = _get_logs(client, headers, page=3, page_size=5).json()["data"]
    assert len(page1["items"]) == 5 and len(page2["items"]) == 5 and page3["items"] == []
    assert page1["page"] == 1 and page1["page_size"] == 5 and page1["total"] == 10
    ids = {item["id"] for item in full["items"]}
    assert {item["id"] for item in page1["items"]} | {item["id"] for item in page2["items"]} == ids


def test_logs_action_prefix_and_actor_contains(audit_env: AuditEnv, audit_accounts: dict, seeded_audit_rows: dict) -> None:
    """``action`` 前缀匹配、``actor`` 包含匹配。"""
    client = audit_env.client
    suffix = seeded_audit_rows["suffix"]
    headers = audit_accounts["admin_headers"]

    items = _get_logs(client, headers, action="user").json()["data"]["items"]
    assert {item["action"] for item in items} == {"user.create", "user.delete"}

    items = _get_logs(client, headers, actor="ali").json()["data"]["items"]
    assert {f"alice-{suffix}", f"alice2-{suffix}"} <= {item["actor_name"] for item in items}
    assert all("ali" in item["actor_name"] for item in items)

    # actor 包含：carol 命中三行（update / sync / delete）
    items = _get_logs(client, headers, actor=f"carol-{suffix}").json()["data"]["items"]
    assert {item["action"] for item in items} == {"tenant.update", "tenant.sync", "tenant.delete"}


def test_logs_literals_not_like_wildcards(audit_env: AuditEnv, audit_accounts: dict, seeded_audit_rows: dict) -> None:
    """``%`` 与 ``_`` 按字面匹配（autoescape=True），不作为 LIKE 通配符。"""
    client = audit_env.client
    suffix = seeded_audit_rows["suffix"]
    headers = audit_accounts["admin_headers"]

    names = {item["actor_name"] for item in _get_logs(client, headers, actor=f"a%b-{suffix}").json()["data"]["items"]}
    assert names == {f"a%b-{suffix}"}, f"% 不得当通配符: {names}"

    actions = {item["action"] for item in _get_logs(client, headers, action="tenant_x").json()["data"]["items"]}
    assert actions == {"tenant_x1"}, f"_ 不得当通配符: {actions}"

    actions = {item["action"] for item in _get_logs(client, headers, action="tenantx").json()["data"]["items"]}
    assert "tenant_x1" not in actions and "tenantx2" in actions


def test_logs_time_boundary_inclusive(audit_env: AuditEnv, audit_accounts: dict, seeded_audit_rows: dict) -> None:
    """``start`` / ``end`` 边界（含等于）；带时区入参按 M5 口径归一到 UTC。"""
    client = audit_env.client
    ids = seeded_audit_rows["ids"]
    headers = audit_accounts["admin_headers"]

    at_start = {item["id"] for item in _get_logs(client, headers, start=_T1.isoformat()).json()["data"]["items"]}
    t1_rows = {ids["a_delete"], ids["a_listjson"], ids["b_create"]}
    t2_rows = {ids["a_keyview"], ids["a_nulldetail"]}
    assert t1_rows <= at_start and t2_rows <= at_start, "start=T1 应包含 T1 与 T2 的行"
    t0_rows = {ids["a_create"], ids["a_pct"], ids["a_x"], ids["a_badjson"], ids["noteam_keycopy"]}
    assert not (at_start & t0_rows), "T0 行不得出现在 start=T1 之后的结果里"

    window = {item["id"] for item in _get_logs(client, headers, start=_T1.isoformat(), end=_T1.isoformat()).json()["data"]["items"]}
    assert window == t1_rows, f"start=end=T1 恰好含 T1 行: {window} vs {t1_rows}"

    until_end = {item["id"] for item in _get_logs(client, headers, end=_T1.isoformat()).json()["data"]["items"]}
    assert not (until_end & {ids["a_keyview"], ids["a_nulldetail"]}), "end=T1 不得包含 T2 行"

    # 东八区表达同一时刻（10:00Z == 18:00+08:00）：归一到 UTC 后结果一致
    cst = timezone(timedelta(hours=8))
    aware = {item["id"] for item in _get_logs(client, headers, start=_T1.astimezone(cst).isoformat()).json()["data"]["items"]}
    assert aware == at_start
    # 不带时区的入参按 UTC 口径（与带时区 UTC 形态同结果）
    naive = {item["id"] for item in _get_logs(client, headers, start=_T1.replace(tzinfo=None).isoformat()).json()["data"]["items"]}
    assert naive == at_start


def test_logs_ordering_desc(audit_env: AuditEnv, audit_accounts: dict, seeded_audit_rows: dict) -> None:
    """创建时间降序、id 降序兜底（同刻行内按 id 倒序）。"""
    ids = seeded_audit_rows["ids"]
    items = _get_logs(audit_env.client, audit_accounts["admin_headers"], page_size=100).json()["data"]["items"]
    stamps = [item["created_at"] for item in items]
    assert stamps == sorted(stamps, reverse=True), f"created_at 应降序: {stamps}"
    # 同一时刻的行按 id 降序
    same_stamp = [item["id"] for item in items if item["created_at"] == stamps[0]]
    assert same_stamp == sorted(same_stamp, reverse=True)
    # T2 的两行排最前，T0 的行在最后
    assert {items[0]["id"], items[1]["id"]} == {ids["a_keyview"], ids["a_nulldetail"]}
    assert items[-1]["id"] in {ids["a_create"], ids["a_pct"], ids["a_x"], ids["a_badjson"], ids["noteam_keycopy"]}


def test_logs_scope_by_role(audit_env: AuditEnv, audit_accounts: dict, seeded_audit_rows: dict) -> None:
    """超管全量；团队管理员仅本团队；无团队非超管 403（业务文案）；普通用户 403「无权限操作」。"""
    client = audit_env.client
    ids = seeded_audit_rows["ids"]
    suffix = seeded_audit_rows["suffix"]

    admin = _get_logs(client, audit_accounts["admin_headers"], page_size=100).json()["data"]
    assert admin["total"] == 10
    assert {ids["noteam_keycopy"], ids["b_create"]} <= {item["id"] for item in admin["items"]}, "超管应见无团队行与团队 B 行"

    ta = _get_logs(client, audit_accounts["team_admin_headers"], page_size=100).json()["data"]
    assert ta["total"] == 8, f"团队管理员应只见本团队 8 行: {ta['total']}"
    assert {item["action"] for item in ta["items"]} == _ALL_ACTIONS_TEAM_A
    assert f"dave-{suffix}" not in {item["actor_name"] for item in ta["items"]}

    # 无团队非超管（持 ov:audit:query 权限点）：业务 403，文案不是「无权限操作」
    no_team = _get_logs(client, audit_accounts["noteam_headers"])
    assert no_team.status_code == 403
    assert no_team.json()["msg"] != "无权限操作"
    assert "团队" in no_team.json()["msg"]

    # 普通用户：权限点拒绝
    member = _get_logs(client, audit_accounts["member_headers"])
    assert member.status_code == 403
    assert member.json()["msg"] == "无权限操作"


def test_logs_detail_three_forms(audit_env: AuditEnv, audit_accounts: dict, seeded_audit_rows: dict) -> None:
    """``detail`` 容错解析：空值 → null；坏 JSON 或非对象内容 → {"_raw": 原串}；不得 500。"""
    ids = seeded_audit_rows["ids"]
    items = {item["id"]: item for item in _get_logs(audit_env.client, audit_accounts["admin_headers"], page_size=100).json()["data"]["items"]}
    assert items[ids["a_nulldetail"]]["detail"] is None
    assert items[ids["a_badjson"]]["detail"] == {"_raw": "not-json"}
    assert items[ids["a_listjson"]]["detail"] == {"_raw": '["raw-list"]'}
    assert items[ids["a_create"]]["detail"] == {"note": "x"}
    # 响应字段名沿用现网
    assert set(items[ids["a_create"]]) == {"id", "actor_user_id", "actor_name", "action", "target_type", "target_id", "detail", "ip", "created_at"}


def test_logs_page_size_validation(audit_env: AuditEnv, audit_accounts: dict) -> None:
    """``page_size=101`` → 422。"""
    resp = _get_logs(audit_env.client, audit_accounts["admin_headers"], page_size=101)
    assert resp.status_code == 422


def test_ov_passthrough_success(audit_env: AuditEnv, audit_accounts: dict) -> None:
    """#31：成功透传 OV ``GET /api/v1/console/audit`` 的响应体。"""
    import httpx as _httpx

    from app.plugin.module_ov_openviking.client import set_test_transport

    payload = {"logs": [{"id": "ov-1", "action": "session.create"}], "total": 1}

    def _handler(req: _httpx.Request) -> _httpx.Response:
        assert req.url.path == "/api/v1/console/audit"
        return _httpx.Response(200, json=payload)

    set_test_transport(_httpx.MockTransport(_handler))
    resp = audit_env.client.get("/ov_audit/ov", headers=audit_accounts["admin_headers"])
    assert resp.status_code == 200, resp.text[:300]
    body = resp.json()
    assert body["success"] is True and body["code"] == 0
    assert body["data"] == payload


def test_ov_passthrough_ov_503_maps_to_error_envelope(audit_env: AuditEnv, audit_accounts: dict) -> None:
    """#31：OV 返回 503 → FA 错误信封且 ``data.ov_status == 503``（全局处理器链路，不自行捕获）。"""
    import httpx as _httpx

    from app.plugin.module_ov_openviking.client import set_test_transport

    set_test_transport(_httpx.MockTransport(lambda req: _httpx.Response(503, json={"detail": "unavailable"})))
    resp = audit_env.client.get("/ov_audit/ov", headers=audit_accounts["admin_headers"])
    assert resp.status_code == 503, resp.text[:300]
    body = resp.json()
    assert body["success"] is False
    assert body["data"] == {"ov_status": 503}


def test_ov_passthrough_forbidden_for_team_admin_and_user(audit_env: AuditEnv, audit_accounts: dict) -> None:
    """#31：团队管理员与普通用户 403「无权限操作」（矩阵 ov:audit:ov admin 专属）。"""
    for key in ("team_admin_headers", "member_headers"):
        resp = audit_env.client.get("/ov_audit/ov", headers=audit_accounts[key])
        assert resp.status_code == 403, f"{key}: {resp.text[:200]}"
        assert resp.json()["msg"] == "无权限操作"


def test_logs_get_is_not_operation_logged(audit_env: AuditEnv, audit_accounts: dict, seeded_audit_rows: dict) -> None:
    """两个 GET 端点不进操作日志（FA 只记录写方法）。"""
    from app.modules.system.log.model import OperationLogModel

    async def _count() -> int:
        async with audit_env.session_factory() as db:
            rows = (await db.execute(select(OperationLogModel.id).where(OperationLogModel.request_path.contains("/ov_audit/")))).scalars().all()
            return len(rows)

    before = asyncio.run(_count())
    _get_logs(audit_env.client, audit_accounts["admin_headers"])
    audit_env.client.get("/ov_audit/ov", headers=audit_accounts["admin_headers"])
    assert asyncio.run(_count()) == before


@pytest.mark.parametrize(
    ("headers_key", "expected_status"),
    [("admin_headers", 200), ("team_admin_headers", 200), ("member_headers", 403)],
)
def test_logs_permission_matrix_parametrized(audit_env: AuditEnv, audit_accounts: dict, headers_key: str, expected_status: int) -> None:
    """#30 的三角色门禁速查（与 test_logs_scope_by_role 互为冗余防漂移）。"""
    resp = _get_logs(audit_env.client, audit_accounts[headers_key])
    assert resp.status_code == expected_status
