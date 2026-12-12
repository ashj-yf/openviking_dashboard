"""OV 审计模型：后台操作审计日志（``audit_logs``）。"""

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.ov_model import OVBaseMixin


class AuditLog(OVBaseMixin):
    """后台操作审计日志。

    相比现网多一个冗余列 ``tenant_id``（DEC-033）：写入时取操作者所属团队，
    ``team_admin`` 的审计范围按它过滤；操作者被删除后（外键置空）团队归属仍在。
    """

    __tablename__ = "audit_logs"
    __table_args__ = ({"comment": "OV 操作审计日志表"},)

    tenant_id: Mapped[int | None] = mapped_column(
        ForeignKey("tenants.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="操作者所属团队（冗余列，DEC-033）",
    )
    actor_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("sys_user.id", ondelete="SET NULL"), nullable=True, index=True, comment="操作人（sys_user.id）"
    )
    actor_name: Mapped[str] = mapped_column(String(64), nullable=False, comment="操作人姓名快照")
    action: Mapped[str] = mapped_column(String(64), index=True, nullable=False, comment="动作（tenant.create / user.key ...）")
    target_type: Mapped[str | None] = mapped_column(String(32), nullable=True, comment="目标类型")
    target_id: Mapped[str | None] = mapped_column(String(128), nullable=True, comment="目标标识")
    detail_json: Mapped[str | None] = mapped_column(Text, nullable=True, comment="业务上下文（脱敏后的 JSON）")
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="操作来源 IP")
