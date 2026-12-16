"""总览看板响应模型（对账表 #32–#34；字段与降级语义沿用现网 ``app/schemas/overview.py``）。"""

from typing import Any

from pydantic import BaseModel, Field


class OverviewSummaryOut(BaseModel):
    """总览摘要：本地 KPI + OV 分节（分节失败降级 None，错误消息拼进 ``ov_error``）。"""

    tenant_count: int | None = Field(default=None, description="团队数（team_admin 恒 None）")
    users_total: int = Field(default=0, description="有团队的 OV 用户总数")
    users_active: int = Field(default=0, description="其中启用数（sys_user.status==0 且未软删除）")
    users_disabled: int = Field(default=0, description="其中停用数（其余）")
    ov_summary: dict[str, Any] | None = Field(default=None, description="OV 控制台总览原样透传（仅平台管理员）")
    ov_health: dict[str, Any] | None = Field(default=None, description="OV 健康数据原样透传")
    ov_error: str | None = Field(default=None, description="OV 分节失败消息（「；」拼接；全部成功为 null）")


class ObserverComponentOut(BaseModel):
    """Observer 单组件分节：原样数据或降级后的错误消息。"""

    data: dict[str, Any] | None = Field(default=None, description="组件原始数据（失败降级 null）")
    error: str | None = Field(default=None, description="降级文案（成功为 null）")


class ObserverAggregateOut(BaseModel):
    """Observer 七组件聚合：以组件名为键（queue/models/retrieval/system/vikingdb/filesystem/lock）。"""

    components: dict[str, ObserverComponentOut] = Field(description="组件名 → 分节")
