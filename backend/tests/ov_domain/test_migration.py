"""M5.3 首条 Alembic 迁移：双方言执行、两条启动路径、模型与库零差异、离线 DDL 断言（DEC-029 / DEC-042a）。

- 路径 1（空库自举）：FA 的 ``InitializeData().init_db()`` 用 ``create_all`` 建全表并 ``stamp head``；
- 路径 2（已有 FA 表、没有 OV 表的库）：``alembic upgrade head`` 只补建 4 张 OV 表；
  测试用「排除这 4 张表的 metadata」建一个一次性临时库模拟该状态（SQLite 用临时文件，
  PostgreSQL 用一次性 database）；
- 离线 DDL 检查：分别以 sqlite 与 postgres 方言渲染 ``a1b2c3d4e5f6:head`` 区间
  （整链离线渲染在 SQLite 方言会被上游迁移里的 ``batch_alter_table`` 挡住——那是上游
  既有的属性，与本任务无关），断言双方言的 DDL 都不含单方言专属记号。
"""

import io
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, create_engine, inspect, text
from sqlalchemy.engine import Connection

import app.scripts.initialize  # noqa: F401  导入即注册全部模型
from app.config.path_conf import BASE_DIR
from app.config.setting import settings
from app.core.base_model import MappedBase
from app.core.database import create_sync_engine

#: OV 域的 4 张表（M5 首条迁移的全部对象）
OV_TABLES: frozenset[str] = frozenset({"tenants", "ov_user_profile", "key_records", "audit_logs"})
#: 上游迁移链在第 5 任务开工前的 head（也是 M5 首条迁移的 down_revision）
_PREVIOUS_HEAD = "a1b2c3d4e5f6"
#: 部分唯一索引在两种方言下的确切离线 DDL（SQLite 渲染不含括号）
_PARTIAL_INDEX_DDL = "CREATE UNIQUE INDEX uq_key_record_current ON key_records (user_id) WHERE is_current"


def _alembic_config(stdout: io.StringIO | None = None) -> Config:
    # Alembic 的 Config 在导入期把 sys.stdout 绑定为默认值，pytest 的 capsys 捕获不到；命令输出经 stdout 注入读取
    return Config(str(BASE_DIR / "alembic.ini"), stdout=stdout if stdout is not None else io.StringIO())


def _script() -> ScriptDirectory:
    return ScriptDirectory.from_config(_alembic_config())


@contextmanager
def _sync_connection() -> Iterator[Connection]:
    """主测试库的同步连接（用完即弃，不留句柄）。"""
    engine = create_sync_engine()
    try:
        with engine.connect() as conn:
            yield conn
    finally:
        engine.dispose()


def _model_vs_db_diffs(conn: Connection) -> list:
    ctx = MigrationContext.configure(conn, opts={"compare_type": True, "compare_server_default": True})
    return compare_metadata(ctx, MappedBase.metadata)


def _assert_only_alembic_version_diff(diffs: list) -> None:
    """alembic_version 自身不在模型里（一条 remove_table）；除此之外差异必须为空。"""
    unexpected = [d for d in diffs if not (d[0] == "remove_table" and d[1].name == "alembic_version")]
    assert unexpected == [], unexpected


# ---------------------------------------------------------------------------
# 迁移链结构
# ---------------------------------------------------------------------------


def test_single_head_and_down_revision_is_previous_head() -> None:
    """迁移链只有一条 head；OV 域四条迁移首尾相接、首条的 down_revision 是上游第二条迁移。"""
    script = _script()
    heads = script.get_heads()
    assert len(heads) == 1, heads
    head = script.get_revision(heads[0])
    assert head.revision != _PREVIOUS_HEAD
    assert head.down_revision == "e0d9c8b7a6f5"  # DEC-061 部门页恢复/团队入口撤下迁移接在链尾
    e0d9 = script.get_revision("e0d9c8b7a6f5")
    assert e0d9.down_revision == "c9d8e7f6a5b4"  # DEC-060 恢复/hidden 撤入口迁移接在 DEC-059 之后
    c9d8 = script.get_revision("c9d8e7f6a5b4")
    assert c9d8.down_revision == "b7c3e9f2a8d1"  # DEC-059 菜单收口迁移接在 DEC-058 之后
    b7c3 = script.get_revision("b7c3e9f2a8d1")
    assert b7c3.down_revision == "ac480ef73985"  # M5 修复轮（DEC-058 name 放宽）接在首条 OV 迁移之后
    ac480 = script.get_revision("ac480ef73985")
    assert ac480.down_revision == _PREVIOUS_HEAD


def test_bootstrap_path_creates_ov_tables_and_matches_models(test_client: TestClient) -> None:
    """路径 1：空库自举（create_all + stamp head）后，4 张 OV 表存在且与模型零差异。"""
    with _sync_connection() as conn:
        tables = set(inspect(conn).get_table_names())
        versions = conn.execute(text("select version_num from alembic_version")).scalars().all()
        diffs = _model_vs_db_diffs(conn)
    assert OV_TABLES <= tables
    script = _script()
    assert versions == [script.get_current_head()]
    _assert_only_alembic_version_diff(diffs)


# ---------------------------------------------------------------------------
# 路径 2：已有 FA 表、没有 OV 表的库
# ---------------------------------------------------------------------------


def _clone_metadata_without_ov_tables() -> MetaData:
    clone = MetaData()
    for table in MappedBase.metadata.sorted_tables:
        if table.name not in OV_TABLES:
            table.to_metadata(clone)
    return clone


@pytest.fixture
def _pre_ov_database(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """一次性「FA-only」库：已建 FA 表、alembic_version 停在上一个 head。"""
    if settings.DATABASE_TYPE == "postgres":
        import psycopg

        scratch_name = f"{settings.DATABASE_NAME}_m5_upgrade"
        server = {
            "host": settings.DATABASE_HOST,
            "port": settings.DATABASE_PORT,
            "user": settings.DATABASE_USER,
            "password": settings.DATABASE_PASSWORD,
            "dbname": "postgres",
            "autocommit": True,
        }
        with psycopg.connect(**server) as conn:
            conn.execute(f'DROP DATABASE IF EXISTS "{scratch_name}" WITH (FORCE)')
            conn.execute(f'CREATE DATABASE "{scratch_name}"')
        monkeypatch.setattr(settings, "DATABASE_NAME", scratch_name)
        yield scratch_name
        with psycopg.connect(**server) as conn:
            conn.execute(f'DROP DATABASE IF EXISTS "{scratch_name}" WITH (FORCE)')
    else:
        scratch_path = tmp_path / "m5_upgrade.db"
        monkeypatch.setattr(settings, "DATABASE_NAME", str(scratch_path))
        yield str(scratch_path)


def test_upgrade_path_adds_ov_tables_to_preexisting_fa_db(
    test_client: TestClient, _pre_ov_database: str
) -> None:
    """路径 2：升级路径只补建 4 张 OV 表，升级后模型与库零差异。"""
    engine = create_engine(settings.DB_URI)
    clone = _clone_metadata_without_ov_tables()
    with engine.begin() as conn:
        clone.create_all(conn)
    engine.dispose()

    cfg = _alembic_config()
    command.stamp(cfg, _PREVIOUS_HEAD)
    command.upgrade(cfg, "head")

    engine = create_engine(settings.DB_URI)
    with engine.connect() as conn:
        tables = set(inspect(conn).get_table_names())
        versions = conn.execute(text("select version_num from alembic_version")).scalars().all()
        diffs = _model_vs_db_diffs(conn)
    engine.dispose()
    assert OV_TABLES <= tables
    assert versions == [_script().get_current_head()]
    _assert_only_alembic_version_diff(diffs)


# ---------------------------------------------------------------------------
# 离线 DDL（双方言）
# ---------------------------------------------------------------------------


def _offline_upgrade_sql(monkeypatch: pytest.MonkeyPatch, dialect: str) -> str:
    buf = io.StringIO()
    # 离线 SQL 写进 Config 的 output_buffer（alembic 在 configure 时读它，不读 stdout）
    cfg = _alembic_config()
    cfg.output_buffer = buf
    if dialect == "postgres":
        monkeypatch.setattr(settings, "DATABASE_TYPE", "postgres")
        monkeypatch.setattr(settings, "DATABASE_HOST", "127.0.0.1")
        monkeypatch.setattr(settings, "DATABASE_PORT", 55433)
        monkeypatch.setattr(settings, "DATABASE_USER", "offline")
        monkeypatch.setattr(settings, "DATABASE_PASSWORD", "offline")
        monkeypatch.setattr(settings, "DATABASE_NAME", "offline")
    else:
        monkeypatch.setattr(settings, "DATABASE_TYPE", "sqlite")
        monkeypatch.setattr(settings, "DATABASE_NAME", "offline_probe.db")
    # 区间渲染：上游迁移里的 batch_alter_table 使 SQLite 方言无法整链离线渲染（上游既有属性）
    command.upgrade(cfg, f"{_PREVIOUS_HEAD}:head", sql=True)
    return buf.getvalue()


def test_offline_ddl_renders_for_both_dialects(monkeypatch: pytest.MonkeyPatch) -> None:
    """离线 DDL：双方言都含双方言形式的部分唯一索引，且不含 JSONB / 反引号等单方言记号。"""
    sqlite_sql = _offline_upgrade_sql(monkeypatch, "sqlite")
    postgres_sql = _offline_upgrade_sql(monkeypatch, "postgres")

    assert _PARTIAL_INDEX_DDL in sqlite_sql
    assert _PARTIAL_INDEX_DDL in postgres_sql
    assert "WHERE is_current" in sqlite_sql
    assert "WHERE is_current" in postgres_sql
    for sql in (sqlite_sql, postgres_sql):
        assert "JSONB" not in sql, "离线 DDL 不得出现 PostgreSQL 专属类型"
        assert "`" not in sql, "离线 DDL 不得出现反引号（MySQL 专属记号）"
    # 双方言都要真的建出 4 张表
    for table in OV_TABLES:
        assert f"CREATE TABLE {table}" in sqlite_sql or f'CREATE TABLE "{table}"' in sqlite_sql
        assert f"CREATE TABLE {table}" in postgres_sql or f'CREATE TABLE "{table}"' in postgres_sql


def test_offline_ddl_is_idempotent_across_dialects(monkeypatch: pytest.MonkeyPatch) -> None:
    """同一迁移在两种方言下除方言差异外产生相同的对象集合（4 表 + 各自索引）。"""
    sqlite_sql = _offline_upgrade_sql(monkeypatch, "sqlite")
    postgres_sql = _offline_upgrade_sql(monkeypatch, "postgres")

    def _objects(sql: str) -> set[str]:
        found = set()
        for line in sql.splitlines():
            stripped = line.strip()
            for verb in ("CREATE TABLE ", "CREATE INDEX ", "CREATE UNIQUE INDEX "):
                if stripped.startswith(verb):
                    name = stripped[len(verb) :].split(" ")[0].strip('"')
                    found.add(name)
        return found

    sqlite_objects = _objects(sqlite_sql)
    postgres_objects = _objects(postgres_sql)
    assert {t for t in sqlite_objects if t in OV_TABLES} == OV_TABLES
    assert {t for t in postgres_objects if t in OV_TABLES} == OV_TABLES
    # 索引对象集合一致（名称相同，双方言渲染一致）
    assert {n for n in sqlite_objects if n.startswith("ix_") or n.startswith("uq_")} == {
        n for n in postgres_objects if n.startswith("ix_") or n.startswith("uq_")
    }
