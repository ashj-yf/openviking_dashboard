"""OV 审计端点测试包（M9 #30 / #31）共享夹具。

结构由 ``tests/_ov_support/b_support`` 提供（M16 换装，对账基准见 BLUEPRINT.md §2.3）：
独立应用实例 + 独立临时 SQLite 库（PG 专项用 ``TEST_DB_NAME`` 指定的库），种子自举 +
启动对账一次；认证走真实登录路径；OV 调用一律命中 M4 测试传输层。审计域的账号侧多一个
「带 ov_team_admin 角色但无 OV 档案」的无团队用户（#30 的「非超管且没有所属团队时 403」
必须以持有 ``ov:audit:query`` 权限点为前提，否则先撞权限点拒绝）。
"""

import asyncio
import uuid
from collections.abc import Generator

import pytest
from _ov_support.b_support import (
    ModuleEnv as AuditEnv,
)
from _ov_support.b_support import (
    login as _login,
)
from _ov_support.b_support import (
    make_module_db_uri,
    open_isolated_env,
)
from _ov_support.b_support import (
    mock_redis_scan_support_isolated as _mock_redis_scan_support,
)
from _ov_support.common import _ov_transport_sandbox, make_pin_ov_root_key
from sqlalchemy import select

from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.plugin.module_ov_tenant.model import Tenant
from app.plugin.module_ov_user.model import OVUserProfile
from app.utils.password_util import PwdUtil

__all__ = [
    "AuditEnv",
    "TEST_ROOT_KEY",
    "_login",
    "_mock_redis_scan_support",
    "_ov_transport_sandbox",
    "_pin_ov_root_key",
    "audit_accounts",
    "audit_env",
]

TEST_ROOT_KEY = "ov-audit-test-root-key"

_module_db_uri = make_module_db_uri("ov_audit_test_")

_pin_ov_root_key = make_pin_ov_root_key(TEST_ROOT_KEY)


@pytest.fixture(scope="module")
def audit_env(request) -> Generator[AuditEnv, None, None]:
    """独立应用 + 独立库：种子自举 + 启动对账一次。"""
    yield from open_isolated_env(request, module_db_uri=_module_db_uri, sync=True)


@pytest.fixture(scope="module")
def audit_accounts(audit_env: AuditEnv) -> dict[str, dict]:
    """审计域账号：超管 / 团队管理员 / 普通用户（团队 A）+ 无团队非超管（持 ov_team_admin 角色）。"""
    suffix = uuid.uuid4().hex[:8]

    async def _make() -> dict[str, dict]:
        async with audit_env.session_factory() as db, db.begin():
            tenant_a = Tenant(ov_account_id=f"acme-audit-{suffix}", admin_user_id="boss", display_name="审计团队A")
            db.add(tenant_a)
            await db.flush()
            role_rows = (await db.execute(select(RoleModel.code, RoleModel.id))).all()
            role_map = dict(role_rows)
            ta = UserModel(username=f"ta-{suffix}", password=await PwdUtil.ahash_password("Passw0rd!x"), name=f"ta-{suffix}", status=0)
            member = UserModel(username=f"member-{suffix}", password=await PwdUtil.ahash_password("Passw0rd!x"), name=f"member-{suffix}", status=0)
            noteam = UserModel(username=f"noteam-{suffix}", password=await PwdUtil.ahash_password("Passw0rd!x"), name=f"noteam-{suffix}", status=0)
            db.add_all([ta, member, noteam])
            await db.flush()
            db.add(OVUserProfile(user_id=ta.id, tenant_id=tenant_a.id, ov_user_id=ta.username, ov_role="admin"))
            db.add(OVUserProfile(user_id=member.id, tenant_id=tenant_a.id, ov_user_id=member.username, ov_role="user"))
            # 无团队：不建档案行，但授予 ov_team_admin 角色（持有 ov:audit:query 权限点）
            db.add(UserRolesModel(user_id=ta.id, role_id=role_map["ov_team_admin"]))
            db.add(UserRolesModel(user_id=member.id, role_id=role_map["ov_user"]))
            db.add(UserRolesModel(user_id=noteam.id, role_id=role_map["ov_team_admin"]))
            return {
                "suffix": suffix,
                "tenant_a_id": tenant_a.id,
                "team_admin": {"id": ta.id, "username": ta.username},
                "member": {"id": member.id, "username": member.username},
                "noteam": {"id": noteam.id, "username": noteam.username},
            }

    info = asyncio.run(_make())
    client = audit_env.client
    info["admin_headers"] = _login(client, "admin", "admin123")
    info["team_admin_headers"] = _login(client, info["team_admin"]["username"], "Passw0rd!x")
    info["member_headers"] = _login(client, info["member"]["username"], "Passw0rd!x")
    info["noteam_headers"] = _login(client, info["noteam"]["username"], "Passw0rd!x")
    return info
