"""FA Alembic DDL 双库终验脚本（M19.1）。

对 PostgreSQL（容器 openviking_dashboard-dev-pg 新库，默认 ``m19_fresh``，每轮先 DROP/CREATE）与
SQLite（临时文件库，每轮重建）各做一次**全新空库**的 DDL 布局与对账，两段输出：

- **A 段｜真 upgrade 尝试（简报 M19.1 字面要求）**：空库直接 ``alembic upgrade head``。
  实测在两种方言上都会失败——根迁移 ``e082c18b2f01`` 面向 FastapiAdmin 旧库（含 17 张
  既有表的 ``drop_constraint`` 收敛操作，这些表没有迁移会创建）。失败原文会被捕获进报告
  作为证据；这不是本脚本的 bug，而是「简报要求 vs README 迁移约定 #1 / DEC-042a 裁定」
  的冲突证据，留控制器裁定（见任务报告 §1/§7）。
- **B 段｜自举路径终验（README 迁移约定 #1 + DEC-042a 裁定的官方空库路径）**：空库
  ``create_all``（当前模型全量 DDL）+ ``stamp head``，再对账两库 ``alembic_version``、
  表集合双向 diff 与逐表列名集合 diff，输出可粘贴进报告 §1 的对账清单。
  M20 容器初始化走同一路径（DEC-042a），复验直接重跑本脚本。

用法（后端目录下）::

    uv run python scripts/verify_fa_ddl_dual.py [--pg-url postgresql+asyncpg://user:pass@host:port/m19_fresh] \
        [--skip-upgrade-attempt]

注意：只动 ``--pg-url`` 指向的库；绝不触碰容器里 m16/m10 等既有库。
"""

from __future__ import annotations

import argparse
import asyncio
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import asyncpg
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

BACKEND_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PG_URL = "postgresql+asyncpg://postgres:gate@127.0.0.1:55433/m19_fresh"

#: 自举子进程代码：按当前模型 create_all + stamp head（README 迁移约定 #1 的官方空库路径）
BOOTSTRAP_CODE = r"""
import asyncio, os, sys
from pathlib import Path
root = Path(sys.argv[1]); os.chdir(root); sys.path.insert(0, str(root))
from app.core.base_model import MappedBase
from app.utils.import_util import ImportUtil
ImportUtil.find_models(MappedBase)

async def _create_all():
    from app.config.setting import settings
    from sqlalchemy.ext.asyncio import create_async_engine
    engine = create_async_engine(settings.ASYNC_DB_URI)
    async with engine.begin() as conn:
        await conn.run_sync(MappedBase.metadata.create_all)
    await engine.dispose()

asyncio.run(_create_all())
from alembic import command
from alembic.config import Config
cfg = Config(str(root / "alembic.ini"))
cfg.set_main_option("script_location", str(root / "app" / "alembic"))
command.stamp(cfg, "head")
print("bootstrap-ok")
"""


def out(msg: str = "") -> None:
    """打印一行（UTF-8 兜底）。"""
    print(msg)


def _subprocess_env(db_env: dict[str, str]) -> dict[str, str]:
    """合并环境变量（口令只进子进程环境，不打印）。"""
    env = os.environ.copy()
    env.update(db_env)
    return env


def run_alembic_upgrade(label: str, db_env: dict[str, str]) -> tuple[bool, str]:
    """空库直接 ``alembic upgrade head``（简报字面路径），返回（是否成功, 证据尾部）。"""
    proc = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(BACKEND_ROOT),
        env=_subprocess_env(db_env),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    tail = (proc.stderr or proc.stdout or "").strip().splitlines()
    evidence = "\n".join(tail[-8:]) if tail else "(无输出)"
    return proc.returncode == 0, evidence


def run_bootstrap(label: str, db_env: dict[str, str]) -> None:
    """官方自举路径：按模型 create_all + stamp head（子进程，env 传连接参数）。"""
    proc = subprocess.run(
        [sys.executable, "-c", BOOTSTRAP_CODE, str(BACKEND_ROOT)],
        cwd=str(BACKEND_ROOT),
        env=_subprocess_env(db_env),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0 or "bootstrap-ok" not in (proc.stdout or ""):
        tail = (proc.stderr or proc.stdout or "")[-1200:]
        raise SystemExit(f"[FAIL] {label} 自举失败（exit {proc.returncode}）：\n{tail}")
    out(f"[{label}] create_all + stamp head 完成")


async def recreate_pg_database(pg_url: str) -> None:
    """对目标 PG 库执行 DROP IF EXISTS (FORCE) + CREATE（每轮 fresh）。

    参数:
    - pg_url (str): 目标库连接串（postgresql+asyncpg://…）。
    """
    from sqlalchemy.engine import make_url

    u = make_url(pg_url)
    dbname = u.database
    conn = await asyncpg.connect(host=u.host, port=u.port or 5432, user=u.username, password=u.password, database="postgres")
    try:
        try:
            await conn.execute(f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)')
        except asyncpg.PostgresError:
            # PG < 13 无 WITH (FORCE)：回退到先断连接再删
            await conn.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = $1 AND pid <> pg_backend_pid()", dbname
            )
            await conn.execute(f'DROP DATABASE IF EXISTS "{dbname}"')
        await conn.execute(f'CREATE DATABASE "{dbname}"')
    finally:
        await conn.close()
    out(f"[pg] 目标库已重建（fresh）：{dbname}")


async def inspect_tables(url: str) -> dict[str, set[str]]:
    """反射全表与列名集合。

    参数:
    - url (str): SQLAlchemy 连接串。

    返回:
    - dict[str, set[str]]: 表名 → 列名集合（排除 sqlite_ 内部表）。
    """
    from sqlalchemy import inspect as sql_inspect

    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:

            def _reflect(sync_conn) -> dict[str, set[str]]:  # noqa: ANN001 - run_sync 回调签名
                insp = sql_inspect(sync_conn)
                return {t: {c["name"] for c in insp.get_columns(t)} for t in insp.get_table_names() if not t.startswith("sqlite_")}

            return await conn.run_sync(_reflect)
    finally:
        await engine.dispose()


async def read_alembic_version(url: str) -> str | None:
    """读目标库 alembic_version（无则 None）。"""
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            return (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalar_one_or_none()
    finally:
        await engine.dispose()


async def reconcile(pg_url: str, sqlite_path: Path, label: str) -> bool:
    """对账两库 alembic_version / 表集合 / 逐表列集，输出对账清单。

    参数:
    - pg_url (str): PG 目标库连接串。
    - sqlite_path (Path): SQLite 临时文件库路径。
    - label (str): 输出小节标题。

    返回:
    - bool: 全部一致返回 True。
    """
    lite_url = f"sqlite+aiosqlite:///{sqlite_path.resolve().as_posix()}"
    ok = True
    out(f"== {label} ==")
    pg_ver = await read_alembic_version(pg_url)
    lite_ver = await read_alembic_version(lite_url)
    ver_ok = pg_ver is not None and pg_ver == lite_ver
    ok = ok and ver_ok
    out(f"[version] alembic_version: pg={pg_ver} / sqlite={lite_ver}  {'✓ 一致' if ver_ok else '✗'}")

    pg_tables = await inspect_tables(pg_url)
    lite_tables = await inspect_tables(lite_url)
    only_lite = sorted(set(lite_tables) - set(pg_tables))
    only_pg = sorted(set(pg_tables) - set(lite_tables))
    set_ok = not only_lite and not only_pg
    ok = ok and set_ok
    out(f"[tables] sqlite={len(lite_tables)} 表 / pg={len(pg_tables)} 表  {'✓ 集合一致' if set_ok else '✗'}")
    if only_lite:
        out(f"  仅 SQLite 有: {only_lite}")
    if only_pg:
        out(f"  仅 PostgreSQL 有: {only_pg}")

    out("[columns] 逐表列集对账（表名 × 两库列数 × 差异）：")
    for t in sorted(set(pg_tables) & set(lite_tables)):
        diff_l = sorted(lite_tables[t] - pg_tables[t])
        diff_p = sorted(pg_tables[t] - lite_tables[t])
        good = not diff_l and not diff_p
        ok = ok and good
        mark = "✓" if good else f"✗ sqlite独有={diff_l} pg独有={diff_p}"
        out(f"  {t:28} {len(lite_tables[t]):>3} / {len(pg_tables[t]):>3} 列  {mark}")

    out(f"== {label} 总结果: " + ("PASS" if ok else "FAIL") + " ==")
    return ok


async def main_async(pg_url: str, skip_upgrade_attempt: bool) -> bool:
    """A 段（真 upgrade 尝试证据）+ B 段（自举路径终验）主流程。

    参数:
    - pg_url (str): PG 目标库连接串。
    - skip_upgrade_attempt (bool): 跳过 A 段（只做自举终验）。

    返回:
    - bool: B 段对账全部一致返回 True（A 段失败只出证据，不影响退出码）。
    """
    pg_env = {"DATABASE_TYPE": "postgres", **_pg_env(pg_url)}
    sqlite_path = Path(tempfile.gettempdir()) / "m19_ddl_sqlite.db"
    sqlite_posix = sqlite_path.resolve().as_posix()

    # ---- A 段：真 upgrade 尝试（简报字面要求；预期失败，捕获证据）----
    if not skip_upgrade_attempt:
        out("=" * 72)
        out("A 段｜真 upgrade 尝试（简报 M19.1 字面要求：空库 alembic upgrade head）")
        out("=" * 72)
        await recreate_pg_database(pg_url)
        if sqlite_path.exists():
            sqlite_path.unlink()
        pg_ok, pg_evidence = run_alembic_upgrade("pg", pg_env)
        sqlite_ok, sqlite_evidence = run_alembic_upgrade("sqlite", {"DATABASE_TYPE": "sqlite", "DATABASE_NAME": sqlite_posix})
        out(f"[pg]     空库真 upgrade: {'成功' if pg_ok else '失败'}；证据（stderr 尾部）：")
        for ln in pg_evidence.splitlines():
            out(f"    {ln}")
        out(f"[sqlite] 空库真 upgrade: {'成功' if sqlite_ok else '失败'}；证据（stderr 尾部）：")
        for ln in sqlite_evidence.splitlines():
            out(f"    {ln}")
        out("（两方言失败根因一致：根迁移 e082c18b2f01 面向 FastapiAdmin 旧库，17 张既有表的 drop_constraint")
        out("  操作在空库上无表可改——与 README 迁移约定 #1 / DEC-042a「空库走自举路径」的裁定相印证；")
        out("  修复需改 backend/app/alembic/versions/（冻结红线内），留控制器裁定。）")

    # ---- B 段：自举路径终验（官方空库路径，M20 同款）----
    out("=" * 72)
    out("B 段｜自举路径终验（README 迁移约定 #1 + DEC-042a：create_all + stamp head）")
    out("=" * 72)
    await recreate_pg_database(pg_url)
    run_bootstrap("pg", pg_env)
    if sqlite_path.exists():
        sqlite_path.unlink()
    run_bootstrap("sqlite", {"DATABASE_TYPE": "sqlite", "DATABASE_NAME": sqlite_posix})
    return await reconcile(pg_url, sqlite_path, "B 段｜双库自举终验对账")


def _pg_env(pg_url: str) -> dict[str, str]:
    """从 PG 连接串拆出子进程所需环境变量（口令只进环境变量，不打印）。"""
    from sqlalchemy.engine import make_url

    u = make_url(pg_url)
    return {
        "DATABASE_HOST": u.host or "",
        "DATABASE_PORT": str(u.port or 5432),
        "DATABASE_USER": u.username or "",
        "DATABASE_PASSWORD": u.password or "",
        "DATABASE_NAME": u.database or "",
    }


def main() -> None:
    """命令行入口。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    parser = argparse.ArgumentParser(description="FA Alembic DDL 双库终验（A: 真升级证据 / B: 自举路径终验对账）")
    parser.add_argument("--pg-url", default=DEFAULT_PG_URL, help="PG 目标库连接串（该库会被 DROP/CREATE，勿指向既有库）")
    parser.add_argument("--skip-upgrade-attempt", action="store_true", help="跳过 A 段真 upgrade 尝试（只做自举终验）")
    args = parser.parse_args()
    good = asyncio.run(main_async(args.pg_url, args.skip_upgrade_attempt))
    sys.exit(0 if good else 2)


if __name__ == "__main__":
    main()
