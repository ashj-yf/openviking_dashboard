"""core 层零静态依赖插件的守卫。

硬约束：``app/core``、``app/config``、``app/utils`` 不得 import ``app.plugin.*``（层次倒置与循环导入）。
``app/__init__.py`` 是唯一允许触碰插件的地方，且只允许函数内的延迟导入。

按 AST 判定静态 import 语句，而不是对源码做文本匹配：上游的插件发现器 ``app/core/discover.py``
本身就出现 ``app.plugin`` 字样（``importlib.import_module("app.plugin")`` 与注释），那是加载插件的
机制而不是对某个插件的静态依赖，不在本约束之内。
"""

from __future__ import annotations

import ast
from collections.abc import Iterable
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
GUARDED_FOLDERS = ("app/core", "app/config", "app/utils")
PLUGIN_PACKAGE = "app.plugin"


# ---------------------------------------------------------------------------
# 判定逻辑
# ---------------------------------------------------------------------------


def _is_plugin_module(module_name: str) -> bool:
    return module_name == PLUGIN_PACKAGE or module_name.startswith(f"{PLUGIN_PACKAGE}.")


def _imports_in(stmt: ast.stmt) -> list[tuple[ast.stmt, str]]:
    """一条 import 语句及其模块名：``import a.b`` 与 ``from a.b import x`` 都记为 ``a.b``。"""
    if isinstance(stmt, ast.Import):
        return [(stmt, alias.name) for alias in stmt.names]
    if isinstance(stmt, ast.ImportFrom) and stmt.level == 0:  # 相对导入没有模块名
        return [(stmt, stmt.module or "")]
    return []


def static_plugin_imports(tree: ast.AST) -> list[tuple[int, str]]:
    """文件里任何位置（含函数体内）静态导入插件包的语句：(行号, 模块名)。"""
    return [(node.lineno, module) for node in ast.walk(tree) for node, module in _imports_in(node) if _is_plugin_module(module)]


def module_level_plugin_imports(tree: ast.AST) -> list[tuple[int, str]]:
    """只看模块顶层（含顶层的 if / try / class 块，不进入函数体）的插件导入：(行号, 模块名)。

    函数体内的 ``from app.plugin... import ...`` 是延迟导入：调用时才解析，不构成模块导入期的依赖。
    """
    nodes: list[tuple[ast.stmt, str]] = []

    def _walk(stmts: Iterable[ast.stmt]) -> None:
        for stmt in stmts:
            if isinstance(stmt, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            nodes.extend(_imports_in(stmt))
            for field in ("body", "orelse", "finalbody"):
                _walk(getattr(stmt, field, None) or [])
            for handler in getattr(stmt, "handlers", None) or []:
                _walk(handler.body)

    _walk(tree.body)  # type: ignore[attr-defined]
    return [(node.lineno, module) for node, module in nodes if _is_plugin_module(module)]


def _parse(path: Path) -> ast.AST:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


# ---------------------------------------------------------------------------
# 对真实代码的守卫
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("folder", GUARDED_FOLDERS)
def test_core_config_utils_do_not_import_plugins(folder: str) -> None:
    offenders: dict[str, list[tuple[int, str]]] = {}
    for path in sorted((BACKEND_ROOT / folder).rglob("*.py")):
        hits = static_plugin_imports(_parse(path))
        if hits:
            offenders[path.relative_to(BACKEND_ROOT).as_posix()] = hits
    assert offenders == {}, f"{folder} 下的代码 import 了插件（层次倒置）：{offenders}"


def test_app_init_imports_plugins_only_lazily_inside_functions() -> None:
    assert module_level_plugin_imports(_parse(BACKEND_ROOT / "app" / "__init__.py")) == []


def test_plugin_discovery_is_dynamic_not_a_static_dependency() -> None:
    """上游插件发现器按名字动态加载插件：它出现 ``app.plugin`` 字样，但没有一条静态 import 语句。"""
    discover = BACKEND_ROOT / "app" / "core" / "discover.py"
    assert "app.plugin" in discover.read_text(encoding="utf-8")
    assert static_plugin_imports(_parse(discover)) == []


# ---------------------------------------------------------------------------
# 判定逻辑自身的负向验证：该报的必须报，不该报的不能误报
# ---------------------------------------------------------------------------


VIOLATIONS: dict[str, str] = {
    "plain-import": "import app.plugin.module_x.client\n",
    "aliased-import": "import app.plugin.module_x as mx\n",
    "from-import": "from app.plugin.module_x import client\n",
    "from-package": "from app.plugin import something\n",
    "among-other-names": "import json, app.plugin.module_x.client, os\n",
    "in-type-checking-block": "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from app.plugin.module_x.model import Row\n",
    "in-try-block": "try:\n    from app.plugin.module_x import client\nexcept ImportError:\n    client = None\n",
    "in-except-handler": "try:\n    pass\nexcept ImportError:\n    import app.plugin.module_x\n",
    "in-else-of-if": "if x:\n    pass\nelse:\n    import app.plugin.module_x\n",
    "in-class-body": "class A:\n    from app.plugin.module_x import client\n",
}

LAZY_OR_UNRELATED: dict[str, str] = {
    "lazy-in-function": "def register() -> None:\n    from app.plugin.module_x import client\n",
    "lazy-in-async-function": "async def f() -> None:\n    import app.plugin.module_x\n",
    "lazy-in-method": "class A:\n    def f(self) -> None:\n        from app.plugin import x\n",
    "dynamic-import": "import importlib\nmodule = importlib.import_module('app.plugin.module_x')\n",
    "lookalike-package-names": "from app.plugins import x\nimport app.pluginish\nfrom app.core.plugin_helper import y\n",
    "relative-import": "from .plugin import x\nfrom ..plugin import y\n",
    "ordinary-core-import": "from app.core.router_class import OperationLogRoute\nimport app.core.ov_identity\n",
}


@pytest.mark.parametrize("label", sorted(VIOLATIONS))
def test_guard_flags_module_level_plugin_imports(label: str) -> None:
    assert module_level_plugin_imports(ast.parse(VIOLATIONS[label])) != []


@pytest.mark.parametrize("label", sorted(LAZY_OR_UNRELATED))
def test_guard_does_not_flag_lazy_or_unrelated_code(label: str) -> None:
    assert module_level_plugin_imports(ast.parse(LAZY_OR_UNRELATED[label])) == []


def test_static_scan_is_stricter_than_module_level_scan() -> None:
    """core / config / utils 没有延迟导入的豁免：函数体内的插件导入同样算违规。"""
    lazy = ast.parse(LAZY_OR_UNRELATED["lazy-in-function"])
    assert static_plugin_imports(lazy) == [(2, "app.plugin.module_x")]
    for label in ("dynamic-import", "lookalike-package-names", "relative-import", "ordinary-core-import"):
        assert static_plugin_imports(ast.parse(LAZY_OR_UNRELATED[label])) == [], label
