"""菜单权限种子回归测试。

M9（DEC-044 / DEC-044a）把种子裁剪到保留集：系统管理（用户 / 角色 / 菜单 / 字典 /
参数 / 部门 / 日志）与监控管理（在线用户）。本文件随裁剪同步修订断言：

- 公共文件权限按钮挂在保留的日志管理页下，必须仍可分配；
- 保留页面的详情 / 查询权限仍在种子中；
- 已裁剪模块（ops / cache 监控）的按钮权限不再出现在种子里。
"""

import json
from pathlib import Path

MENU_SEED = Path(__file__).resolve().parents[1] / "sql" / "sys_menu.json"


def _walk(nodes):
    for node in nodes:
        yield node
        yield from _walk(node.get("children") or [])


def _permissions() -> set[str]:
    return {n.get("permission") for n in _walk(json.loads(MENU_SEED.read_text(encoding="utf-8"))) if n.get("permission")}


def test_common_file_permissions_are_assignable() -> None:
    permissions = _permissions()
    assert "module_common:file:upload" in permissions
    assert "module_common:file:download" in permissions


def test_detail_permissions_exist() -> None:
    """detail 按钮权限点存在性。DEC-060：FA 自带成员管理页恢复为种子保留行，
    user:detail 权限点随子树恢复；DEC-061：部门管理页恢复，dept:detail 随子树恢复。"""
    permissions = _permissions()
    assert "module_system:log:detail" in permissions
    assert "module_system:user:detail" in permissions
    assert "module_system:menu:detail" in permissions
    assert "module_system:dept:detail" in permissions


def test_pruned_module_permissions_removed() -> None:
    """DEC-044 裁剪的模块（ops / cache 监控等）权限点不得再出现在种子里。"""
    permissions = _permissions()
    assert not any(p.startswith(("module_ops:", "module_ai:", "module_generator:", "module_task:")) for p in permissions)
    assert "module_monitor:cache:detail" not in permissions
    assert "module_monitor:server:query" not in permissions
