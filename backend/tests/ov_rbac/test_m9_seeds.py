"""M9.0 种子数据清理（DEC-044 / DEC-044a）与空库自举验收。

直接解析 ``backend/sql/`` 的种子文件逐项断言；空库自举经 ``seeded_client`` 夹具
（建表 + FA 真实种子导入路径，不含对账）观察库中状态。
"""

import json
from pathlib import Path

import pytest
from sqlalchemy import select

from app.modules.system.menu.model import MenuModel
from app.modules.system.params.model import ParamsModel

BASE_DIR = Path(__file__).resolve().parents[2]
SQL_DIR = BASE_DIR / "sql"
FRONTEND_VIEWS_DIR = BASE_DIR.parent / "frontend" / "src" / "views"

MENU_SEED = json.loads((SQL_DIR / "sys_menu.json").read_text(encoding="utf-8"))
PARAM_SEED = {item["config_key"]: item for item in json.loads((SQL_DIR / "sys_param.json").read_text(encoding="utf-8"))}
USER_SEED = json.loads((SQL_DIR / "sys_user.json").read_text(encoding="utf-8"))
VERSION_SEED = json.loads((SQL_DIR / "sys_version.json").read_text(encoding="utf-8"))


def _walk(nodes):
    for node in nodes:
        yield node
        yield from _walk(node.get("children") or [])


def _find(nodes, route_path: str) -> dict | None:
    for node in _walk(nodes):
        if node.get("route_path") == route_path:
            return node
    return None


def test_menu_seed_trimmed_to_retained_set() -> None:
    """保留集逐项对照（DEC-044a：系统管理含参数管理）——保留页面的名称与相对路径全部列出。"""
    retained_pages = [
        # (一级目录, 页面名称, 页面 route_path, component_path)
        ("/system", "菜单管理", "menu", "module_system/menu/index"),
        ("/system", "字典管理", "dict", "module_system/dict/index"),
        ("/system", "参数管理", "param", "module_system/params/index"),
        ("/system", "部门管理", "dept", "module_system/dept/index"),
        ("/system", "角色管理", "role", "module_system/role/index"),
        ("/system", "用户管理", "user", "module_system/user/index"),
        ("/system", "日志管理", "log", "module_system/log/index"),
        ("/monitor", "在线用户", "online", "module_monitor/online/index"),
    ]
    roots = {node.get("route_path"): node for node in MENU_SEED}
    assert set(roots) == {"/system", "/monitor"}, f"顶层目录应只剩系统管理与监控管理: {set(roots)}"
    pages = {node.get("route_path") for node in _walk(MENU_SEED) if node.get("type") == 2}
    for parent, name, route_path, component_path in retained_pages:
        page = _find(MENU_SEED, route_path)
        assert page is not None, f"保留页面缺失: {name}"
        assert page.get("name") == name and page.get("title") == name
        assert page.get("component_path") == component_path
        # 页面必须仍在保留目录之下（route_path 是相对父目录的路径）
        assert route_path in {c.get("route_path") for c in roots[parent].get("children") or []}
        assert route_path in pages
    # DEC-059 收口 redirect 至保留集首个子页（原 /system/dept 指向已裁页面）；
    # DEC-060 反转：用户管理页恢复为种子保留行（自带成员管理为主入口），redirect 不变
    assert roots["/system"].get("redirect") == "/system/menu"


def test_menu_seed_pruned_rows_removed() -> None:
    """被裁剪的页面 / 目录不得残留（DEC-061：部门管理已随 FA 部门页恢复而移出该集合）。"""
    removed_route_paths = {
        "position",
        "notice",
        "ticket",
        "version/list",
        "server",
        "cache",
    }
    removed_roots = {"/swagger", "/generator", "/ai", "/task", "/ops", "/app/home", "/app/colleague", "/app/attendance", "/app/message", "/app/mine"}
    for route_path in removed_route_paths:
        assert _find(MENU_SEED, route_path) is None, f"被裁页面仍残留: {route_path}"
    for root_path in removed_roots:
        assert _find(MENU_SEED, root_path) is None, f"被裁目录仍残留: {root_path}"


def test_menu_seed_no_pruned_module_permissions_or_components() -> None:
    """清理后不得再有指向已裁模块的 component_path，也不得再有对应前缀的权限点。"""
    forbidden_components = ("module_ai", "module_generator", "module_ops", "module_task", "module_swagger")
    forbidden_permission_prefixes = ("module_ai:", "module_generator:", "module_ops:", "module_task:")
    for node in _walk(MENU_SEED):
        component = node.get("component_path") or ""
        assert not component.startswith(forbidden_components), f"component_path 残留: {component}"
        permission = node.get("permission") or ""
        assert not permission.startswith(forbidden_permission_prefixes), f"权限点残留: {permission}"
        assert not component.startswith("module_swagger"), f"component_path 残留: {component}"


def test_param_seed_values() -> None:
    """sys_param 的 config_value 与简报 M9.0 表逐项一致；演示模式相关四项不动。"""
    expected = {
        "logo_url": "/api/v1/static/image/logo.svg",
        "favicon": "/api/v1/static/image/favicon.ico",
        "login_bg": "/api/v1/static/image/background.svg",
        "copyright": "Copyright © 2026 OpenViking Dashboard",
        "keep_record": "",
        "help_doc": "",
        "privacy": "",
        "clause": "",
        "git_code": "",
        "sys_name": "OpenViking Dashboard",
        "login_title": "OpenViking Dashboard",
        "login_subtitle": "团队、用户密钥与数据看板的统一管理台",
        "version": "0.1.0",
    }
    for key, value in expected.items():
        assert PARAM_SEED[key]["config_value"] == value, f"config_key={key}"
    untouched = {"demo_enable": "off", "ip_white_list": '["127.0.0.1"]', "ip_black_list": "[]", "ip_location_enable": "on"}
    for key, value in untouched.items():
        assert PARAM_SEED[key]["config_value"] == value, f"不应改动的 config_key={key}"
    assert set(PARAM_SEED) == set(expected) | set(untouched)


def test_user_seed_avatars_are_local() -> None:
    """三个种子用户的 avatar 改为站内路径，其余字段不动。"""
    assert [user["username"] for user in USER_SEED] == ["super", "admin", "user"]
    for user in USER_SEED:
        assert user["avatar"] == "/api/v1/static/image/avatar.png"


def test_version_seed_is_empty() -> None:
    """sys_version.json 置空：代码与测试不依赖种子行（test_integration_version_pg 自建自清）。"""
    assert VERSION_SEED == []


def test_no_upstream_domain_or_icp_in_sql_seeds() -> None:
    """backend/sql/ 下任何文件都不得含有 fastapiadmin.com 与 ICP 备案号字样。"""
    for path in sorted(SQL_DIR.glob("*.json")):
        text = path.read_text(encoding="utf-8")
        assert "fastapiadmin" not in text, f"{path.name} 含上游域名"
        assert "ICP" not in text, f"{path.name} 含备案号字样"
        assert "陕ICP" not in text, f"{path.name} 含备案号字样"


def test_seed_component_paths_map_to_frontend_views() -> None:
    """种子里每个页面行的 component_path 必须对应 frontend/src/views/ 下的视图文件。

    M12 已合入 FA 前端工程（frontend/src/views/ 已就位）；若前端目录缺失（回到旧 React
    工程的中间态）则按简报要求 skip。
    """
    if not (FRONTEND_VIEWS_DIR / "module_system" / "user" / "index.vue").exists():
        pytest.skip("frontend/ 尚为旧 React 工程（M12 未合入），视图路径断言待集成分支复跑")
    for node in _walk(MENU_SEED):
        component = node.get("component_path")
        if not component:
            continue
        assert (FRONTEND_VIEWS_DIR / f"{component}.vue").exists() or (
            FRONTEND_VIEWS_DIR / component / "index.vue"
        ).exists(), f"component_path 无对应视图: {component}"


async def test_bootstrap_menu_rows_equal_seed_nodes(seeded_env) -> None:
    """空库自举（跑完 FA 种子导入）后：sys_menu 行数等于种子节点数。"""
    seed_count = sum(1 for _ in _walk(MENU_SEED))
    async with seeded_env.session_factory() as db:
        rows = (await db.execute(select(MenuModel.id))).all()
    assert len(rows) == seed_count, f"sys_menu 行数 {len(rows)} != 种子节点数 {seed_count}"


async def test_bootstrap_param_values_and_demo_off(seeded_env) -> None:
    """空库自举后：sys_param（表名单数）各值与文件一致，演示模式仍为关闭。"""
    async with seeded_env.session_factory() as db:
        rows = (await db.execute(select(ParamsModel.config_key, ParamsModel.config_value))).all()
    stored = dict(rows)
    for key, item in PARAM_SEED.items():
        assert stored[key] == item["config_value"], f"config_key={key}"
    assert stored["demo_enable"] == "off"
