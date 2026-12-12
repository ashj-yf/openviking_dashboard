"""OV 用户插件请求/响应模型（列与字段对照现网 ``app/schemas/user.py`` / ``auth.py``，信封按 FA 规范）。

- ``OVMeOutSchema``：字段与现网 ``MeOut`` 一致（D6 去掉 LDAP 三字段），``/me`` 的数据来源；
- ``OVUserOut``：字段与现网 ``UserOut`` 一致；响应永不携带密文（``ov_user_key_encrypted``）
  或明文 key，只有 ``has_key`` 布尔位与 8 位 ``key_hint`` 语义之外的派生状态位；
- ``auth_source`` 固定 ``"local"``（D6 首期不迁 LDAP，保留字段维持载荷形态）。
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.common.response import ResponseSchema

ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"


class OVMeOutSchema(BaseModel):
    """当前登录用户信息；只暴露 OV key 是否存在的布尔位，不含任何密文。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    #: 看板三角色（admin / team_admin / user），按 dashboard_role_of 派生，不落列
    role: str
    is_active: bool
    tenant_id: int | None = None
    account_id: str | None = None
    ov_user_id: str | None = None
    ov_role: str | None = None
    has_ov_key: bool = False
    key_synced_at: datetime | None = None
    must_change_password: bool = False
    #: 该账号是否为 .env 配置的超管（UI 不可修改，前端据此渲染保护态）
    is_env_admin: bool = False


class OVChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str = Field(min_length=8, max_length=128)


class OVUserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    #: 看板三角色（admin / team_admin / user），按 dashboard_role_of 派生，不落列
    role: str
    #: D6 首期仅本地认证；保留字段与现网 UserOut 载荷对齐
    auth_source: Literal["local"] = "local"
    is_active: bool
    tenant_id: int | None = None
    account_id: str | None = None
    ov_user_id: str | None = None
    ov_role: str | None = None
    has_key: bool = False
    key_state: Literal["current", "pending"] = "pending"
    key_synced_at: datetime | None = None
    must_change_password: bool = False
    last_login_at: datetime | None = None
    created_at: datetime | None = None
    #: 该账号是否为 .env 配置的超管（UI 不可修改，前端据此禁用操作入口）
    is_env_admin: bool = False


class OVUserCreateRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=8, max_length=128)
    tenant_id: int | None = None
    ov_user_id: str | None = Field(default=None, pattern=ID_PATTERN)
    role: Literal["team_admin", "user"] = "user"
    seed: str | None = Field(default=None, min_length=1, max_length=256)


class OVUserRoleRequest(BaseModel):
    role: Literal["team_admin", "user"]


class OVUserProvisionRequest(BaseModel):
    """两段式开通：为无团队 / 无 OV 身份的用户补全团队归属与 OV 身份并签发托管 key。"""

    tenant_id: int
    role: Literal["team_admin", "user"] = "user"
    ov_user_id: str | None = Field(default=None, pattern=ID_PATTERN)
    seed: str | None = Field(default=None, min_length=1, max_length=256)


class OVUserResetPasswordRequest(BaseModel):
    new_password: str = Field(min_length=8, max_length=128)
    regenerate_key: bool = False
    seed: str | None = Field(default=None, min_length=1, max_length=256)


class OVKeyRegenerateRequest(BaseModel):
    seed: str | None = Field(default=None, min_length=1, max_length=256)


class OVUserSyncReport(BaseModel):
    account_id: str
    ov_user_id: str
    ov_exists: bool
    local_ov_role: str | None = None
    ov_role: str | None = None
    consistent: bool


class OVUserCreatedResponse(ResponseSchema[OVUserOut]):
    """创建成功信封：HTTP 201，信封 ``status_code`` 字段同为 201（C2 对账表 #17）。"""

    status_code: int = 201
