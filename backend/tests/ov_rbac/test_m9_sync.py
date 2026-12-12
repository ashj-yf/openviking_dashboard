"""M9.2 启动对账（DEC-037）：只补不删、只修结构字段、幂等、经 FA 真实代码路径验证。"""

import asyncio

from sqlalchemy import delete, select
from sqlalchemy.orm import selectinload

from app.modules.system.auth.service import LoginService
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleMenusModel, RoleModel
from app.modules.system.user.model import UserModel
from app.plugin.ov_rbac import MENU_REGISTRY, OV_TEAM_ADMIN_ALLOWED, OV_USER_ALLOWED, sync_ov_rbac
from tests.ov_rbac.conftest import ModuleEnv, _make_accounts
from tests.ov_rbac.test_m9_seeds import MENU_SEED, _walk

#: OV 角色的角色编码
_TEAM_ADMIN_CODE = "ov_team_admin"
_USER_CODE = "ov_user"


async def _run_sync(env: ModuleEnv) -> object:
    async with env.session_factory() as db, db.begin():
        return await sync_ov_rbac(db)


def _run(coro):
    return asyncio.run(coro)


def _seed_node_count() -> int:
    return sum(1 for _ in _walk(MENU_SEED))


def test_sync_first_run_counts_and_links(seeded_env: ModuleEnv) -> None:
    """首次对账：角色 2、菜单 23、修复 0；授权行数 14 / 6，且「允许」权限点落在对应行上。

    简报正文写「20 行菜单」，但其逐行枚举的注册表是 23 行（ov:browse:view 落四个页面行）——以表格为准。
    """

    async def _links() -> dict[str, list[tuple[str | None, int]]]:
        async with seeded_env.session_factory() as db:
            rows = (
                await db.execute(
                    select(RoleModel.code, MenuModel.permission, MenuModel.type)
                    .join(RoleMenusModel, RoleMenusModel.menu_id == MenuModel.id)
                    .join(RoleModel, RoleModel.id == RoleMenusModel.role_id)
                    .where(RoleModel.code.in_((_TEAM_ADMIN_CODE, _USER_CODE)))
                )
            ).all()
        grouped: dict[str, list[tuple[str | None, int]]] = {}
        for code, permission, mtype in rows:
            grouped.setdefault(code, []).append((permission, mtype))
        return grouped

    report = _run(_run_sync(seeded_env))
    assert report.roles_created == 2
    assert report.menus_created == len(MENU_REGISTRY) == 23
    assert report.menus_repaired == 0
    assert report.links_added == 20

    grouped = _run(_links())
    team_admin = grouped.get(_TEAM_ADMIN_CODE, [])
    user = grouped.get(_USER_CODE, [])
    assert len(team_admin) == 14, f"team_admin 授权行数期望 14，实际 {len(team_admin)}"
    assert len(user) == 6, f"user 授权行数期望 6，实际 {len(user)}"
    # team_admin：10 个「允许」权限点各落在对应行（browse:view ×4）+ /browse 目录行
    ta_permissions = {permission for permission, _ in team_admin if permission}
    assert ta_permissions == set(OV_TEAM_ADMIN_ALLOWED)
    assert sum(1 for permission, _ in team_admin if permission == "ov:browse:view") == 4
    assert (None, 1) in team_admin, "目录行 /browse 也必须授权（否则树里孤儿）"
    # user：2 个「允许」权限点（browse:view ×4）+ /browse 目录行
    user_permissions = {permission for permission, _ in user if permission}
    assert user_permissions == set(OV_USER_ALLOWED)
    assert sum(1 for permission, _ in user if permission == "ov:browse:view") == 4
    assert (None, 1) in user
    # 两个角色都不得拿到任何「禁止」权限点
    assert not (ta_permissions - OV_TEAM_ADMIN_ALLOWED)
    assert not (user_permissions - OV_USER_ALLOWED)


def test_sync_is_idempotent(synced_env: ModuleEnv) -> None:
    """重复对账：三个新增计数全为 0，菜单行数与 OV 授权行数不变。"""

    async def _snapshot() -> tuple[int, int]:
        async with synced_env.session_factory() as db:
            menus = len((await db.execute(select(MenuModel.id))).all())
            links = (
                (
                    await db.execute(
                        select(RoleMenusModel)
                        .join(RoleModel, RoleModel.id == RoleMenusModel.role_id)
                        .where(RoleModel.code.in_((_TEAM_ADMIN_CODE, _USER_CODE)))
                    )
                )
                .scalars()
                .all()
            )
            return menus, len(links)

    report = _run(_run_sync(synced_env))
    assert (report.roles_created, report.menus_created, report.menus_repaired, report.links_added) == (0, 0, 0, 0)
    menus, links = _run(_snapshot())
    assert menus == _seed_node_count() + 23
    assert links == 20


def test_sync_preserves_admin_edits(synced_env: ModuleEnv) -> None:
    """管理员改动不被覆盖：改名 / order / status 保持，仅结构字段可被修复。"""

    async def _mutate() -> None:
        async with synced_env.session_factory() as db, db.begin():
            row = (await db.execute(select(MenuModel).where(MenuModel.route_path == "/tenants", MenuModel.type == 2))).scalars().one()
            row.name = "XXX"
            row.title = "XXX"
            row.order = 99
            row.status = 1

    async def _read() -> MenuModel:
        async with synced_env.session_factory() as db:
            return (await db.execute(select(MenuModel).where(MenuModel.route_path == "/tenants", MenuModel.type == 2))).scalars().one()

    _run(_mutate())
    _run(_run_sync(synced_env))
    row = _run(_read())
    assert row.name == "XXX" and row.title == "XXX"
    assert row.order == 99 and row.status == 1


def test_sync_repairs_structural_fields(synced_env: ModuleEnv) -> None:
    """结构字段被修复：/credentials 的 permission 被改动后对账恢复，且 menus_repaired == 1。"""

    async def _mutate() -> None:
        async with synced_env.session_factory() as db, db.begin():
            row = (await db.execute(select(MenuModel).where(MenuModel.route_path == "/credentials", MenuModel.type == 2))).scalars().one()
            row.permission = "ov:credential:viewx"

    async def _read() -> str | None:
        async with synced_env.session_factory() as db:
            row = (await db.execute(select(MenuModel).where(MenuModel.route_path == "/credentials", MenuModel.type == 2))).scalars().one()
            return row.permission

    _run(_mutate())
    report = _run(_run_sync(synced_env))
    assert report.menus_repaired == 1
    assert _run(_read()) == "ov:credential:view"


def test_sync_keeps_admin_granted_links(synced_env: ModuleEnv) -> None:
    """管理员多授的权限不丢：手动给 ov_user 加 /tenants 行授权，对账后仍在。"""

    async def _grant() -> None:
        async with synced_env.session_factory() as db, db.begin():
            role = (await db.execute(select(RoleModel).where(RoleModel.code == _USER_CODE))).scalars().one()
            menu = (await db.execute(select(MenuModel).where(MenuModel.route_path == "/tenants", MenuModel.type == 2))).scalars().one()
            db.add(RoleMenusModel(role_id=role.id, menu_id=menu.id))

    async def _still_there() -> bool:
        async with synced_env.session_factory() as db:
            link = (
                await db.execute(
                    select(RoleMenusModel)
                    .join(RoleModel, RoleModel.id == RoleMenusModel.role_id)
                    .join(MenuModel, MenuModel.id == RoleMenusModel.menu_id)
                    .where(RoleModel.code == _USER_CODE, MenuModel.route_path == "/tenants")
                )
            )
            return link.scalars().first() is not None

    _run(_grant())
    _run(_run_sync(synced_env))
    assert _run(_still_there())


def test_sync_recreates_missing_button_row(synced_env: ModuleEnv) -> None:
    """缺行被补齐：删掉 /users 下的「销户」按钮行，对账后重建并重新授权给 ov_team_admin。"""

    async def _delete_row() -> None:
        async with synced_env.session_factory() as db, db.begin():
            row = (await db.execute(select(MenuModel).where(MenuModel.permission == "ov:user:delete", MenuModel.type == 3))).scalars().one()
            await db.execute(delete(RoleMenusModel).where(RoleMenusModel.menu_id == row.id))
            await db.execute(delete(MenuModel).where(MenuModel.id == row.id))

    async def _relinked() -> bool:
        async with synced_env.session_factory() as db:
            link = (
                await db.execute(
                    select(RoleMenusModel)
                    .join(RoleModel, RoleModel.id == RoleMenusModel.role_id)
                    .join(MenuModel, MenuModel.id == RoleMenusModel.menu_id)
                    .where(RoleModel.code == _TEAM_ADMIN_CODE, MenuModel.permission == "ov:user:delete")
                )
            )
            return link.scalars().first() is not None

    _run(_delete_row())
    report = _run(_run_sync(synced_env))
    assert report.menus_created == 1
    assert _run(_relinked())


def test_sync_never_touches_fa_rows(synced_env: ModuleEnv) -> None:
    """不碰 FA 自己的行：对账前后 /system、/monitor、/swagger 开头的行逐字段不变。"""

    def _snapshot() -> dict[int, dict]:
        async def _run_snapshot() -> dict[int, dict]:
            async with synced_env.session_factory() as db:
                rows = (await db.execute(select(MenuModel))).scalars().all()
            return {
                row.id: (
                    row.name,
                    row.type,
                    row.order,
                    row.permission,
                    row.icon,
                    row.route_name,
                    row.route_path,
                    row.component_path,
                    row.hidden,
                    row.status,
                    row.parent_id,
                )
                for row in rows
                if row.route_path and row.route_path.startswith(("/system", "/monitor", "/swagger"))
            }

        return _run(_run_snapshot())

    before = _snapshot()
    assert before, "保留种子行应存在（/system、/monitor）"
    _run(_run_sync(synced_env))
    assert _snapshot() == before


def test_collect_permissions_matches_matrix_via_real_fa_path(synced_env: ModuleEnv) -> None:
    """建三个角色用户，经 FA 的 ``LoginService._collect_permissions`` 断言权限集合与矩阵逐字相同。"""

    async def _collect() -> dict[str, set[str]]:
        info = await _make_accounts(synced_env.session_factory)
        async with synced_env.session_factory() as db:
            ids = {
                "admin": (await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one(),
                "team_admin": info["team_admin_a"]["id"],
                "user": info["member_a"]["id"],
            }
            result: dict[str, set[str]] = {}
            for key, user_id in ids.items():
                user = (
                    await db.execute(
                        select(UserModel)
                        .where(UserModel.id == user_id)
                        .options(selectinload(UserModel.roles).selectinload(RoleModel.menus))
                    )
                ).scalars().one()
                permissions, _menu_ids = LoginService._collect_permissions(user)
                result[key] = set(permissions)
            return result

    result = _run(_collect())
    # 超管：权限点集合为空（is_superuser 由 AuthPermission 直通），矩阵按「全部允许」语义
    assert result["admin"] == set()
    assert result["team_admin"] == set(OV_TEAM_ADMIN_ALLOWED)
    assert result["user"] == set(OV_USER_ALLOWED)
