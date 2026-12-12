"""OV 凭证域请求/响应模型（对账表 #26–#29）。

现网名 ``CredentialView`` / ``RevealedKeyOut``（``app/schemas/credential.py``）；字段名与
前端契约 ``frontend/src/api/ov/credential.ts`` 的 ``OVCredentialView`` / ``OVRevealedKey``
逐一对齐。:class:`OVRevealedKey` 是全系统唯一允许携带明文 OV user key 的响应模型——只由
reveal / copy / regenerate 三个端点返回，任何其他响应、日志与审计均不得出现明文。
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class OVCredentialView(BaseModel):
    """打码视图：仅打码值与提示位，永不含明文 key 与密文。"""

    model_config = ConfigDict(from_attributes=True)

    #: OpenViking 服务端地址（现网 openviking_base_url）
    endpoint: str
    account_id: str
    ov_user_id: str
    has_key: bool
    key_masked: str | None = None
    key_hint: str | None = None
    seed_used: bool = False
    key_synced_at: datetime | None = None


class OVRevealedKey(OVCredentialView):
    """揭露 / 复制 / 重签响应：打码视图 + 明文 key（明文 key 的唯一合法出口）。"""

    key: str
