"""M3a.2 OpenVikingError → FA 错误信封（C2 / DEC-028 / DEC-051）。

- HTTP 状态码与 ``code`` 取自 ``exc.status_code``（透传 OV 的 4xx / 5xx），``data.ov_status`` 在任何环境下都保留；
- 唯一例外（DEC-051）：OV 的 401 对外返回 HTTP 502——FA 前端拦截器把任何 HTTP 401 当作会话失效并
  无上限地「刷新令牌 + 重放原请求」，透传会让浏览器无限循环。
"""

import ast
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.responses import Response
from fastapi.testclient import TestClient

from app import create_app, register_exceptions
from app.common.enums import EnvironmentEnum
from app.config.path_conf import BASE_DIR
from app.config.setting import settings
from app.core.logger import logger
from app.plugin.module_ov_openviking import OpenVikingError
from app.plugin.module_ov_openviking.errors import openviking_error_handler, register_openviking_errors

_OV_MESSAGE = "OpenViking 拒绝了该请求"
_ENVELOPE_KEYS = {"code", "msg", "data", "status_code", "success"}
_APP_DIR = BASE_DIR / "app"


@contextmanager
def _captured_logs() -> Iterator[list[str]]:
    """捕获 loguru 日志文本（FA 的 logger 是 loguru，pytest 的 caplog 捕获不到）。"""
    sink: list[str] = []

    def _write(message: str) -> None:
        sink.append(message.rstrip("\n"))  # loguru 的消息带结尾换行

    handler_id = logger.add(_write, level="DEBUG", format="{level} | {message}")
    try:
        yield sink
    finally:
        logger.remove(handler_id)


def _probe_app() -> FastAPI:
    """最小应用：走与应用工厂 ``create_app()`` 相同的 ``register_exceptions``（FA 兜底处理器 + OV 处理器），并挂探针路由。"""
    application = FastAPI()
    register_exceptions(application)

    @application.get("/probe/{ov_status}")
    async def probe(ov_status: int) -> None:
        raise OpenVikingError(ov_status, _OV_MESSAGE, path="/api/v1/probe")

    return application


def _get(ov_status: int) -> Response:
    return TestClient(_probe_app(), raise_server_exceptions=False).get(f"/probe/{ov_status}")


@pytest.mark.parametrize("ov_status", [404, 422, 503])
def test_ov_status_is_passed_through(ov_status: int) -> None:
    response = _get(ov_status)
    assert response.status_code == ov_status
    body = response.json()
    assert set(body) == _ENVELOPE_KEYS
    assert body["success"] is False
    assert body["code"] == ov_status
    assert body["status_code"] == ov_status
    assert body["data"] == {"ov_status": ov_status}
    assert body["msg"] == _OV_MESSAGE


def test_ov_401_is_returned_as_http_502() -> None:
    response = _get(401)
    assert response.status_code == 502
    body = response.json()
    assert set(body) == _ENVELOPE_KEYS
    assert body["success"] is False
    assert body["code"] == 502
    assert body["status_code"] == 502
    assert body["data"] == {"ov_status": 401}
    assert body["msg"] == _OV_MESSAGE


@pytest.mark.parametrize("ov_status", [404, 503, 401])
def test_ov_status_data_survives_in_prod(monkeypatch: pytest.MonkeyPatch, ov_status: int) -> None:
    """FA 的 CustomException 处理器在 PROD 下会把 data 置空；OV 处理器不得照做。"""
    monkeypatch.setattr(settings, "ENVIRONMENT", EnvironmentEnum.PROD)
    body = _get(ov_status).json()
    assert body["data"] == {"ov_status": ov_status}


def test_register_openviking_errors_is_wired_into_app_factory() -> None:
    """注册点在应用工厂（DEC-028）：应用创建阶段即完成注册，且与 FA 的兜底 Exception 处理器并存。"""
    application = create_app()
    assert application.exception_handlers[OpenVikingError] is openviking_error_handler
    assert Exception in application.exception_handlers
    bare = FastAPI()
    register_openviking_errors(bare)
    assert bare.exception_handlers[OpenVikingError] is openviking_error_handler


def _plugin_imports(path: Path) -> list[str]:
    """文件里对 ``app.plugin.*`` 的 import 语句（含函数内的延迟导入），返回「模块名@所在函数」。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: list[str] = []

    def _walk(node: ast.AST, scope: str) -> None:
        for child in ast.iter_child_nodes(node):
            child_scope = scope
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
                child_scope = f"{scope}.{child.name}" if scope else child.name
            if isinstance(child, ast.Import | ast.ImportFrom):
                names = [alias.name for alias in child.names] if isinstance(child, ast.Import) else [child.module or ""]
                found.extend(f"{name}@{scope}" for name in names if name.split(".")[:2] == ["app", "plugin"])
            _walk(child, child_scope)

    _walk(tree, "<module>")
    return found


def test_core_layer_does_not_import_plugins() -> None:
    """硬约束：core 层（app/core、app/config、app/utils）不得 import app.plugin.*。

    ``grep "app.plugin"`` 在本仓库不能当作这项判据：上游 ``app/core/discover.py`` 是插件发现器，用字符串拼出
    包名做动态导入（文档字符串与 .pyc 也会被 grep 命中），与「core 依赖插件代码」不是一回事，故按 AST 判定 import 语句。
    """
    offenders = {str(path.relative_to(_APP_DIR)): _plugin_imports(path) for name in ("core", "config", "utils") for path in sorted((_APP_DIR / name).rglob("*.py")) if _plugin_imports(path)}
    assert offenders == {}, f"core 层 import 了插件: {offenders}"


def test_app_factory_imports_plugin_only_inside_register_exceptions() -> None:
    """唯一例外：app/__init__.py 只在 register_exceptions() 函数体内延迟导入 OV 插件，模块顶层不导入。"""
    assert [item.rsplit("@", 1)[1] for item in _plugin_imports(_APP_DIR / "__init__.py")] == ["<module>.register_exceptions"]


@pytest.mark.parametrize(("ov_status", "expected_level"), [(401, "WARNING"), (403, "WARNING"), (404, "WARNING"), (422, "WARNING"), (500, "ERROR"), (503, "ERROR")])
async def test_log_level_and_content(ov_status: int, expected_level: str) -> None:
    """5xx 记 error、其余记 warning；只记方法、路径、ov_status（不记 OV 消息与密钥）。"""
    request = SimpleNamespace(method="GET", url=SimpleNamespace(path="/api/v1/ov_tenant/list"))
    with _captured_logs() as logs:
        response = await openviking_error_handler(request, OpenVikingError(ov_status, _OV_MESSAGE, path="/api/v1/tenants"))
    assert [line.split(" | ", 1)[0] for line in logs] == [expected_level]
    assert logs[0].endswith(f"GET /api/v1/ov_tenant/list | ov_status={ov_status}")
    assert _OV_MESSAGE not in logs[0]
    assert response.status_code == (502 if ov_status == 401 else ov_status)
