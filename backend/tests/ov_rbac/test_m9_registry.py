"""M9 注册表完整性（简报 M9.4-1）：常量层面逐条对照对账表 3.2 与 DEC-036。

对账表 3.2 的 19 个权限点标识在此硬编码，作为独立对照——注册表改动若漂移，
本文件不会跟着漂移。
"""

from app.plugin.ov_rbac import (
    ENDPOINT_PERMISSION_MATRIX,
    MENU_DESCRIPTION,
    MENU_REGISTRY,
    OV_TEAM_ADMIN_ALLOWED,
    OV_USER_ALLOWED,
    OvMenuRow,
    OVUserRole,
    RoleSpec,
    ov_roles_specs,
)

#: 对账表 3.2 的 19 个权限点（硬编码独立对照）
CONTRACT_PERMISSIONS = {
    "ov:tenant:query",
    "ov:tenant:create",
    "ov:tenant:update",
    "ov:tenant:delete",
    "ov:tenant:sync",
    "ov:user:query",
    "ov:user:create",
    "ov:user:provision",
    "ov:user:role",
    "ov:user:reset_password",
    "ov:user:status",
    "ov:user:regenerate_key",
    "ov:user:delete",
    "ov:credential:view",
    "ov:audit:query",
    "ov:audit:ov",
    "ov:overview:summary",
    "ov:overview:observer",
    "ov:browse:view",
}

#: DEC-036 的九个视图路径（页面行 component_path 的独立对照）
DEC036_VIEW_PATHS = {
    "ov/overview/index",
    "ov/tenant/index",
    "ov/user/index",
    "ov/audit/index",
    "ov/credential/index",
    "ov/browse/skills/index",
    "ov/browse/search/index",
    "ov/browse/resources/index",
    "ov/browse/sessions/index",
}


def _rows() -> list[OvMenuRow]:
    return list(MENU_REGISTRY)


def test_menu_rows_and_permission_points_match_contract() -> None:
    """菜单行恰好 23 行（22 行带权限点 + 1 个目录行），权限点集合与对账表 3.2 逐字相同。

    简报 M9.1 正文写「20 行」，但其逐行枚举的表格是 23 行——19 个「权限点」≠ 19 行：
    ``ov:browse:view`` 按 DEC-036 落在四个 browse 页面行上。以表格为准（见任务报告）。
    """
    rows = _rows()
    assert len(rows) == 23
    with_permission = [row for row in rows if row.permission]
    assert len(with_permission) == 22
    assert {row.permission for row in with_permission} == CONTRACT_PERMISSIONS
    assert len(CONTRACT_PERMISSIONS) == 19


def test_route_paths_unique_and_parents_precede_children() -> None:
    """非空 route_path 在注册表内唯一；按钮行不带 route_path；每个子行的父行存在且在它之前。"""
    rows = _rows()
    seen_paths: set[str] = set()
    known_rows: dict[str, OvMenuRow] = {}
    for row in rows:
        if row.type == 3:
            assert row.route_path is None, f"按钮行不应带 route_path: {row.name}"
            assert row.route_name is None and row.component_path is None and row.icon is None
        else:
            assert row.route_path, f"type={row.type} 行必须有 route_path: {row.name}"
            assert row.route_path.startswith("/"), f"route_path 必须是绝对路径: {row.route_path}"
            assert row.route_path not in seen_paths, f"route_path 重复: {row.route_path}"
            seen_paths.add(row.route_path)
        if row.parent_route_path is None:
            known_rows[row.route_path] = row
        else:
            assert row.parent_route_path in known_rows, f"父行必须先于子行出现: {row.name}"
            parent = known_rows[row.parent_route_path]
            assert parent.type in (1, 2), f"按钮行的父级必须是目录或页面: {row.name}"
            known_rows[row.route_path] = row


def test_component_paths_match_dec036() -> None:
    """页面行的 component_path 与 DEC-036 的九个视图路径逐字相同；目录行不带 component_path。"""
    rows = _rows()
    page_paths = {row.component_path for row in rows if row.type == 2}
    assert page_paths == DEC036_VIEW_PATHS
    directory_rows = [row for row in rows if row.type == 1]
    assert [row.route_path for row in directory_rows] == ["/browse"]
    assert directory_rows[0].component_path is None


def test_menu_field_conventions() -> None:
    """name == title；目录行带 redirect（FA 读路径校验要求）；description 统一文案。"""
    for row in _rows():
        assert row.name == row.title, f"name 与 title 必须相同: {row.name}"
        assert row.description == MENU_DESCRIPTION
        if row.type == 1:
            assert row.redirect, f"目录行必须带 redirect（FA validator 硬约束）: {row.name}"


def test_endpoint_matrix_covers_42_operations_by_module() -> None:
    """端点矩阵恰好覆盖 42 个操作：user 12、tenant 6、credential 4、audit 2、overview 3、browse 15。"""
    entries = list(ENDPOINT_PERMISSION_MATRIX)
    assert len(entries) == 42

    def _count(prefix: str, size: int) -> int:
        hit = [(m, p) for m, p, perm in entries if p.startswith(prefix)]
        assert len(hit) == size, f"{prefix} 期望 {size} 个操作，实际 {len(hit)}: {hit}"
        return len(hit)

    assert _count("/ov_user", 12) == 12
    assert _count("/ov_tenant", 6) == 6
    assert _count("/ov_credential", 4) == 4
    assert _count("/ov_audit", 2) == 2
    assert _count("/ov_overview", 3) == 3
    assert _count("/ov_browse", 15) == 15
    # (METHOD, path) 不重复
    keys = [(m, p) for m, p, _ in entries]
    assert len(set(keys)) == 42


def test_endpoint_matrix_permissions_within_contract() -> None:
    """矩阵中出现的每个权限点都在 19 个标识内；/me 与 /change-password 记为「无需权限点」。"""
    for method, path, permission in ENDPOINT_PERMISSION_MATRIX:
        if (method, path) in (("GET", "/ov_user/me"), ("POST", "/ov_user/change-password")):
            assert permission is None
        else:
            assert permission in CONTRACT_PERMISSIONS, f"{method} {path} 的权限点越界: {permission}"


def test_role_matrix_matches_contract_32() -> None:
    """角色授权矩阵与对账表 3.2 的 19 × 3 期望逐条一致（在此硬编码逐行期望）。"""
    # (权限点, team_admin 允许?, user 允许?) —— 平台管理员靠 is_superuser 直通，不设期望行
    expected: dict[str, tuple[bool, bool]] = {
        "ov:tenant:query": (False, False),
        "ov:tenant:create": (False, False),
        "ov:tenant:update": (False, False),
        "ov:tenant:delete": (False, False),
        "ov:tenant:sync": (False, False),
        "ov:user:query": (True, False),
        "ov:user:create": (True, False),
        "ov:user:provision": (False, False),
        "ov:user:role": (False, False),
        "ov:user:reset_password": (True, False),
        "ov:user:status": (True, False),
        "ov:user:regenerate_key": (True, False),
        "ov:user:delete": (True, False),
        "ov:credential:view": (True, True),
        "ov:audit:query": (True, False),
        "ov:audit:ov": (False, False),
        "ov:overview:summary": (True, False),
        "ov:overview:observer": (False, False),
        "ov:browse:view": (True, True),
    }
    assert set(expected) == CONTRACT_PERMISSIONS
    for permission, (team_admin, user) in expected.items():
        assert (permission in OV_TEAM_ADMIN_ALLOWED) == team_admin, f"team_admin × {permission}"
        assert (permission in OV_USER_ALLOWED) == user, f"user × {permission}"


def test_role_specs_follow_brief() -> None:
    """两个 OV 角色的编码 / 名称 / order / data_scope 与简报 M9.1 一致。"""
    specs = {spec.code: spec for spec in ov_roles_specs()}
    assert set(specs) == {"ov_team_admin", "ov_user"}
    team_admin: RoleSpec = specs["ov_team_admin"]
    assert team_admin.name == "团队管理员" and team_admin.order == 4 and team_admin.data_scope == 1
    user: RoleSpec = specs["ov_user"]
    assert user.name == "OV 普通用户" and user.order == 5 and user.data_scope == 1
    assert OVUserRole.TEAM_ADMIN == "ov_team_admin" and OVUserRole.USER == "ov_user"
