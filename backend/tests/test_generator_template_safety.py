"""JSONType 跨方言 DDL：PG 渲染 JSONB，SQLite/MySQL 渲染 JSON。

原上游同名文件是代码生成器模板安全（注入面）回归，其余用例均针对已裁剪的 generator 模块，已随裁剪移除；
本用例的被测对象是保留的 app/core/base_model.JSONType，故逐字保留。
"""

from typing import Any


def test_json_type_compiles_on_all_supported_dialects() -> None:
    """JSONType：PG 渲染 JSONB，SQLite/MySQL 渲染 JSON（issue #542 的核心承诺）。"""
    from sqlalchemy import Column, Integer, MetaData, Table
    from sqlalchemy.dialects import mysql, postgresql, sqlite
    from sqlalchemy.schema import CreateTable

    from app.core.base_model import JSONType

    metadata = MetaData()
    table = Table("t_json_type", metadata, Column("id", Integer, primary_key=True), Column("payload", JSONType))

    def _ddl(dialect: Any) -> str:
        return " ".join(str(CreateTable(table).compile(dialect=dialect)).split())

    assert "payload JSONB" in _ddl(postgresql.dialect())
    for dialect in (sqlite.dialect(), mysql.dialect()):
        ddl = _ddl(dialect)
        assert "payload JSON" in ddl, ddl
        assert "JSONB" not in ddl, ddl
