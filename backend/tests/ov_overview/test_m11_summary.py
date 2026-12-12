"""M11.2 ``GET /ov_overview/summary``（对账表 #32）。

角色矩阵与降级规则沿用现网 ``overview_service.build_summary``：

- 平台管理员：``tenant_count`` = tenants 行数；``users_*`` = 全部有团队的 OV 用户；
  ``ov_summary`` / ``ov_health`` 原样透传；分节失败降级 None 并把消息用「；」拼进 ``ov_error``；
- 团队管理员：``tenant_count`` 恒 null、``ov_summary`` 恒 null 且**不发** dashboard-summary
  请求；``users_*`` 收窄到本团队；无所属团队时三个计数为 0（不是 403）；
- 普通用户（无 ``ov:overview:summary`` 权限点）：403「无权限操作」。
"""

import asyncio
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.modules.system.user.model import UserModel
from app.plugin.module_ov_openviking.client import set_test_transport
from app.plugin.module_ov_tenant.model import Tenant
from app.plugin.module_ov_user.model import OVUserProfile
from tests.ov_overview.conftest import ModuleEnv

_DASHBOARD_SUMMARY = "/api/v1/console/dashboard/summary"
_DEBUG_HEALTH = "/api/v1/debug/health"


def _section_transport(routes: dict[str, httpx.Response]) -> tuple[httpx.MockTransport, list[str]]:
    """按路径分发响应的测试传输层：返回 (transport, 请求路径记录)。缺省路径返回 200 空对象。"""
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return routes.get(request.url.path, httpx.Response(200, json={}))

    return httpx.MockTransport(handler), calls


def _default_transport() -> tuple[httpx.MockTransport, list[str]]:
    return _section_transport({_DASHBOARD_SUMMARY: httpx.Response(200, json={}), _DEBUG_HEALTH: httpx.Response(200, json={})})


def _db_truth(env: ModuleEnv, tenant_id: int | None) -> dict[str, int]:
    """库内真实计数：tenant_id=None 表示全部团队（平台管理员口径）。"""

    async def _run() -> dict[str, int]:
        async with env.session_factory() as db:
            where = () if tenant_id is None else (OVUserProfile.tenant_id == tenant_id,)
            stmt = (
                select(UserModel.status, UserModel.is_deleted, func.count())
                .select_from(OVUserProfile)
                .join(UserModel, UserModel.id == OVUserProfile.user_id)
                .where(OVUserProfile.tenant_id.isnot(None), *where)
                .group_by(UserModel.status, UserModel.is_deleted)
            )
            rows = (await db.execute(stmt)).all()
        total = sum(int(count) for _, _, count in rows)
        active = sum(int(count) for status, deleted, count in rows if status == 0 and not deleted)
        return {"total": total, "active": active, "disabled": total - active}

    return asyncio.run(_run())


def _tenant_count(env: ModuleEnv) -> int:
    async def _run() -> int:
        async with env.session_factory() as db:
            return await db.scalar(select(func.count()).select_from(Tenant)) or 0

    return asyncio.run(_run())


# ---------------------------------------------------------------------------
# 平台管理员
# ---------------------------------------------------------------------------


def test_admin_summary_full(synced_env: ModuleEnv, synced_client: TestClient, accounts: dict) -> None:
    """平台管理员：tenant_count = tenants 行数；users_* 与库内计数一致；OV 两分节原样透传。"""
    transport, calls = _default_transport()
    set_test_transport(transport)

    resp = synced_client.get("/ov_overview/summary", headers=accounts["admin_headers"])
    assert resp.status_code == 200, resp.text
    envelope = resp.json()
    assert envelope["code"] == 0 and envelope["success"] is True
    data = envelope["data"]
    truth = _db_truth(synced_env, None)
    assert data["tenant_count"] == _tenant_count(synced_env)
    assert data["users_total"] == truth["total"]
    assert data["users_active"] == truth["active"]
    assert data["users_disabled"] == truth["disabled"]
    assert data["ov_summary"] == {}
    assert data["ov_health"] == {}
    assert data["ov_error"] is None
    assert _DASHBOARD_SUMMARY in calls and _DEBUG_HEALTH in calls


def test_admin_summary_both_sections_fail_message_order_fixed(synced_client: TestClient, accounts: dict) -> None:
    """两个 OV 分节都失败：200、两个分节降级 null、ov_error 用「；」拼接且顺序固定（summary 在前）。"""
    transport, _calls = _section_transport(
        {
            _DASHBOARD_SUMMARY: httpx.Response(500, text="OV summary down"),
            _DEBUG_HEALTH: httpx.Response(503, text="OV health down"),
        }
    )
    set_test_transport(transport)

    resp = synced_client.get("/ov_overview/summary", headers=accounts["admin_headers"])
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["ov_summary"] is None
    assert data["ov_health"] is None
    assert data["ov_error"] == "OV summary down；OV health down"


def test_admin_summary_partial_failure_keeps_other_section(synced_client: TestClient, accounts: dict) -> None:
    """summary 失败而 health 成功：ov_error 只含前者的消息，health 分节照常。"""
    transport, _calls = _section_transport(
        {
            _DASHBOARD_SUMMARY: httpx.Response(500, text="OV summary down"),
            _DEBUG_HEALTH: httpx.Response(200, json={"healthy": True}),
        }
    )
    set_test_transport(transport)

    data = synced_client.get("/ov_overview/summary", headers=accounts["admin_headers"]).json()["data"]
    assert data["ov_summary"] is None
    assert data["ov_health"] == {"healthy": True}
    assert data["ov_error"] == "OV summary down"


# ---------------------------------------------------------------------------
# 团队管理员
# ---------------------------------------------------------------------------


def test_team_admin_summary_narrowed_to_own_team(synced_env: ModuleEnv, synced_client: TestClient, accounts: dict) -> None:
    """团队管理员：tenant_count=null、ov_summary=null 且不发 dashboard-summary 请求、计数收窄本团队。"""
    transport, calls = _default_transport()
    set_test_transport(transport)

    resp = synced_client.get("/ov_overview/summary", headers=accounts["team_admin_a_headers"])
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["tenant_count"] is None
    assert data["ov_summary"] is None
    assert data["ov_health"] == {}
    assert data["ov_error"] is None
    assert _DASHBOARD_SUMMARY not in calls, "team_admin 不得触发 dashboard-summary 网络调用"
    assert _DEBUG_HEALTH in calls

    truth_a = _db_truth(synced_env, accounts["tenant_a_id"])
    truth_all = _db_truth(synced_env, None)
    assert data["users_total"] == truth_a["total"] < truth_all["total"]
    assert data["users_active"] == truth_a["active"]
    assert data["users_disabled"] == truth_a["disabled"]


def test_team_admin_without_tenant_counts_zero(synced_client: TestClient, accounts: dict) -> None:
    """没有团队的团队管理员：三个计数都是 0（不是 403），OV health 分节照常。"""
    transport, calls = _default_transport()
    set_test_transport(transport)

    resp = synced_client.get("/ov_overview/summary", headers=accounts["team_admin_no_tenant_headers"])
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["tenant_count"] is None
    assert data["users_total"] == 0
    assert data["users_active"] == 0
    assert data["users_disabled"] == 0
    assert data["ov_summary"] is None
    assert data["ov_health"] == {}
    assert _DASHBOARD_SUMMARY not in calls


def test_team_admin_counts_exclude_other_team(synced_env: ModuleEnv, synced_client: TestClient, accounts: dict) -> None:
    """团队 A 管理员的计数不含团队 B：两团队各自建若干启用与停用用户后逐格核对。"""
    suffix = uuid.uuid4().hex[:6]
    before_a = _db_truth(synced_env, accounts["tenant_a_id"])
    before_b = _db_truth(synced_env, accounts["tenant_b_id"])

    async def _seed() -> None:
        async with synced_env.session_factory() as db, db.begin():
            tenant_a_id = accounts["tenant_a_id"]
            tenant_b_id = accounts["tenant_b_id"]

            async def _member(username: str, tenant_id: int | None, *, status: int, deleted: bool = False) -> None:
                user = UserModel(
                    username=username,
                    password="x-not-loginable",
                    name=username,
                    is_superuser=False,
                    status=status,
                    is_deleted=deleted,
                )
                db.add(user)
                await db.flush()
                db.add(OVUserProfile(user_id=user.id, tenant_id=tenant_id, ov_user_id=username, ov_role="user"))

            # 团队 A：2 启用 + 1 停用 + 1 软删除（计入停用）+ 1 无团队档案行（不计入）
            await _member(f"extra-a1-{suffix}", tenant_a_id, status=0)
            await _member(f"extra-a2-{suffix}", tenant_a_id, status=0)
            await _member(f"extra-a-off-{suffix}", tenant_a_id, status=1)
            await _member(f"extra-a-del-{suffix}", tenant_a_id, status=0, deleted=True)
            await _member(f"extra-a-noteam-{suffix}", None, status=0)
            # 团队 B：1 启用 + 1 停用
            await _member(f"extra-b1-{suffix}", tenant_b_id, status=0)
            await _member(f"extra-b-off-{suffix}", tenant_b_id, status=1)

    asyncio.run(_seed())

    transport, _calls = _default_transport()
    set_test_transport(transport)

    admin = synced_client.get("/ov_overview/summary", headers=accounts["admin_headers"]).json()["data"]
    ta_a = synced_client.get("/ov_overview/summary", headers=accounts["team_admin_a_headers"]).json()["data"]
    ta_b = synced_client.get("/ov_overview/summary", headers=accounts["team_admin_b_headers"]).json()["data"]

    truth_all = _db_truth(synced_env, None)
    truth_a = _db_truth(synced_env, accounts["tenant_a_id"])
    truth_b = _db_truth(synced_env, accounts["tenant_b_id"])

    assert (admin["users_total"], admin["users_active"], admin["users_disabled"]) == (
        truth_all["total"],
        truth_all["active"],
        truth_all["disabled"],
    )
    assert (ta_a["users_total"], ta_a["users_active"], ta_a["users_disabled"]) == (
        truth_a["total"],
        truth_a["active"],
        truth_a["disabled"],
    )
    assert (ta_b["users_total"], ta_b["users_active"], ta_b["users_disabled"]) == (
        truth_b["total"],
        truth_b["active"],
        truth_b["disabled"],
    )
    # 增量核对：团队 A 新增 4 个有团队档案行（2 启用 + 停用/软删除各计 1 停用），
    # 无团队档案行不计入；团队 B 新增 2 个（1 启用 + 1 停用）
    assert truth_a["total"] == before_a["total"] + 4
    assert truth_a["active"] == before_a["active"] + 2
    assert truth_a["disabled"] == before_a["disabled"] + 2
    assert truth_b["total"] == before_b["total"] + 2
    assert truth_b["disabled"] == before_b["disabled"] + 1
    # 团队收窄：A 管理员看不到 B 的新增
    assert ta_a["users_total"] == truth_a["total"] != truth_all["total"]


# ---------------------------------------------------------------------------
# 普通用户
# ---------------------------------------------------------------------------


def test_summary_forbidden_for_plain_user(synced_client: TestClient, accounts: dict) -> None:
    """普通用户（无 ov:overview:summary 权限点）：403「无权限操作」。"""
    transport, calls = _default_transport()
    set_test_transport(transport)

    resp = synced_client.get("/ov_overview/summary", headers=accounts["member_a_headers"])
    assert resp.status_code == 403, resp.text
    assert resp.json()["msg"] == "无权限操作"
    assert calls == [], "权限点拒绝不得产生任何 OV 调用"
