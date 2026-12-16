"""M9.2 启动对账（DEC-037）：只补不删、只修结构字段、幂等、经 FA 真实代码路径验证。"""

import asyncio

from sqlalchemy import delete, select, update
from sqlalchemy.orm import selectinload

from app.modules.system.auth.service import LoginService
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleMenusModel, RoleModel
from app.modules.system.user.model import UserModel
from app.plugin.ov_rbac import (
    FA_TEAM_ADMIN_MENU_PERMISSIONS,
    MENU_REGISTRY,
    OV_TEAM_ADMIN_ALLOWED,
    OV_USER_ALLOWED,
    sync_ov_rbac,
)
from tests.ov_rbac.conftest import ModuleEnv, _login_raw, _make_accounts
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
    assert report.fa_links_added == 8

    grouped = _run(_links())
    team_admin = grouped.get(_TEAM_ADMIN_CODE, [])
    user = grouped.get(_USER_CODE, [])
    # D-02：team_admin 额外持有 FA 用户管理页最小授权 8 条（7 个权限行 + /system 目录祖先）
    assert len(team_admin) == 22, f"team_admin 授权行数期望 22，实际 {len(team_admin)}"
    assert len(user) == 6, f"user 授权行数期望 6，实际 {len(user)}"
    # team_admin：10 个「允许」OV 权限点各落在对应行（browse:view ×4）+ /browse 目录行
    ta_permissions = {permission for permission, _ in team_admin if permission}
    ta_ov_permissions = {p for p in ta_permissions if p.startswith("ov:")}
    ta_fa_permissions = {p for p in ta_permissions if not p.startswith("ov:")}
    assert ta_ov_permissions == set(OV_TEAM_ADMIN_ALLOWED)
    assert ta_fa_permissions == set(FA_TEAM_ADMIN_MENU_PERMISSIONS)
    assert sum(1 for permission, _ in team_admin if permission == "ov:browse:view") == 4
    assert (None, 1) in team_admin, "目录行 /browse 也必须授权（否则树里孤儿）"
    # user：2 个「允许」权限点（browse:view ×4）+ /browse 目录行，不含任何 FA 权限
    user_permissions = {permission for permission, _ in user if permission}
    user_ov_permissions = {p for p in user_permissions if p.startswith("ov:")}
    user_fa_permissions = {p for p in user_permissions if not p.startswith("ov:")}
    assert user_ov_permissions == set(OV_USER_ALLOWED)
    assert user_fa_permissions == set()
    assert sum(1 for permission, _ in user if permission == "ov:browse:view") == 4
    assert (None, 1) in user
    # 两个角色都不得拿到任何「禁止」OV 权限点
    assert not (ta_ov_permissions - OV_TEAM_ADMIN_ALLOWED)
    assert not (user_ov_permissions - OV_USER_ALLOWED)


def test_sync_is_idempotent(synced_env: ModuleEnv) -> None:
    """重复对账：新增 / 复活计数全为 0，菜单行数与 OV 授权行数不变。"""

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
    assert (report.roles_created, report.roles_revived, report.menus_created, report.menus_repaired, report.links_added) == (0, 0, 0, 0, 0)
    assert report.fa_links_added == 0
    menus, links = _run(_snapshot())
    assert menus == _seed_node_count() + 23
    assert links == 28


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


def test_sync_hides_ov_entries_and_repairs_hidden(synced_env: ModuleEnv) -> None:
    """DEC-060 / DEC-061：/users 与 /tenants 入口撤下（hidden=True），hidden 被改动后对账修复。"""

    async def _hidden() -> dict[str, bool]:
        async with synced_env.session_factory() as db:
            rows = (
                await db.execute(
                    select(MenuModel.route_path, MenuModel.hidden).where(
                        MenuModel.type == 2, MenuModel.route_path.in_(("/users", "/tenants"))
                    )
                )
            ).all()
            return dict(rows)

    assert _run(_hidden()) == {"/users": True, "/tenants": True}

    async def _unhide_tenants() -> None:
        async with synced_env.session_factory() as db, db.begin():
            row = (
                await db.execute(select(MenuModel).where(MenuModel.route_path == "/tenants", MenuModel.type == 2))
            ).scalars().one()
            row.hidden = False

    _run(_unhide_tenants())
    report = _run(_run_sync(synced_env))
    assert report.menus_repaired == 1
    assert _run(_hidden()) == {"/users": True, "/tenants": True}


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
    team_admin_ov = {p for p in result["team_admin"] if p.startswith("ov:")}
    team_admin_fa = {p for p in result["team_admin"] if not p.startswith("ov:")}
    assert team_admin_ov == set(OV_TEAM_ADMIN_ALLOWED)
    assert team_admin_fa == set(FA_TEAM_ADMIN_MENU_PERMISSIONS)
    user_ov = {p for p in result["user"] if p.startswith("ov:")}
    assert user_ov == set(OV_USER_ALLOWED)
    assert {p for p in result["user"] if not p.startswith("ov:")} == set()


def test_load_menus_tree_via_real_fa_path(synced_env: ModuleEnv) -> None:
    """简报 M9.4-2：ov_user 的侧栏菜单树经真实读路径 ``/system/user/current/info`` 断言。

    M13/M14/M15 前端侧栏树的直接消费契约：对 ``ov_user`` 恰好是「我的凭证」页 +
    「数据看板」目录（下挂四个 browse 子页，按注册表 order 排序）——不含系统管理 /
    监控 / 按钮节点，目录行授权缺失时子页会孤儿化也由此用例拦住。
    """

    info = asyncio.run(_make_accounts(synced_env.session_factory))
    headers, _token = _login_raw(synced_env.client, info["member_a"]["username"], info["member_a"]["password"])
    resp = synced_env.client.get("/system/user/current/info", headers=headers)
    assert resp.status_code == 200, resp.text
    tree = resp.json()["data"]["menus"]

    assert [node["name"] for node in tree] == ["我的凭证", "数据看板"]

    credential = tree[0]
    assert credential["route_path"] == "/credentials"
    assert credential["type"] == 2
    assert credential["permission"] == "ov:credential:view"
    assert not credential["children"]

    browse = tree[1]
    assert browse["type"] == 1
    assert browse["route_path"] == "/browse"
    assert browse["redirect"] == "/browse/skills"
    assert [(child["route_path"], child["name"]) for child in browse["children"]] == [
        ("/browse/skills", "Skills"),
        ("/browse/search", "数据检索"),
        ("/browse/resources", "资源浏览"),
        ("/browse/sessions", "会话记录"),
    ]
    assert all(
        child["type"] == 2 and child["permission"] == "ov:browse:view" and not child["children"]
        for child in browse["children"]
    )


def test_team_admin_can_access_fa_user_list_via_real_login(synced_env: ModuleEnv, accounts: dict) -> None:
    """D-02：ov_team_admin 经启动对账获得 FA 用户管理页最小授权，真实登录访问列表 200（非权限点拒绝）。"""
    resp = synced_env.client.get(
        "/system/user/list",
        params={"page_no": 1, "page_size": 10},
        headers=accounts["team_admin_a_headers"],
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["success"] is True
    assert body["msg"] == "查询用户成功"
    # 团队隔离：团队 A 的 team_admin 只看到本团队用户
    assert all(item["tenant_id"] == accounts["tenant_a_id"] for item in body["data"]["items"])


def test_sync_does_not_reuse_soft_deleted_role(synced_env: ModuleEnv) -> None:
    """修复轮 1（评审 M-1）：软删除的 OV 角色行不复用为「不可见角色」——对账必须让它回到可见状态。

    FA 自身按 ``is_deleted == False`` 查角色（``ov_bootstrap._grant_super_admin_role``），
    软删除行对权限链路不可见；但 ``sys_role.code`` 全局唯一（含软删除行），「过滤软删除后
    重建同名行」会撞唯一约束——故对账对软删除行做**复活**（``is_deleted`` 置回 False，
    计入 ``roles_revived``）：既有用户绑定与授权行随 id 保留，授权永不落在不可见角色上，
    且对账后角色一定可见可用。管理员要刻意停用角色应走 ``status``（对账不碰 status）。

    必须排在本文件最后——它改变本模块库内 ``ov_user`` 角色行的软删除状态，不能影响先跑的
    对账断言（跨模块无影响：每个测试模块独立库）。
    """

    async def _snapshot() -> tuple[int, frozenset[int]]:
        async with synced_env.session_factory() as db:
            rows = (await db.execute(select(RoleModel).where(RoleModel.code == _USER_CODE))).scalars().all()
            assert len(rows) == 1 and not rows[0].is_deleted, "前置：模块库应只有一个活跃 ov_user 角色行"
            links = frozenset(
                (
                    await db.execute(
                        select(RoleMenusModel.menu_id).where(RoleMenusModel.role_id == rows[0].id)
                    )
                )
                .scalars()
            )
            return rows[0].id, links

    old_role_id, old_links = _run(_snapshot())
    # 前置只需授权行存在且非空：本文件靠前的用例会给 ov_user 手工多授（只补不删），计数不固定
    assert len(old_links) >= 6, "前置：ov_user 角色应至少有 6 条注册表授权（凭证页 + /browse 目录 + 四个 browse 页）"

    async def _soft_delete() -> None:
        async with synced_env.session_factory() as db, db.begin():
            await db.execute(update(RoleModel).where(RoleModel.id == old_role_id).values(is_deleted=True))

    _run(_soft_delete())

    report = _run(_run_sync(synced_env))
    # 软删除行被复活而非复用为不可见角色（未复活则 roles_revived == 0 且授权落在不可见行）
    assert report.roles_created == 0
    assert report.roles_revived == 1
    assert report.links_added == 0
    assert report.menus_created == 0

    async def _after() -> list[tuple[int, bool, frozenset[int]]]:
        async with synced_env.session_factory() as db:
            rows = (
                await db.execute(select(RoleModel).where(RoleModel.code == _USER_CODE).order_by(RoleModel.id))
            ).scalars().all()
            result: list[tuple[int, bool, frozenset[int]]] = []
            for row in rows:
                links = frozenset(
                    (
                        await db.execute(
                            select(RoleMenusModel.menu_id).where(RoleMenusModel.role_id == row.id)
                        )
                    )
                    .scalars()
                )
                result.append((row.id, bool(row.is_deleted), links))
            return result

    rows = _run(_after())
    assert len(rows) == 1, "对账后仍只有一行 ov_user 角色（复活，不是新建）"
    role_id, deleted, links = rows[0]
    assert (role_id, deleted) == (old_role_id, False), "同一行复活为可见角色（id 与用户绑定不变）"
    assert links == old_links, "既有授权行原样保留（只补不删）"
