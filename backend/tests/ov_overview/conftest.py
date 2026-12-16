"""OV 总览插件测试包（M11）共享夹具。

搭建方式由 ``tests/_ov_support/b_support`` 提供（M16 换装，对账基准见 BLUEPRINT.md §2.3；
与 M9 的 ``tests/ov_rbac/conftest.py`` 同构）：每个测试模块各自获得独立的应用实例与独立的
临时 SQLite 库（PG 专项跑 ``TEST_DB_NAME`` 指定的库），按真实启动顺序完成「建表 → FA 种子
导入 → 启动对账 sync_ov_rbac」；请求经 ``dependency_overrides`` 指向本包会话工厂，认证走
真实登录路径，OV 调用一律命中 M4 的 ``set_test_transport`` 测试传输层，绝不访问真实网络。

夹具：

- ``synced_env`` / ``synced_client``：种子自举 + 启动对账一次——三角色账号与
  ``/healthz`` 探活用例的基线；
- ``accounts``：两个团队 + 三角色账号 + 无团队团队管理员 + 改密门禁账号的已登录会话。
"""

from collections.abc import Generator

import pytest
from _ov_support.b_support import (
    ModuleEnv,
    make_accounts_fixture,
    make_module_db_uri,
    open_isolated_env,
)
from _ov_support.b_support import (
    build_isolated_app as _build_app,
)
from _ov_support.b_support import (
    mock_redis_scan_support_isolated as _mock_redis_scan_support,
)
from _ov_support.common import _ov_transport_sandbox, make_pin_ov_root_key
from fastapi.testclient import TestClient

__all__ = [
    "TEST_ROOT_KEY",
    "_build_app",
    "_mock_redis_scan_support",
    "_ov_transport_sandbox",
    "_pin_ov_root_key",
    "accounts",
    "synced_client",
    "synced_env",
]

TEST_ROOT_KEY = "ov-overview-test-root-key"

_module_db_uri = make_module_db_uri("ov_overview_test_")

_pin_ov_root_key = make_pin_ov_root_key(TEST_ROOT_KEY)


@pytest.fixture(scope="module")
def synced_env(request) -> Generator[ModuleEnv, None, None]:
    """种子自举 + 启动对账（sync_ov_rbac）：本包所有测试模块的基线环境。"""
    yield from open_isolated_env(request, module_db_uri=_module_db_uri, sync=True)


@pytest.fixture(scope="module")
def synced_client(synced_env: ModuleEnv) -> TestClient:
    return synced_env.client


accounts = make_accounts_fixture(
    login_keys=("team_admin_a", "team_admin_b", "member_a", "member_b", "gate_user", "team_admin_no_tenant"),
    include_no_tenant=True,
)
