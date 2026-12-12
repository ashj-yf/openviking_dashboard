"""看板角色派生与 FA 角色同步（M6.1）。

新结构只存 OV 侧角色（``ov_user_profile.ov_role``），看板三角色（admin / team_admin / user）
按 :func:`dashboard_role_of` 派生：平台管理员对应 ``sys_user.is_superuser``，团队管理员对应
``ov_role == "admin"``，其余为普通用户。``OV_ROLE_BY_DASHBOARD`` 保留现网同名常量，用于
看板角色 → OV 角色的换算（写 OV 时使用）。

:func:`sync_fa_roles` 把用户在 ``sys_user_roles`` 里的 OV 托管角色对齐到派生角色，供 FA 的
菜单 / 权限体系使用；角色编码（``ov_team_admin`` / ``ov_user``）在 M9 播种之前不存在，
此时跳过并记一条 warning，不报错（M9 会实现角色种子与启动期全量对账）。
"""

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logger import logger
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserRolesModel

#: 现网同名常量：看板角色 → OV 侧角色
OV_ROLE_BY_DASHBOARD = {"team_admin": "admin", "user": "user"}

#: FA 种子里的超级管理员角色编码（app/sql/sys_role.json）
SUPER_ADMIN_ROLE_CODE = "SUPER_ADMIN"
#: OV 域托管的 FA 角色编码（M9 播种；播种前按缺失跳过）
OV_TEAM_ADMIN_ROLE_CODE = "ov_team_admin"
OV_USER_ROLE_CODE = "ov_user"

#: 看板派生角色 → FA 角色编码
_DASHBOARD_ROLE_TO_CODE = {
    "admin": SUPER_ADMIN_ROLE_CODE,
    "team_admin": OV_TEAM_ADMIN_ROLE_CODE,
    "user": OV_USER_ROLE_CODE,
}

#: sync_fa_roles 允许整组对齐（删除 + 重建）的角色编码集合：OV 域托管的全部角色
_MANAGED_ROLE_CODES = (SUPER_ADMIN_ROLE_CODE, OV_TEAM_ADMIN_ROLE_CODE, OV_USER_ROLE_CODE)


def dashboard_role_of(is_superuser: bool, ov_role: str | None) -> str:
    """按 ``(sys_user.is_superuser, ov_user_profile.ov_role)`` 派生看板三角色。"""
    if is_superuser:
        return "admin"
    if ov_role == "admin":
        return "team_admin"
    return "user"


async def sync_fa_roles(db: AsyncSession, user_id: int, dashboard_role: str) -> None:
    """把用户在 ``sys_user_roles`` 里的 OV 托管角色对齐到派生角色。

    - 只整组对齐 :data:`_MANAGED_ROLE_CODES` 圈定的托管集合，用户的其他角色行不受影响；
    - 目标角色编码尚不存在（M9 播种前）时跳过并记 warning，不报错；
    - 仅 ``flush`` 不 commit——与调用方共用同一个请求事务。
    """
    target_code = _DASHBOARD_ROLE_TO_CODE[dashboard_role]
    target_id = await db.scalar(
        select(RoleModel.id).where(RoleModel.code == target_code, RoleModel.is_deleted == False)  # noqa: E712
    )
    if target_id is None:
        logger.warning("角色编码 {} 尚未播种（M9 角色种子），跳过 FA 角色同步 user_id={}", target_code, user_id)
        return

    managed_ids = set(
        (await db.execute(select(RoleModel.id).where(RoleModel.code.in_(_MANAGED_ROLE_CODES)))).scalars().all()
    )
    managed_ids.add(target_id)
    current: set[int] = set(
        (
            await db.execute(
                select(UserRolesModel.role_id).where(
                    UserRolesModel.user_id == user_id, UserRolesModel.role_id.in_(managed_ids)
                )
            )
        )
        .scalars()
        .all()
    )
    if current == {target_id}:
        return
    stale = current - {target_id}
    if stale:
        await db.execute(
            delete(UserRolesModel).where(UserRolesModel.user_id == user_id, UserRolesModel.role_id.in_(stale))
        )
    if target_id not in current:
        db.add(UserRolesModel(user_id=user_id, role_id=target_id))
    await db.flush()
