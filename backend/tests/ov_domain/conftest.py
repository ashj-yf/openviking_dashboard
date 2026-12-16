"""OV 领域测试包（M5）共享夹具。

夹具由 ``tests/_ov_support/a_support`` / ``common`` 提供（M16 换装，对账基准见
BLUEPRINT.md §2.2）：

- 复用 FA 根 conftest 的 ``test_client`` / ``auth_headers``（session 级应用与超管会话）；
- ``db`` / ``make_tenant`` / ``make_user``：直接写库的夹具会话；与 API 请求会话不是同一个
  session，SELECT 一律 ``populate_existing``，避免夹具旧副本掩盖请求侧已提交的变更；
- ``ov_mock`` / ``ov_calls``：经 M4 客户端的 ``set_test_transport`` 缝注入 MockTransport，
  不访问真实网络；请求记录与响应队列用法与现网旧 conftest 一致；
- 包内默认注入一个固定的 ``OPENVIKING_ROOT_KEY``，并在每个测试前后清掉
  ``app.state`` 上的 OV root client 单例（单例的创建时机由各测试自行控制）。
"""

from _ov_support.a_support import (
    _ov_root_client_sandbox,
    db,
    login_headers,
    make_tenant,
    make_user,
    ov_calls,
    ov_mock,
)
from _ov_support.common import _ov_transport_sandbox, make_pin_ov_root_key

__all__ = [
    "TEST_ROOT_KEY",
    "_ov_root_client_sandbox",
    "_ov_transport_sandbox",
    "_pin_ov_root_key",
    "db",
    "login_headers",
    "make_tenant",
    "make_user",
    "ov_calls",
    "ov_mock",
]

TEST_ROOT_KEY = "ov-domain-test-root-key"

_pin_ov_root_key = make_pin_ov_root_key(TEST_ROOT_KEY)
