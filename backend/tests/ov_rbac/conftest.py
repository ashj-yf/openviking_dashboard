"""OV RBAC 测试包（M9）共享夹具。

与根 conftest 的共享应用完全隔离（M16 换装：结构由 ``tests/_ov_support/b_support`` 提供，
对账基准见 BLUEPRINT.md §2.3）：每个测试模块各自获得独立的应用实例与独立的临时
SQLite 库（PG 专项跑 ``TEST_DB_NAME`` 指定的库），按真实启动顺序完成「建表 → FA 种子
导入 → （按需）启动对账 sync_ov_rbac」；请求经 ``dependency_overrides`` 指向本包会话
工厂，认证走真实登录路径（``LoginService._collect_permissions`` 全链路），OV 调用一律
命中 M4 的 ``set_test_transport`` 测试传输层，绝不访问真实网络。

夹具：

- ``seeded_env`` / ``seeded_client``：种子自举（不含对账）——供种子与自举断言观察
  「FA 种子刚导入、尚未对账」的状态；
- ``synced_env`` / ``synced_client``：种子自举 + 启动对账一次——三角色矩阵、门禁扫描
  与路由对账测试的基线；
- ``accounts``：两个团队 + 三个看板角色（超管 / 团队管理员 / 普通成员）的已登录会话，
  以及门禁 / 越权用例所需的特殊账号。

模块级隔离的原因：``test_m9_seeds`` 需要观察「未对账」的库，而 ``test_m9_sync`` 需要
精确断言对账首次运行的新增计数——共享一个 session 级库会让两者互相污染。
"""

from collections.abc import Generator

import pytest
from _ov_support.b_support import (
    ModuleEnv,
    iter_api_routes,
    make_accounts_fixture,
    make_module_db_uri,
    open_isolated_env,
    run_rbac_sync,
)
from _ov_support.b_support import (
    login_raw as _login_raw,
)
from _ov_support.b_support import (
    make_accounts as _make_accounts,
)
from _ov_support.b_support import (
    mock_redis_scan_support_isolated as _mock_redis_scan_support,
)
from _ov_support.common import _ov_transport_sandbox, make_pin_ov_root_key
from fastapi.testclient import TestClient

__all__ = [
    "TEST_ROOT_KEY",
    "ModuleEnv",
    "_login_raw",
    "_make_accounts",
    "_mock_redis_scan_support",
    "_ov_transport_sandbox",
    "_pin_ov_root_key",
    "accounts",
    "iter_api_routes",
    "seeded_client",
    "seeded_env",
    "synced_client",
    "synced_env",
]

TEST_ROOT_KEY = "ov-rbac-test-root-key"

_module_db_uri = make_module_db_uri("ov_rbac_test_")

_pin_ov_root_key = make_pin_ov_root_key(TEST_ROOT_KEY)


@pytest.fixture(scope="module")
def seeded_env(request) -> Generator[ModuleEnv, None, None]:
    """种子自举（建表 + FA 种子导入，不含对账）：每个测试模块一份独立环境。"""
    yield from open_isolated_env(request, module_db_uri=_module_db_uri)


@pytest.fixture(scope="module")
def synced_env(seeded_env: ModuleEnv) -> Generator[ModuleEnv, None, None]:
    """种子自举 + 启动对账一次：三角色矩阵 / 门禁扫描 / 路由对账的基线。"""
    run_rbac_sync(seeded_env.session_factory)
    yield seeded_env


@pytest.fixture(scope="module")
def seeded_client(seeded_env: ModuleEnv) -> TestClient:
    return seeded_env.client


@pytest.fixture(scope="module")
def synced_client(synced_env: ModuleEnv) -> TestClient:
    return synced_env.client


accounts = make_accounts_fixture(
    login_keys=("team_admin_a", "team_admin_b", "member_a", "member_b", "gate_user"),
    include_no_tenant=False,
)
