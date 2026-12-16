"""DEC-061：恢复 FA 部门管理页菜单行 + OV 团队管理页入口撤下（hidden）

用户拍板（2026-12-16）：部门管理恢复 FA 自带页（系统管理→部门管理，含增删改查与
启停），OV 自定义的「团队管理」入口撤下。

1. **重建「部门管理」子树**——DEC-044a / DEC-059 曾把部门页从种子菜单裁剪（当时前端
   无部门视图、部门树仅作自带用户页内部数据源）；本迁移从 ``backend/sql/sys_menu.json``
   （镜像内随 ``COPY backend/`` 就位）原样读回「部门管理」页行 + 6 个按钮行
   （新增 / 编辑 / 删除 / 状态变更 / 详情 / 查询），逐行
   ``INSERT ... SELECT ... WHERE NOT EXISTS``（幂等；新库由种子自带、行已存在时跳过）。
   行内容与种子逐字一致，列取种子键集 + ``uuid`` / ``is_deleted`` / ``created_time`` /
   ``updated_time``（后者无 server_default，原生 INSERT 必须显式给值；``scope`` 走
   ``server_default``）。识别谓词：页行按 ``route_path`` + 父行，按钮行
   （``route_path`` 为 NULL）按 ``permission`` + 父行——与 ``ov_rbac.sync_ov_rbac`` 的
   识别口径同构。
2. **OV 团队管理入口撤下**——``/tenants`` 页行 ``hidden`` 置 TRUE：侧栏（含超管）不再
   展示，路由注册 / 权限点 / 角色授权 / API 全链保留（恢复入口将 hidden 翻回即可，或由
   ``ov_rbac.sync_ov_rbac`` 的结构字段对账自动收敛到注册表值）。

实现约束与 ``c9d8e7f6a5b4`` / ``e0d9c8b7a6f5`` 相同：全部语句为静态 SQL（匹配值来自代码与
种子常量），离线渲染与在线执行、SQLite / PostgreSQL 双方言可用（时间戳统一
``CURRENT_TIMESTAMP``）。

downgrade 对称回滚：删除本迁移重建的「部门管理」子树（含授权关联）并回退 ``/tenants``
hidden 标记。
"""

import json
from collections.abc import Sequence
from pathlib import Path
from uuid import uuid4

from alembic import op

revision: str = "f1e0d9c8b7a6"
down_revision: str | None = "e0d9c8b7a6f5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: 种子里「部门管理」子树的定位键（/system 下的页行 route_path）
_PAGE_PATH = "dept"
_ROOT_PATH = "/system"

#: 种子行键 → sys_menu 列（ModelMixin 必填列 uuid/is_deleted/created_time/updated_time 单独处理）
_SEED_COLUMNS = (
    "name",
    "type",
    "icon",
    "order",
    "permission",
    "route_name",
    "route_path",
    "component_path",
    "status",
    "keep_alive",
    "hidden",
    "always_show",
    "title",
    "params",
    "affix",
    "redirect",
    "description",
    "link",
    "is_iframe",
    "is_hide_tab",
    "active_path",
    "show_badge",
    "show_text_badge",
)


def _sql_literal(value: object) -> str:
    """种子常量转 SQL 字面值（值全部来自仓库内种子文件，无外部输入）。"""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (list, dict)):
        return "'" + json.dumps(value, ensure_ascii=False).replace("'", "''") + "'"
    return "'" + str(value).replace("'", "''") + "'"


def _dept_subtree() -> dict:
    """从种子文件读回「部门管理」子树（文件随镜像 COPY backend/ 就位）。"""
    seed = Path(__file__).resolve().parents[3] / "sql" / "sys_menu.json"
    data = json.loads(seed.read_text(encoding="utf-8"))
    sysroot = next(r for r in data if r.get("route_path") == _ROOT_PATH)
    return next(c for c in sysroot["children"] if c.get("route_path") == _PAGE_PATH)


def _root_select() -> str:
    return f"(SELECT id FROM sys_menu WHERE type = 1 AND route_path = '{_ROOT_PATH}')"


def _page_select() -> str:
    return (
        "(SELECT id FROM sys_menu WHERE type = 2"
        f" AND route_path = '{_PAGE_PATH}' AND parent_id = {_root_select()})"
    )


def _row_where(row: dict, parent_select: str) -> str:
    """行识别谓词：带 route_path 的行按路径 + 父行；按钮行（route_path 为 NULL，
    SQL 中 ``= NULL`` 恒假）按 permission + 父行——与 sync_ov_rbac 同构。"""
    if row.get("route_path"):
        return f"type = {row['type']} AND route_path = '{row['route_path']}' AND parent_id = {parent_select}"
    return (
        f"type = {row['type']} AND permission = '{row['permission']}'"
        f" AND parent_id = {parent_select}"
    )


def _insert_stmt(row: dict, parent_select: str) -> str:
    """单行 INSERT ... SELECT ... WHERE NOT EXISTS（幂等；parent 经子查询解析）。"""
    columns = ["uuid", "is_deleted", "created_time", "updated_time", "parent_id", *_SEED_COLUMNS]
    values = [
        f"'{uuid4()}'",
        "FALSE",
        "CURRENT_TIMESTAMP",
        "CURRENT_TIMESTAMP",
        parent_select,
        *(_sql_literal(row.get(col)) for col in _SEED_COLUMNS),
    ]
    return (
        f"INSERT INTO sys_menu ({', '.join(f'\"{c}\"' for c in columns)}) "
        f"SELECT {', '.join(values)} "
        f"WHERE NOT EXISTS (SELECT 1 FROM sys_menu WHERE {_row_where(row, parent_select)})"
    )


def upgrade() -> None:
    subtree = _dept_subtree()
    root = _root_select()
    page = _page_select()
    op.execute(_insert_stmt(subtree, root))
    for button in subtree.get("children") or []:
        op.execute(_insert_stmt(button, page))
    op.execute(
        "UPDATE sys_menu SET hidden = TRUE"
        " WHERE type = 2 AND route_path = '/tenants' AND parent_id IS NULL AND hidden = FALSE"
    )


def downgrade() -> None:
    page = _page_select()
    cte = (
        "WITH RECURSIVE restored AS ("
        f"  SELECT id FROM sys_menu WHERE id = {page}"
        "  UNION ALL"
        "  SELECT c.id FROM sys_menu c JOIN restored r ON c.parent_id = r.id"
        ") "
    )
    op.execute(cte + "DELETE FROM sys_role_menus WHERE menu_id IN (SELECT id FROM restored)")
    op.execute(cte + "DELETE FROM sys_menu WHERE id IN (SELECT id FROM restored)")
    op.execute(
        "UPDATE sys_menu SET hidden = FALSE"
        " WHERE type = 2 AND route_path = '/tenants' AND parent_id IS NULL AND hidden = TRUE"
    )
