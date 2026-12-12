"""OV 用户域模型：``ov_user_profile``（与 ``sys_user`` 一对一）与 ``key_records``（密钥签发历史）。"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.ov_model import OVBaseMixin


class OVUserProfile(OVBaseMixin):
    """看板用户（``sys_user``）在 OpenViking 侧的身份档案，一对一。

    ``.env`` 超管的档案行没有团队与 OV 身份（tenant_id / ov_role / ov_user_id 均为空，
    见 ``app/scripts/ov_bootstrap.ensure_env_admin_profile``）；两段式开通的本地未开通用户
    档案行同样可以先只有 ``user_id``。
    """

    __tablename__ = "ov_user_profile"
    __table_args__ = (
        # 同一团队内 OV 用户不重复；tenant_id / ov_user_id 均可空（两段式开通前的档案行）
        UniqueConstraint("tenant_id", "ov_user_id", name="uq_tenant_ov_user"),
        {"comment": "OV 用户档案表"},
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("sys_user.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        comment="看板用户ID（sys_user.id，一对一）",
    )
    tenant_id: Mapped[int | None] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
        comment="所属团队ID",
    )
    ov_user_id: Mapped[str | None] = mapped_column(String(128), nullable=True, comment="OV 侧用户ID")
    # OV 侧角色（admin / user），不是看板的三角色；看板里的「平台管理员」对应 sys_user.is_superuser
    ov_role: Mapped[str | None] = mapped_column(String(32), nullable=True, comment="OV 侧角色（admin/user）")
    ov_user_key_encrypted: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="OV 用户 key 密文（OV_CRYPTO_SECRET 加密留存，绝不落明文）"
    )
    key_synced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, comment="key 最近一次签发/同步时间"
    )
    must_change_password: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=false(),
        nullable=False,
        comment="是否须先修改初始密码（跨方言一致：Python 默认值与 server_default 都有）",
    )


class KeyRecord(OVBaseMixin):
    """OpenViking user key 签发历史；只存 hint，不存明文。"""

    __tablename__ = "key_records"
    __table_args__ = (
        # 同一用户至多一条当前生效 key；双方言部分唯一索引（DEC-010）
        Index(
            "uq_key_record_current",
            "user_id",
            unique=True,
            sqlite_where=text("is_current"),
            postgresql_where=text("is_current"),
        ),
        {"comment": "OV 用户 key 签发历史表"},
    )

    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False, comment="所属团队ID"
    )
    # 现网列名 dashboard_user_id，迁移基座统一改名指向 sys_user.id（DEC-035）
    user_id: Mapped[int] = mapped_column(
        ForeignKey("sys_user.id", ondelete="CASCADE"), index=True, nullable=False, comment="签发给哪个看板用户"
    )
    ov_user_id: Mapped[str] = mapped_column(String(128), nullable=False, comment="OV 侧用户ID")
    key_kind: Mapped[str] = mapped_column(String(16), nullable=False, comment="key 类型（admin=团队管理员留存 / user）")
    key_hint: Mapped[str] = mapped_column(String(32), nullable=False, comment="key 前缀提示（绝不含完整明文）")
    seed_used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, comment="key 是否由显式 seed 派生")
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False, comment="是否当前生效")
    note: Mapped[str | None] = mapped_column(Text, nullable=True, comment="备注")
    issued_by: Mapped[int | None] = mapped_column(
        ForeignKey("sys_user.id", ondelete="SET NULL"), nullable=True, comment="签发人（sys_user.id）"
    )
