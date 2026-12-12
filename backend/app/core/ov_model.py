"""OV 域模型的公共列混入（DEC-035）。

OV 表没有状态位、软删除与 uuid（DEC-034 / DEC-035），不复用 FA 的 ``ModelMixin``——
它自带 ``status`` / ``is_deleted`` / ``uuid`` 与引用状态列的两个索引，子类还必须有
``status`` 列。这里只提供 OV 域真正共有的三列：``id``（自增主键）与两个带时区的时间列。

OV 域的删除一律物理删除，级联/置空语义由各模型自己的外键声明（``ondelete=``）承担。
"""

from datetime import UTC, datetime

from sqlalchemy import DateTime, Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import MappedBase


class OVBaseMixin(MappedBase):
    """OV 域模型基类：``id`` + ``created_time`` / ``updated_time``（带时区，UTC）。

    子类必须用 ``__tablename__`` 显式指定表名（基类默认把类名小写成表名，
    而迁移契约里的表名多为复数，与类名并不一一对应）。
    """

    __abstract__: bool = True

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, comment="主键ID")
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
        comment="创建时间",
    )
    updated_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
        comment="更新时间",
    )
