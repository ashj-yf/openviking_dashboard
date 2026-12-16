"""M3a.6 迁移机制双方言验证（DEC-029 / DEC-042a）。

在 FA 自带的 ``tests/test_migrations.py``（布局期间不得产出迁移文件 + autogenerate 零产出）基础上扩展，
不重复其用例：

1. 布局（``InitializeData().init_db()``）之后 ``alembic_version`` 为 head，模型与库零差异（``compare_metadata``），
   且不会建出三张没有模型对应的 ops 表；
2. ``env.py`` 保持双方言兼容（``render_as_batch=True``，不含单方言专属语法）；
3. 两条上游迁移原样保留，迁移链只有一个 head，``alembic current`` 等于它；
4. ``backend/README.md`` 写明「迁移约定」。

同一组用例默认在 SQLite 上运行；设置 ``TEST_DB_TYPE=postgres`` 时由根 conftest 整体切到真实 PostgreSQL，
无需按方言分支或跳过。
"""

import ast
import hashlib
import io
import sys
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
from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection

import app.scripts.initialize  # noqa: F401  导入即注册全部模型（其内部与 alembic env.py 同样调用 ImportUtil.find_models）
from app.config.path_conf import ALEMBIC_VERSION_DIR, BASE_DIR
from app.config.setting import settings
from app.core.base_model import MappedBase
from app.core.database import create_sync_engine

_REPO_ROOT = BASE_DIR.parent
_UPSTREAM_VERSION_DIR = _REPO_ROOT / "upstream" / "fastapiadmin-v3.4.1" / "backend" / "app" / "alembic" / "versions"
_ENV_PY = BASE_DIR / "app" / "alembic" / "env.py"
# 基座随库保留的两条上游迁移（DEC-042a）+ OV 域迁移（DEC-029 首条 + DEC-058 name 放宽
# + DEC-059 菜单收口 + DEC-060 恢复/hidden 撤入口 + DEC-061 部门页恢复/团队入口撤下）
_UPSTREAM_REVISION_FILES = ("2026_10_22_2240_e082c18b2f01.py", "2026_11_03_0900_a1b2c3d4e5f6.py")
OV_DOMAIN_REVISION_FILES = (
    "ac480ef73985_ov_domain_base.py",
    "b7c3e9f2a8d1_widen_sys_user_name.py",
    "2026_12_16_1000_c9d8e7f6a5b4.py",
    "2026_12_16_1200_e0d9c8b7a6f5.py",
    "2026_12_16_1400_f1e0d9c8b7a6.py",
)
# M2 为通过 ruff 门禁做过的机械修复（UP007 / UP035），逐条如下；除此之外两条迁移必须与上游整文件一致。
# 每项为 (上游原文, 修复后, 出现次数)
_M2_RUFF_REWRITES: dict[str, tuple[tuple[str, str, int], ...]] = {
    "2026_11_03_0900_a1b2c3d4e5f6.py": (
        ("from typing import Sequence, Union\n", "from collections.abc import Sequence\n", 1),
        ("Union[str, None]", "str | None", 1),
        ("Union[str, Sequence[str], None]", "str | Sequence[str] | None", 2),
    ),
}
# 对空库直接执行 alembic upgrade head 才会建出的、没有模型对应的 ops 表
_ORPHAN_OPS_TABLES = {"dbconsole_connection", "ops_ssh_host", "ops_ssh_snippet"}


def _alembic_config(stdout: io.StringIO | None = None) -> Config:
    # Alembic 的 Config 在导入期把 sys.stdout 绑定为默认值，pytest 的 capsys 捕获不到；命令输出经 stdout 注入读取
    return Config(str(BASE_DIR / "alembic.ini"), stdout=stdout if stdout is not None else sys.stdout)


@contextmanager
def _sync_connection() -> Iterator[Connection]:
    engine = create_sync_engine()
    try:
        with engine.connect() as conn:
            yield conn
    finally:
        engine.dispose()


def _table_names() -> set[str]:
    with _sync_connection() as conn:
        return set(inspect(conn).get_table_names())


# 收集时刻（早于本会话任何布局）的库内表集合：为空说明本会话的 test_client 布局走的是「全新空库自举」路径
_TABLES_AT_COLLECTION = _table_names()


def _normalized(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _upstream_text_after_m2_ruff_fixes(name: str) -> str:
    """上游原文施加 M2 已做过的 ruff 机械修复后的内容。"""
    text = _normalized(_UPSTREAM_VERSION_DIR / name)
    for old, new, count in _M2_RUFF_REWRITES.get(name, ()):
        assert text.count(old) == count, f"上游 {name} 中 {old!r} 的出现次数与登记不符"
        text = text.replace(old, new)
    return text


def test_bootstrap_leaves_database_at_head_and_matching_models(test_client: TestClient) -> None:
    """test_client 的布局即 InitializeData().init_db()：全新库按模型建全表并标记 head，不执行上游迁移的 DDL。"""
    dialect = settings.DATABASE_TYPE
    fresh_bootstrap = not _TABLES_AT_COLLECTION
    script = ScriptDirectory.from_config(_alembic_config())
    head = script.get_current_head()

    with _sync_connection() as conn:
        tables = set(inspect(conn).get_table_names())
        versions = conn.execute(text("select version_num from alembic_version")).scalars().all()
        migration_context = MigrationContext.configure(conn, opts={"compare_type": True, "compare_server_default": True})
        diffs = compare_metadata(migration_context, MappedBase.metadata)

    context_hint = f"dialect={dialect} fresh_bootstrap={fresh_bootstrap}"
    assert tables == set(MappedBase.metadata.tables) | {"alembic_version"}, context_hint  # 不多（无 ops 孤儿表）不少
    assert not tables & _ORPHAN_OPS_TABLES
    assert head is not None and versions == [head], context_hint
    # alembic_version 自身不在模型里，alembic 会给出一条 remove_table；除此之外差异必须为空
    unexpected = [diff for diff in diffs if not (diff[0] == "remove_table" and diff[1].name == "alembic_version")]
    assert unexpected == [], context_hint


def test_env_py_stays_dialect_neutral() -> None:
    """env.py 保持 render_as_batch=True（SQLite 不支持部分 ALTER，须走 batch 重建），且不含单方言专属语法。"""
    source = _normalized(_ENV_PY)
    keywords = [kw for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Call) for kw in node.keywords]
    render_as_batch = [kw.value for kw in keywords if kw.arg == "render_as_batch"]
    assert len(render_as_batch) == 1 and isinstance(render_as_batch[0], ast.Constant) and render_as_batch[0].value is True
    assert "settings.ASYNC_DB_URI" in source  # 连接串取自配置，不写死方言
    for hardcoded in ("sqlite:///", "postgresql://", "postgresql+", "mysql://", "mysql+pymysql://"):
        assert hardcoded not in source
    for ddl in ("op.execute(", "op.create_table(", "op.add_column(", "op.drop_column(", "op.alter_column(", "CREATE TABLE", "ALTER TABLE"):
        assert ddl not in source


@pytest.mark.parametrize("name", _UPSTREAM_REVISION_FILES)
def test_upstream_migrations_are_preserved(name: str) -> None:
    """两条上游迁移原样保留、DDL 未被修改（DEC-042a）。"""
    assert _sha256(_normalized(ALEMBIC_VERSION_DIR / name)) == _sha256(_upstream_text_after_m2_ruff_fixes(name)), f"{name} 与上游不一致"


def test_no_extra_migration_files_are_committed() -> None:
    """versions/ 下只有 __init__.py、两条上游迁移与 OV 域两条迁移（DEC-029 / DEC-042a / DEC-058）。"""
    assert {p.name for p in ALEMBIC_VERSION_DIR.glob("*.py")} == {
        "__init__.py",
        *_UPSTREAM_REVISION_FILES,
        *OV_DOMAIN_REVISION_FILES,
    }


def test_single_head_and_database_is_at_head(test_client: TestClient) -> None:
    """迁移链只有一个 head；alembic current（经 env.py 的真实命令路径）等于它，upgrade head 是空操作。"""
    output = io.StringIO()
    cfg = _alembic_config(stdout=output)
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert len(heads) == 1
    head = heads[0]

    command.current(cfg)
    assert [line for line in output.getvalue().splitlines() if line.strip()] == [f"{head} (head)"]

    command.upgrade(cfg, "head")
    with _sync_connection() as conn:
        tables = set(inspect(conn).get_table_names())
        versions = conn.execute(text("select version_num from alembic_version")).scalars().all()
    assert versions == [head]
    assert not tables & _ORPHAN_OPS_TABLES


def test_readme_documents_migration_conventions() -> None:
    text = (BASE_DIR / "README.md").read_text(encoding="utf-8")
    sections = text.split("## 迁移约定", 1)
    assert len(sections) == 2, "backend/README.md 应有「迁移约定」小节"
    body = sections[1].split("\n## ", 1)[0]
    for phrase in (
        "启动一次应用",  # 空库自举
        "alembic upgrade head",  # 空库不要直接执行
        "Alembic 迁移",  # OV 插件表的模型变更随库提交迁移
        "SQLite",
        "PostgreSQL",
    ):
        assert phrase in body, f"「迁移约定」缺少要点: {phrase}"
