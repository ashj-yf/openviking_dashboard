"""OpenViking 上游 HTTP 客户端与契约适配插件（纯内部封装，无 controller）。"""

from app.plugin.module_ov_openviking.admin import OVAdminAPI
from app.plugin.module_ov_openviking.client import (
    OpenVikingError,
    OVClient,
    aclose_shared_clients,
    reset_test_transport,
    root_client,
    set_test_transport,
    tenant_admin_client,
)
from app.plugin.module_ov_openviking.data import OVDataAPI
from app.plugin.module_ov_openviking.payloads import (
    extract_account,
    extract_accounts_list,
    extract_admin_key,
    extract_remote_role,
    extract_remote_user_id,
    extract_user_key,
    extract_users_list,
)
from app.plugin.module_ov_openviking.system import OBSERVER_COMPONENTS, OVSystemAPI

__all__ = [
    "OBSERVER_COMPONENTS",
    "OVAdminAPI",
    "OVClient",
    "OVDataAPI",
    "OVSystemAPI",
    "OpenVikingError",
    "aclose_shared_clients",
    "extract_account",
    "extract_accounts_list",
    "extract_admin_key",
    "extract_remote_role",
    "extract_remote_user_id",
    "extract_user_key",
    "extract_users_list",
    "reset_test_transport",
    "root_client",
    "set_test_transport",
    "tenant_admin_client",
]
