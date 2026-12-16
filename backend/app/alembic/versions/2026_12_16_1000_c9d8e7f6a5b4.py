"""系统管理菜单收口（DEC-059）：redirect 修正 + 种子保留集外菜单行清理

三项数据收敛，幂等可重复执行：

1. 系统管理目录 ``redirect``：``/system/dept`` 指向的部门页在 DEC-044a 已从种子裁剪
   且前端无对应视图（点击目录落 404 兜底页），改指保留集首个子页 ``/system/menu``；
2. 删除「用户管理」页行及其按钮子行（DEC-059：OV 用户页 ``/users`` 是账号生命周期
   唯一入口，FA 系统用户页不再保留菜单入口；API 仍在挂载，契约快照不受影响）；
3. 存量库收敛（DEC-044a 补账）：早期种子初始化的库可能仍残留被裁模块的菜单行
   （dept/position/notice/ticket/version/list/server/cache 与 /swagger 等目录），
   连同其按钮子行与 ``sys_role_menus`` 授权关联一并删除，使存量库菜单收敛到当前
   种子保留集。页面行按「/system 下的相对路径」匹配，不影响 OV 注册表行（顶级
   ``/tenants`` ``/users`` 等绝对路径）。

实现约束：全部语句用 ``op.execute`` 静态 SQL（匹配值是代码常量白名单，无外部输入），
保证离线渲染（``alembic upgrade --sql``，见 ``tests/ov_domain/test_migration.py``）与
在线执行、SQLite / PostgreSQL 双方言都可用；``WITH RECURSIVE`` 两方言均支持。

``sys_dept`` 表与 ``sys_user.dept_id`` 列保留不动（基座遗留依赖，种子用户仍引用
系统部门行）；DeptRouter 自本迁移对应的代码版本起不再挂载（routers.py）。

downgrade 不恢复被删菜单行（删除对象是种子配置行而非业务数据；如需恢复，重新执行
种子导入），仅回滚 redirect 指向。
"""

from collections.abc import Sequence

from alembic import op

revision: str = "c9d8e7f6a5b4"
down_revision: str | None = "b7c3e9f2a8d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: 种子保留集之外的页面行（/system 下的相对 route_path）；"user" 为 DEC-059 新增下线
_PRUNED_PAGE_PATHS: tuple[str, ...] = (
    "user",
    "dept",
    "position",
    "notice",
    "ticket",
    "version/list",
    "server",
    "cache",
)
#: 被裁的一级目录（绝对 route_path）
_PRUNED_ROOT_PATHS: tuple[str, ...] = (
    "/swagger",
    "/generator",
    "/ai",
    "/task",
    "/ops",
    "/app/home",
    "/app/colleague",
    "/app/attendance",
    "/app/message",
    "/app/mine",
)

_REDIRECT_FORWARD_SQL = (
    "UPDATE sys_menu SET redirect = '/system/menu'"
    " WHERE type = 1 AND route_path = '/system' AND redirect = '/system/dept'"
)
_REDIRECT_BACK_SQL = (
    "UPDATE sys_menu SET redirect = '/system/dept'"
    " WHERE type = 1 AND route_path = '/system' AND redirect = '/system/menu'"
)


def _in_list(values: Sequence[str]) -> str:
    """白名单常量内联为 SQL IN 列表（值全部来自本模块常量，不含引号等元字符）。"""
    return ", ".join(f"'{value}'" for value in values)


def _doomed_cte_sql() -> str:
    """收集保留集外菜单行（页面行按 /system 下相对路径匹配、目录行按绝对路径匹配）
    及其全部后代（按钮 / 子页）的递归 CTE 前缀。"""
    return (
        "WITH RECURSIVE doomed AS ("
        "  SELECT id FROM sys_menu"
        f"  WHERE (type = 2 AND route_path IN ({_in_list(_PRUNED_PAGE_PATHS)})"
        "         AND parent_id IN (SELECT id FROM sys_menu WHERE type = 1 AND route_path = '/system'))"
        f"      OR (type = 1 AND route_path IN ({_in_list(_PRUNED_ROOT_PATHS)}))"
        "  UNION ALL"
        "  SELECT c.id FROM sys_menu c JOIN doomed d ON c.parent_id = d.id"
        ") "
    )


def upgrade() -> None:
    op.execute(_REDIRECT_FORWARD_SQL)
    op.execute(_doomed_cte_sql() + "DELETE FROM sys_role_menus WHERE menu_id IN (SELECT id FROM doomed)")
    op.execute(_doomed_cte_sql() + "DELETE FROM sys_menu WHERE id IN (SELECT id FROM doomed)")


def downgrade() -> None:
    op.execute(_REDIRECT_BACK_SQL)
