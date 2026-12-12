"""OV 用户域测试包（M6）共享夹具。

夹具由 ``tests/_ov_support/a_support`` / ``common`` 提供（M16 换装，对账基准见
BLUEPRINT.md §2.2），与 ``tests/ov_domain`` 同一套纪律（M5 报告 §8-9）：复用 FA 根 conftest
的 ``test_client`` / ``auth_headers``（session 级应用与超管会话）；``db`` / ``make_tenant`` /
``make_user`` 直写库夹具会话与 API 请求会话不同，SELECT 一律 ``populate_existing``；OV 调用
经 M4 客户端的 ``set_test_transport`` 缝注入 MockTransport，绝不访问真实网络；一切唯一标识
加 uuid 后缀（共享测试库跨用例存活）。

本包原新增件的去向：

- ``make_user`` 支持 ``ov_key``（写入档案密文，绝不落明文）与 ``active``（sys_user.status）
  ——已并入 a_support 的统一超集形（ov_credential 同款）；
- ``auth_factory``：服务层测试直接构造 ``AuthSchema``（覆盖三角色矩阵，绕过 M9 才播种的权限点）；
- ``env_admin_username``：把 ``settings.FIRST_ADMIN_USERNAME`` 指向唯一用户名的测试缝。
"""

import pytest
from _ov_support.a_support import (
    _ov_root_client_sandbox,
    auth_factory,
    db,
    env_admin_username,
    login_headers,
    make_tenant,
    make_user,
    ov_calls,
    ov_mock,
)
from _ov_support.a_support import (
    mock_redis_scan_support_root as _mock_redis_scan_support,
)
from _ov_support.common import _ov_transport_sandbox, make_pin_ov_root_key
from fastapi.testclient import TestClient

__all__ = [
    "TEST_ROOT_KEY",
    "_mock_redis_scan_support",
    "_ov_root_client_sandbox",
    "_ov_transport_sandbox",
    "_pin_ov_root_key",
    "auth_factory",
    "db",
    "env_admin_username",
    "login_headers",
    "make_tenant",
    "make_user",
    "ov_calls",
    "ov_mock",
    "redis_conn",
]

TEST_ROOT_KEY = "ov-user-test-root-key"

_pin_ov_root_key = make_pin_ov_root_key(TEST_ROOT_KEY)


@pytest.fixture
def redis_conn(test_client: TestClient):
    """应用内 Redis 连接（测试环境为根 conftest 的 mock Redis）。"""
    return test_client.app.state.redis
