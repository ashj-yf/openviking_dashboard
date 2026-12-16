"""OV 权限与菜单注册表 + 启动对账（M9，对账表 3.2 / DEC-036 / DEC-037）。

本模块是 ``app/plugin/`` 下的普通 Python 模块（目录名不带 ``module_`` 前缀，FA 插件
发现器不会把它当插件）。它只有常量与对账函数，不 import ``app.modules.*`` 的模型作为
模块级依赖（模型在函数内延迟导入，与 FA core 的做法一致）。

三块内容：

- **角色**（:func:`ov_roles_specs`）：平台管理员不是角色行而是 ``sys_user.is_superuser``；
  两个 OV 角色由对账创建。
- **菜单行**（:data:`MENU_REGISTRY`）：19 个 ``ov:*`` 权限点 + ``/browse`` 目录行，
  绝对 ``route_path`` 是页面 / 目录行的唯一键（按钮行不带 route_path，按
  ``permission + 父行``识别）；``/tenants/:id`` 详情页不写菜单行（DEC-036）。
  DEC-060 / DEC-061 将 ``/users``（OV 用户）与 ``/tenants``（团队管理）页行置
  ``hidden=True``：侧栏不展示，路由 / 权限点 / 授权 / API 全链保留。
- **端点 → 权限点矩阵**（:data:`ENDPOINT_PERMISSION_MATRIX`）：对账表 #10–#49 的
  42 个 ``P`` 操作（含 #3/#4 仅登录态的自助端点），路径为不带 ``/api/v1`` 前缀的
  实际路由路径（集合路由按 DEC-058 带尾斜杠）。

:func:`sync_ov_rbac` 按 DEC-037 在应用启动时对账：只补不删、只修四个结构字段
（``permission`` / ``type`` / ``parent_id`` / ``hidden``，后者为 DEC-060 增补），管理员在界
面上的其余调整不会被覆盖。
"""

from dataclasses import dataclass
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logger import logger

# ---------------------------------------------------------------------------
# 角色
# ---------------------------------------------------------------------------


class OVUserRole(StrEnum):
    """OV 域托管的 FA 角色编码（与 ``module_ov_user.roles.py`` 的常量一致）。"""

    TEAM_ADMIN = "ov_team_admin"
    USER = "ov_user"


@dataclass(frozen=True)
class RoleSpec:
    """OV 角色的播种规格（``status`` 由模型默认值 0，对账不触碰已存在行）。"""

    code: str
    name: str
    order: int
    data_scope: int
    description: str


def ov_roles_specs() -> tuple[RoleSpec, ...]:
    """两个 OV 角色的播种规格（简报 M9.1 表格逐项转写）。"""
    return (
        RoleSpec(
            code=OVUserRole.TEAM_ADMIN,
            name="团队管理员",
            order=4,
            data_scope=1,
            description="团队内用户管理；数据范围不用 FA 的 data_scope，由插件服务层按 tenant_id 显式隔离",
        ),
        RoleSpec(
            code=OVUserRole.USER,
            name="OV 普通用户",
            order=5,
            data_scope=1,
            description="只用凭证与数据看板",
        ),
    )


# ---------------------------------------------------------------------------
# 菜单行注册表
# ---------------------------------------------------------------------------

#: 统一的备注文案（简报 M9.1）
MENU_DESCRIPTION = "OpenViking Dashboard 权限点（启动对账维护）"


@dataclass(frozen=True)
class OvMenuRow:
    """菜单行规格。``parent_route_path`` 为 ``None`` 表示顶级行（按钮行必填父行）。

    按钮（type=3）不带 ``route_path`` / ``route_name`` / ``component_path`` / ``icon``，
    与 FA 种子的按钮行同构，识别键是「``permission`` + 父行为注册表行」。
    """

    route_path: str | None
    type: int
    name: str
    permission: str | None
    route_name: str | None
    component_path: str | None
    icon: str | None
    order: int
    parent_route_path: str | None
    title: str = ""
    #: FA 的菜单读路径校验（app/core/validator.py::menu_request_validator）要求 type=1 的
    #: 目录行必须带 redirect，否则所有用户的菜单树接口 400——/browse 指向首个子页。
    redirect: str | None = None
    #: 菜单行是否在侧栏隐藏（hidden 行仍注册路由与权限点，仅不出现在菜单树展示——
    #: DEC-060：/users 页行置 True；DEC-061：/tenants 页行置 True，入口撤下而 API/授权
    #: 全链保留，恢复入口翻回标记即可）。
    hidden: bool = False
    description: str = MENU_DESCRIPTION


def _row(
    route_path: str | None,
    type_: int,
    name: str,
    permission: str | None,
    route_name: str | None,
    component_path: str | None,
    icon: str | None,
    order: int,
    parent: str | None,
    redirect: str | None = None,
    hidden: bool = False,
) -> OvMenuRow:
    return OvMenuRow(
        route_path=route_path,
        type=type_,
        name=name,
        permission=permission,
        route_name=route_name,
        component_path=component_path,
        icon=icon,
        order=order,
        parent_route_path=parent,
        title=name,
        redirect=redirect,
        hidden=hidden,
    )


#: 23 行菜单注册表：22 行带权限点 + 1 个目录行（``/browse``）。
#: 简报 M9.1 正文写「20 行」，但其逐行枚举表格是 23 行——19 个权限点 ≠ 19 行
#: （``ov:browse:view`` 按 DEC-036 落在四个 browse 页面行上），以表格为准。
MENU_REGISTRY: tuple[OvMenuRow, ...] = (
    _row("/overview", 2, "总览看板", "ov:overview:summary", "OvOverview", "ov/overview/index", "ri:dashboard-3-line", 1, None),
    _row(None, 3, "OV 观测", "ov:overview:observer", None, None, None, 1, "/overview"),
    # DEC-061：团队管理入口撤下——FA 部门管理页恢复为主入口，OV 团队管理页行 hidden=True
    # （侧栏不展示；路由/权限点/授权/API 全链保留，恢复入口将 hidden 翻回 False 即可）。
    _row("/tenants", 2, "团队管理", "ov:tenant:query", "OvTenant", "ov/tenant/index", "ri:team-line", 2, None, hidden=True),
    _row(None, 3, "新建团队", "ov:tenant:create", None, None, None, 1, "/tenants"),
    _row(None, 3, "编辑团队", "ov:tenant:update", None, None, None, 2, "/tenants"),
    _row(None, 3, "删除团队", "ov:tenant:delete", None, None, None, 3, "/tenants"),
    _row(None, 3, "同步团队", "ov:tenant:sync", None, None, None, 4, "/tenants"),
    # DEC-060：入口撤下——页行 hidden=True（侧栏不展示；路由/权限点/授权保留，
    # 恢复入口将 hidden 翻回 False 即可）。按钮行不显式展示，随页行 hidden 无碍。
    _row("/users", 2, "OV 用户", "ov:user:query", "OvUser", "ov/user/index", "ri:user-settings-line", 3, None, hidden=True),
    _row(None, 3, "新建用户", "ov:user:create", None, None, None, 1, "/users"),
    _row(None, 3, "开通用户", "ov:user:provision", None, None, None, 2, "/users"),
    _row(None, 3, "变更角色", "ov:user:role", None, None, None, 3, "/users"),
    _row(None, 3, "重置密码", "ov:user:reset_password", None, None, None, 4, "/users"),
    _row(None, 3, "启停账号", "ov:user:status", None, None, None, 5, "/users"),
    _row(None, 3, "重签密钥", "ov:user:regenerate_key", None, None, None, 6, "/users"),
    _row(None, 3, "销户", "ov:user:delete", None, None, None, 7, "/users"),
    _row("/audit-logs", 2, "操作审计", "ov:audit:query", "OvAudit", "ov/audit/index", "ri:file-list-3-line", 4, None),
    _row(None, 3, "OV 审计", "ov:audit:ov", None, None, None, 1, "/audit-logs"),
    _row("/credentials", 2, "我的凭证", "ov:credential:view", "OvCredential", "ov/credential/index", "ri:key-2-line", 5, None),
    _row("/browse", 1, "数据看板", None, "OvBrowse", None, "ri:layout-grid-line", 6, None, redirect="/browse/skills"),
    _row("/browse/skills", 2, "Skills", "ov:browse:view", "OvBrowseSkills", "ov/browse/skills/index", "ri:app-store-2-line", 1, "/browse"),
    _row("/browse/search", 2, "数据检索", "ov:browse:view", "OvBrowseSearch", "ov/browse/search/index", "ri:search-line", 2, "/browse"),
    _row("/browse/resources", 2, "资源浏览", "ov:browse:view", "OvBrowseResources", "ov/browse/resources/index", "ri:folder-open-line", 3, "/browse"),
    _row("/browse/sessions", 2, "会话记录", "ov:browse:view", "OvBrowseSessions", "ov/browse/sessions/index", "ri:chat-3-line", 4, "/browse"),
)

#: 全部 19 个权限点标识（对账表 3.2，逐字）
ALL_PERMISSIONS: frozenset[str] = frozenset(row.permission for row in MENU_REGISTRY if row.permission)

assert len(ALL_PERMISSIONS) == 19, "注册表的权限点集合必须与对账表 3.2 的 19 个标识一致"

# ---------------------------------------------------------------------------
# 角色授权矩阵（对账表 3.2 的逐条转写；平台管理员靠 is_superuser 直通，不设授权）
# ---------------------------------------------------------------------------

#: ov_team_admin 允许的权限点
OV_TEAM_ADMIN_ALLOWED: frozenset[str] = frozenset(
    {
        "ov:user:query",
        "ov:user:create",
        "ov:user:reset_password",
        "ov:user:status",
        "ov:user:regenerate_key",
        "ov:user:delete",
        "ov:credential:view",
        "ov:audit:query",
        "ov:overview:summary",
        "ov:browse:view",
    }
)

#: ov_user 允许的权限点
OV_USER_ALLOWED: frozenset[str] = frozenset({"ov:credential:view", "ov:browse:view"})

assert OV_TEAM_ADMIN_ALLOWED <= ALL_PERMISSIONS and OV_USER_ALLOWED <= ALL_PERMISSIONS, "角色矩阵的权限点必须都在对账表 3.2 内"

#: D-02：ov_team_admin 经 FA 用户管理页管理本团队成员所需的最小 FA 权限点（授权同步补）
FA_TEAM_ADMIN_MENU_PERMISSIONS: frozenset[str] = frozenset(
    {
        "module_system:user:query",
        "module_system:user:create",
        "module_system:user:update",
        "module_system:user:delete",
        "module_system:user:patch",
        "module_system:user:detail",
    }
)

_ROLE_ALLOWED: dict[str, frozenset[str]] = {
    OVUserRole.TEAM_ADMIN: OV_TEAM_ADMIN_ALLOWED,
    OVUserRole.USER: OV_USER_ALLOWED,
}

# ---------------------------------------------------------------------------
# 端点 → 权限点矩阵（对账表 #10–#49 共 42 个 P 操作；#3/#4 仅需登录态记为 None）
# ---------------------------------------------------------------------------

#: (METHOD, 路由路径) → 权限点；路径是不带 ``/api/v1`` 前缀的实际路由路径，
#: 集合路由按 DEC-058 落地为带尾斜杠（``/ov_tenant/``）。
ENDPOINT_PERMISSION_MATRIX: tuple[tuple[str, str, str | None], ...] = (
    ("GET", "/ov_user/me", None),
    ("POST", "/ov_user/change-password", None),
    ("GET", "/ov_tenant/", "ov:tenant:query"),
    ("POST", "/ov_tenant/", "ov:tenant:create"),
    ("GET", "/ov_tenant/{tenant_id}", "ov:tenant:query"),
    ("PATCH", "/ov_tenant/{tenant_id}", "ov:tenant:update"),
    ("DELETE", "/ov_tenant/{tenant_id}", "ov:tenant:delete"),
    ("POST", "/ov_tenant/{tenant_id}/sync", "ov:tenant:sync"),
    ("GET", "/ov_user/", "ov:user:query"),
    ("POST", "/ov_user/", "ov:user:create"),
    ("POST", "/ov_user/{user_id}/provision", "ov:user:provision"),
    ("PATCH", "/ov_user/{user_id}/role", "ov:user:role"),
    ("POST", "/ov_user/{user_id}/reset-password", "ov:user:reset_password"),
    ("POST", "/ov_user/{user_id}/disable", "ov:user:status"),
    ("POST", "/ov_user/{user_id}/enable", "ov:user:status"),
    ("POST", "/ov_user/{user_id}/regenerate-key", "ov:user:regenerate_key"),
    ("DELETE", "/ov_user/{user_id}", "ov:user:delete"),
    ("POST", "/ov_user/{user_id}/sync", "ov:user:query"),
    ("GET", "/ov_credential/", "ov:credential:view"),
    ("POST", "/ov_credential/reveal", "ov:credential:view"),
    ("POST", "/ov_credential/copy", "ov:credential:view"),
    ("POST", "/ov_credential/regenerate", "ov:credential:view"),
    ("GET", "/ov_audit/logs", "ov:audit:query"),
    ("GET", "/ov_audit/ov", "ov:audit:ov"),
    ("GET", "/ov_overview/summary", "ov:overview:summary"),
    ("GET", "/ov_overview/observer", "ov:overview:observer"),
    ("GET", "/ov_overview/observer/{component}", "ov:overview:observer"),
    ("GET", "/ov_browse/skills", "ov:browse:view"),
    ("GET", "/ov_browse/skills/{skill_name}", "ov:browse:view"),
    ("GET", "/ov_browse/fs/tree", "ov:browse:view"),
    ("GET", "/ov_browse/fs/ls", "ov:browse:view"),
    ("GET", "/ov_browse/fs/stat", "ov:browse:view"),
    ("GET", "/ov_browse/fs/attrs", "ov:browse:view"),
    ("GET", "/ov_browse/content/read", "ov:browse:view"),
    ("GET", "/ov_browse/content/download", "ov:browse:view"),
    ("GET", "/ov_browse/sessions", "ov:browse:view"),
    ("GET", "/ov_browse/sessions/{session_id}", "ov:browse:view"),
    ("GET", "/ov_browse/sessions/{session_id}/context", "ov:browse:view"),
    ("GET", "/ov_browse/sessions/{session_id}/tool-results", "ov:browse:view"),
    ("POST", "/ov_browse/search/find", "ov:browse:view"),
    ("POST", "/ov_browse/search/grep", "ov:browse:view"),
    ("POST", "/ov_browse/search/glob", "ov:browse:view"),
)


# ---------------------------------------------------------------------------
# 启动对账（DEC-037：只补不删，只修结构字段）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OVRbacSyncReport:
    """一次对账的增量计数（幂等重复执行应全为 0）。"""

    roles_created: int
    menus_created: int
    menus_repaired: int
    links_added: int
    #: 软删除的同 code 角色行被复活（is_deleted 置回 False）的次数
    roles_revived: int = 0
    #: D-02：为 ov_team_admin 追加的 FA 用户管理页最小授权（含 /system 目录祖先）条数
    fa_links_added: int = 0


def _registry_key(spec: OvMenuRow) -> tuple[str, str]:
    """注册表行的识别键（日志用）。"""
    return (spec.route_path or f"按钮:{spec.name}", f"type{spec.type}")


async def sync_ov_rbac(db: AsyncSession) -> OVRbacSyncReport:
    """把角色、菜单行与授权对账进库（DEC-037）。

    - 角色：按 ``code`` 查找（含软删除行——``sys_role.code`` 全局唯一，「过滤软删除后重建
      同名行」会撞唯一约束），不存在则创建；命中软删除行时复活（``is_deleted`` 置回 False，
      计入 ``roles_revived``），既有用户绑定与授权行随 id 保留；活跃行不改任何字段
      （含 ``status``——管理员停用的角色保持停用）；
    - 菜单行：页面 / 目录行按「``route_path`` 相同且 ``type`` 相同，且父行为空或父行是
      注册表里的行」识别，按钮行按「``permission`` 相同且 ``type``=3 且父行是注册表行」
      识别。不存在则整行创建；已存在的只修复 ``permission`` / ``type`` / ``parent_id`` /
      ``hidden`` 四个结构字段，不覆盖 ``name`` / ``title`` / ``icon`` / ``order`` /
      ``route_name`` / ``component_path`` / ``status``；
    - 授权：把每个角色「允许」的权限点所在行及其祖先目录行补进 ``sys_role_menus``
      （已存在则跳过），不删除任何已有授权；
    - 父行先于子行处理；整个函数在一个事务里完成（提交时机由调用方决定），重复执行幂等；
    - 库里存在 ``permission`` 以 ``ov:`` 开头却不属于注册表的菜单行时，只打一条 warning
      列出 ``route_path``，不删除。
    """
    from app.modules.system.menu.model import MenuModel
    from app.modules.system.role.model import RoleMenusModel, RoleModel

    roles_created = 0
    roles_revived = 0
    menus_created = 0
    menus_repaired = 0
    links_added = 0
    fa_links_added = 0

    # ---- 角色：只建缺的，已存在的不改任何字段；软删除行复活而非复用（授权不得落到不可见角色） ----
    # sys_role.code 全局唯一（含软删除行），「过滤软删除后重建同名行」会撞唯一约束；故对
    # 软删除行做复活（is_deleted 置回 False，对齐 ov_bootstrap 刷新超管账号的写法），既有
    # 的用户绑定与授权行随 id 保留，保证对账后角色一定可见可用。
    existing_roles: dict[str, RoleModel] = {row.code: row for row in (await db.execute(select(RoleModel))).scalars()}
    role_ids: dict[str, int] = {}
    for spec in ov_roles_specs():
        matched = existing_roles.get(spec.code)
        if matched is not None:
            if matched.is_deleted:
                matched.is_deleted = False
                roles_revived += 1
            role_ids[spec.code] = matched.id
            continue
        role = RoleModel(
            name=spec.name,
            code=spec.code,
            order=spec.order,
            status=0,
            data_scope=spec.data_scope,
            description=spec.description,
        )
        db.add(role)
        await db.flush()
        role_ids[spec.code] = role.id
        roles_created += 1

    # ---- 菜单行：先识别，再补建 / 修复（父行先于子行） ----
    all_menu_rows = (await db.execute(select(MenuModel))).scalars().all()
    registry_ids: set[int] = set()
    identified: dict[tuple[str, str], MenuModel] = {}
    unknown_ov_rows: list[MenuModel] = []
    parent_id_by_path: dict[str, int | None] = {}

    def _is_registry_child(row: MenuModel, spec: OvMenuRow) -> bool:
        """父行约束：顶级行父为空或父是注册表行（管理员误挪的行也要被识别修复）；子行父必须是注册表行。"""
        if spec.parent_route_path is None:
            return row.parent_id is None or row.parent_id in registry_ids
        expected = parent_id_by_path.get(spec.parent_route_path)
        return expected is not None and row.parent_id == expected

    for spec in MENU_REGISTRY:
        match: MenuModel | None = None
        for row in all_menu_rows:
            if row.type != spec.type:
                continue
            if spec.type == 3:
                if row.permission != spec.permission:
                    continue
            else:
                if row.route_path != spec.route_path:
                    continue
            if not _is_registry_child(row, spec):
                continue
            match = row
            break

        if match is None:
            parent_id = parent_id_by_path.get(spec.parent_route_path) if spec.parent_route_path else None
            row = MenuModel(
                name=spec.name,
                title=spec.title,
                type=spec.type,
                permission=spec.permission,
                route_name=spec.route_name,
                route_path=spec.route_path,
                component_path=spec.component_path,
                icon=spec.icon,
                order=spec.order,
                parent_id=parent_id,
                redirect=spec.redirect,
                hidden=spec.hidden,
                description=spec.description,
            )
            db.add(row)
            await db.flush()
            menus_created += 1
            registry_ids.add(row.id)
            identified[_registry_key(spec)] = row
            if spec.route_path:
                parent_id_by_path[spec.route_path] = row.id
        else:
            registry_ids.add(match.id)
            identified[_registry_key(spec)] = match
            if spec.route_path:
                parent_id_by_path[spec.route_path] = match.id
            expected_parent = parent_id_by_path.get(spec.parent_route_path) if spec.parent_route_path else None
            needs_repair = (
                match.permission != spec.permission
                or match.type != spec.type
                or match.parent_id != expected_parent
                or bool(match.hidden) != spec.hidden
            )
            if needs_repair:
                match.permission = spec.permission
                match.type = spec.type
                match.parent_id = expected_parent
                match.hidden = spec.hidden
                menus_repaired += 1

    # 不属于注册表的 ov: 行：只告警不删除
    for row in all_menu_rows:
        if row.permission and str(row.permission).startswith("ov:") and row.id not in registry_ids:
            unknown_ov_rows.append(row)
    if unknown_ov_rows:
        logger.warning(
            "发现不属于 OV 注册表的 ov:* 菜单行（只告警不删除）: {}",
            "、".join(f"{row.route_path or row.name}(permission={row.permission})" for row in unknown_ov_rows),
        )

    # ---- 授权：把「允许」的权限点所在行 + 祖先目录行补进 sys_role_menus ----
    existing_links: set[tuple[int, int]] = set(
        (await db.execute(select(RoleMenusModel.role_id, RoleMenusModel.menu_id))).all()
    )
    rows_by_path: dict[str, MenuModel] = {
        row.route_path: row for row in identified.values() if row.route_path
    }
    for code, allowed in _ROLE_ALLOWED.items():
        role_id = role_ids.get(code)
        if role_id is None:
            continue
        target_menu_ids: set[int] = set()
        for spec in MENU_REGISTRY:
            if spec.permission not in allowed:
                continue
            row = identified.get(_registry_key(spec))
            assert row is not None, f"注册表行 {spec.name} 应已识别或创建"
            target_menu_ids.add(row.id)
            if spec.parent_route_path:
                ancestor = rows_by_path.get(spec.parent_route_path)
                if ancestor is not None:
                    target_menu_ids.add(ancestor.id)
        for menu_id in sorted(target_menu_ids):
            if (role_id, menu_id) in existing_links:
                continue
            db.add(RoleMenusModel(role_id=role_id, menu_id=menu_id))
            existing_links.add((role_id, menu_id))
            links_added += 1

    # ---- D-02：ov_team_admin 补 FA 用户管理页最小授权（匹配行 + 沿 parent_id 上溯目录） ----
    team_admin_role_id = role_ids.get("ov_team_admin")
    if team_admin_role_id is not None:
        all_menus = (await db.execute(select(MenuModel))).scalars().all()
        menu_by_id = {row.id: row for row in all_menus}
        fa_target_ids: set[int] = set()
        for row in all_menus:
            if row.permission not in FA_TEAM_ADMIN_MENU_PERMISSIONS or row.type not in (2, 3):
                continue
            node: MenuModel | None = row
            visited: set[int] = set()
            while node is not None and node.id not in visited:
                visited.add(node.id)
                fa_target_ids.add(node.id)
                node = menu_by_id.get(node.parent_id) if node.parent_id is not None else None
        for menu_id in sorted(fa_target_ids):
            if (team_admin_role_id, menu_id) in existing_links:
                continue
            db.add(RoleMenusModel(role_id=team_admin_role_id, menu_id=menu_id))
            existing_links.add((team_admin_role_id, menu_id))
            fa_links_added += 1

    logger.info(
        "OV 权限对账完成：角色 +{}（{}），复活 {}，菜单 +{}，修复 {}，授权 +{}，FA 授权 +{}",
        roles_created,
        "、".join(spec.code for spec in ov_roles_specs()),
        roles_revived,
        menus_created,
        menus_repaired,
        links_added,
        fa_links_added,
    )
    return OVRbacSyncReport(
        roles_created=roles_created,
        menus_created=menus_created,
        menus_repaired=menus_repaired,
        links_added=links_added,
        roles_revived=roles_revived,
        fa_links_added=fa_links_added,
    )
