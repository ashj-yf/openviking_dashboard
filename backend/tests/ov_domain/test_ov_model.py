"""M5.1 公共列混入 ``OVBaseMixin``（DEC-035）。

OV 表没有状态位、软删除与 uuid，不复用 FA 的 ``ModelMixin``；公共列只有
``id``（自增主键）与两个带时区的时间列。列声明直接在未映射的抽象基类上
断言，不落地探针表（避免污染全局 ``MappedBase.metadata`` 干扰迁移对比）；
``datetime.now(UTC)`` 的实际取值行为在 test_models.py 用真实模型行验证。
"""

from sqlalchemy import DateTime

from app.core.base_model import MappedBase
from app.core.ov_model import OVBaseMixin


def test_ov_base_mixin_inherits_mapped_base_and_stays_abstract() -> None:
    assert issubclass(OVBaseMixin, MappedBase)
    assert OVBaseMixin.__abstract__ is True
    # 抽象混入自身不映射成表
    assert not hasattr(OVBaseMixin, "__table__")
    assert set(OVBaseMixin.__annotations__) >= {"id", "created_time", "updated_time"}


def test_mixin_column_declarations() -> None:
    """``id`` 自增主键；时间列带时区、可空性关闭、默认值与更新值均为可调用对象。"""
    id_column = OVBaseMixin.__dict__["id"].column
    assert id_column.primary_key is True
    assert id_column.autoincrement is True

    created_column = OVBaseMixin.__dict__["created_time"].column
    assert isinstance(created_column.type, DateTime)
    assert created_column.type.timezone is True
    assert created_column.nullable is False
    assert created_column.default is not None and created_column.default.is_callable
    assert created_column.onupdate is None  # 创建时间不随更新变化（与 FA ModelMixin 一致）

    updated_column = OVBaseMixin.__dict__["updated_time"].column
    assert isinstance(updated_column.type, DateTime)
    assert updated_column.type.timezone is True
    assert updated_column.nullable is False
    assert updated_column.default is not None and updated_column.default.is_callable
    assert updated_column.onupdate is not None and updated_column.onupdate.is_callable
