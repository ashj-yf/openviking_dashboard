"""OV 操作审计插件的响应模型（对账表 #30；列与字段对照现网 ``app/schemas/audit.py``）。"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class AuditLogOut(BaseModel):
    """一条审计日志；``detail`` 为容错解析后的对象（空值 / 坏 JSON / 非对象 → ``{"_raw": 原串}`` / null）。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_user_id: int | None = None
    actor_name: str
    action: str
    target_type: str | None = None
    target_id: str | None = None
    detail: dict[str, Any] | None = None
    ip: str | None = None
    created_at: datetime


class AuditLogPageOut(BaseModel):
    """审计日志分页（``{items, total, page, page_size}``，沿用现网响应形态）。"""

    items: list[AuditLogOut]
    total: int
    page: int
    page_size: int
