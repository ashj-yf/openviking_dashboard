"""OV 数据看板请求体模型（M10.5）：三个 search 白名单 body 逐字段照搬现网。

``extra="forbid"``（红线 #3）：未知字段一律 422；``uri`` 字段强制 ``^viking://``。
透传规则不变：``model_dump(exclude_none=True, exclude_unset=True)``，只把白名单字段传给 OV。
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

#: 红线 #3：所有 uri（查询参数与请求体字段）必须是 viking:// 前缀
VIKING_URI_PATTERN = r"^viking://"


class FindBody(BaseModel):
    """search/find 白名单 body（v0.5.4 FindRequest 子集，未知字段 422）。"""

    model_config = ConfigDict(extra="forbid")

    query: str
    limit: int | None = None
    score_threshold: float | None = None
    filter: dict[str, Any] | None = None
    tags: list[str] | None = None
    level: Any = None
    read_content: bool | None = None


class GrepBody(BaseModel):
    """search/grep 白名单 body（pattern/uri 必填，uri 校验 viking:// 前缀）。"""

    model_config = ConfigDict(extra="forbid")

    pattern: str
    uri: str = Field(pattern=VIKING_URI_PATTERN)
    exclude_uri: str | None = None
    case_insensitive: bool | None = None
    node_limit: int | None = None
    level_limit: int | None = None
    tags: list[str] | None = None
    include_tags: bool | None = None
    before_context: int | None = None
    after_context: int | None = None


class GlobBody(BaseModel):
    """search/glob 白名单 body（pattern/uri 必填，uri 校验 viking:// 前缀）。"""

    model_config = ConfigDict(extra="forbid")

    pattern: str
    uri: str = Field(pattern=VIKING_URI_PATTERN)
    node_limit: int | None = None
    extra_fields: list[str] | None = None
    tags: list[str] | None = None
    include_tags: bool | None = None
