"""OV 凭证域测试包（M7）共享夹具。

夹具由 ``tests/_ov_support/a_support`` / ``common`` 提供（M16 换装，对账基准见
BLUEPRINT.md §2.2），与 ``tests/ov_user`` 同一套纪律（M6 报告 §8-8）：复用根 conftest 的
``test_client`` / ``auth_headers``（session 级应用与超管会话）；``db`` / ``make_tenant`` /
``make_user`` 直写库夹具会话与 API 请求会话不同，SELECT 一律 ``populate_existing``；OV 调用
经 M4 客户端的 ``set_test_transport`` 缝注入 MockTransport，绝不访问真实网络；一切唯一标识
加 uuid 后缀（共享测试库跨用例存活）。

本包取舍：

- 生命周期用例含改密 / 停用（会话吊销）——``_mock_redis_scan_support``（A 形，经根 mock
  Redis 补 ``scan_iter`` / ``mget``，缺则吊销空转）；
- 三角色矩阵经 ``auth_factory`` 直接构造 ``AuthSchema``（M9 播种前非超管过不了 FA 权限点门禁）；
- 服务层重签用 ``admin_fake``（只记录 ``regenerate_key`` 的假件，本包专属假件保留本地）；
- ``.env`` 超管守卫用例需要 ``env_admin_username`` 用户名缝。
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

__all__ = [
    "TEST_ROOT_KEY",
    "_mock_redis_scan_support",
    "_ov_root_client_sandbox",
    "_ov_transport_sandbox",
    "_pin_ov_root_key",
    "admin_fake",
    "auth_factory",
    "db",
    "env_admin_username",
    "login_headers",
    "make_tenant",
    "make_user",
    "ov_calls",
    "ov_mock",
]

TEST_ROOT_KEY = "ov-user-test-root-key"

_pin_ov_root_key = make_pin_ov_root_key(TEST_ROOT_KEY)


class _AdminAPI:
    """OVAdminAPI 假件（凭证域只需要 ``regenerate_key``）：按队列回放响应，记录全部调用。"""

    def __init__(self, responses=None) -> None:  # noqa: ANN001
        self.responses = list(responses or [])
        self.calls: list[tuple] = []

    async def regenerate_key(self, account_id, user_id, *, seed=None):  # noqa: ANN001, ANN201
        self.calls.append(("key", account_id, user_id, seed))
        value = self.responses.pop(0)
        if isinstance(value, Exception):
            raise value
        return value


@pytest.fixture
def admin_fake() -> _AdminAPI:
    return _AdminAPI()
