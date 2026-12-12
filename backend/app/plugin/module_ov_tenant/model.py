"""OV 租户（团队）模型：OpenViking 账户的本地缓存。"""

from datetime import datetime

from sqlalchemy import DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.ov_model import OVBaseMixin


class Tenant(OVBaseMixin):
    """OpenViking account（团队）本地缓存。

    列定义对照现网同名模型（``dashboard`` 迁移前的 ``app/models/tenant.py``）；
    公共列由 :class:`~app.core.ov_model.OVBaseMixin` 提供（DEC-035）。
    """

    __tablename__ = "tenants"

    # OpenViking 侧的 account_id
    ov_account_id: Mapped[str] = mapped_column(
        String(128), unique=True, index=True, nullable=False, comment="OpenViking 账户ID"
    )
    # 创建账户时指定的该账户初始管理员 user_id
    admin_user_id: Mapped[str] = mapped_column(String(128), nullable=False, comment="账户初始管理员的 OV user_id")
    display_name: Mapped[str | None] = mapped_column(String(128), nullable=True, comment="展示名")
    remark: Mapped[str | None] = mapped_column(Text, nullable=True, comment="备注")
    synced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, comment="最近一次与 OV 对账的时间"
    )
