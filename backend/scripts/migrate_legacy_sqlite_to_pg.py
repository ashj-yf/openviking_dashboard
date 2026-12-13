"""现网 SQLite → FA PostgreSQL 数据搬迁脚本（M19.2 / M20 一键入口）。

把现网生产库（tag ``pre-fa-migration`` 的 ``dashboard_users``/`tenants`/`key_records`/
`audit_logs`，`ldap_config` 按 D6 裁决跳过）搬迁到 FA 全量 schema 的 PostgreSQL 库。
列级映射以 ``backend/scripts/legacy-migration-map.md`` 为唯一权威（文档先行纪律），
本脚本不内嵌任何映射决策之外的字段换算。

要点（与映射文档逐条对应）：
- ``dashboard_users`` 一拆二：账户主体进 ``sys_user``，OV 身份与密文档案进 ``ov_user_profile``；
- 密文列 ``ov_user_key_encrypted`` **原样搬运不解密不重加密**（SHA-256(SECRET_KEY) 派生
  与 ``app.core.ov_crypto`` 逐字节一致，零重加密兼容）；
- 现网仅 ``created_at``（naive UTC）→ ``created_time`` 附 UTC 时区、``updated_time`` 同值；
- 显式 id 插入后按 ``pg_get_serial_sequence`` 重置序列；
- 单事务提交：任何一表失败整体回滚，不留半写。

用法（后端目录下）::

    uv run python scripts/migrate_legacy_sqlite_to_pg.py --source <现网库.db> \
        --target postgresql+asyncpg://user:pass@host:port/db [选项]

- ``--dry-run``：只打印映射与行数，不写库（幂等自证）；
- ``--setup-schema``：目标库为空库时先走官方自举路径（create_all + stamp head，README 迁移
  约定 #1 / DEC-042a；默认只校验 schema 版本，**不**直接跑 alembic upgrade head——空库会因根
  迁移面向旧库的约束收敛操作而失败）；
- ``--replace``：目标五表非空时先 TRUNCATE 再搬（TRUNCATE ... CASCADE 会连带
  sys_user_roles / sys_user_positions / sys_notice_read 等派生表，均为启动期可再生成数据）；
- ``--allow-username-clash``：现网 username 与目标库既有行（如 .env 权威超管）同名时默认中止
  零写入（TRUNCATE **前**快照检查）；本开关显式放行（警告后继续，覆盖决策归操作者）；
- ``--verify``：**单独**执行三项比对（行数 / 外键 / 密文可解；与搬迁互斥分流，搬迁完成后需
  另起一次 ``--verify`` 运行）；
- 加密口令：``--crypto-secret`` 或环境变量 ``M19_CRYPTO_SECRET``（= 现网旧 ``SECRET_KEY``
  原值），只在内存使用，绝不打印/落盘。

明文纪律：解密只发生在 ``--verify`` 的内存中，输出只报行号/成败/长度与前缀布尔，
绝不打印明文 key 与加密口令。
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import os
import secrets
import sqlite3
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

import bcrypt
from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

BACKEND_ROOT = Path(__file__).resolve().parent.parent

#: 插入顺序（FK 依赖）：tenants → sys_user → ov_user_profile → key_records → audit_logs
#: --replace 的 TRUNCATE 也按此组一次性执行（CASCADE 连带派生表）
MIGRATED_TABLES: tuple[str, ...] = ("tenants", "sys_user", "ov_user_profile", "key_records", "audit_logs")
#: 现网跳过表（D6 裁决不迁，只统计行数留痕）
SKIP_TABLE = "ldap_config"
#: 需要显式 id 插入 + setval 重置序列的表（ov_user_profile 走序列自增，不在其中）
SEQUENCE_TABLES: tuple[str, ...] = ("tenants", "sys_user", "key_records", "audit_logs")

SECRET_ENV = "M19_CRYPTO_SECRET"


def out(msg: str = "") -> None:
    """打印一行（UTF-8 兜底，Windows 控制台不因中文炸编码）。"""
    print(msg)


def parse_legacy_dt(raw: object) -> datetime | None:
    """解析现网 SQLite 时间字符串并按 UTC 附加时区；空值返回 None。

    参数:
    - raw (object): 现网列值（str / None）。

    返回:
    - datetime | None: 带 UTC 时区的时间，或 None。
    """
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    dt = datetime.fromisoformat(s.replace("T", " "))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def alembic_head() -> str:
    """从仓库迁移链解析当前 head revision（不硬编码，随链自动跟随）。

    返回:
    - str: head revision id。
    """
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "app" / "alembic"))
    return ScriptDirectory.from_config(cfg).get_current_head()


def read_source(source_path: Path) -> dict[str, list[sqlite3.Row]]:
    """只读打开现网 SQLite 库并读出全部待迁行。

    参数:
    - source_path (Path): 现网库文件路径。

    返回:
    - dict[str, list[sqlite3.Row]]: 现网表名 → 行列表（tenants/dashboard_users/
      key_records/audit_logs；ldap_config 只计数不进结果）。

    异常:
    - SystemExit: 文件不存在或表缺失。
    """
    if not source_path.is_file():
        raise SystemExit(f"[FAIL] 源库不存在: {source_path}")
    conn = sqlite3.connect(f"file:{source_path.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        missing = ({"tenants", "dashboard_users", "key_records", "audit_logs"} | {SKIP_TABLE}) - names
        if missing:
            raise SystemExit(f"[FAIL] 源库缺少现网表: {sorted(missing)}")
        tables = {}
        for t in ("tenants", "dashboard_users", "key_records", "audit_logs"):
            tables[t] = conn.execute(f"SELECT * FROM {t}").fetchall()
        tables[SKIP_TABLE] = conn.execute(f"SELECT COUNT(*) AS n FROM {SKIP_TABLE}").fetchall()
        return tables
    finally:
        conn.close()


def parse_dt_of(row: sqlite3.Row, col: str) -> datetime | None:
    """按列名取现网时间并解析（None 安全）。"""
    return parse_legacy_dt(row[col])


def build_rows(src: dict[str, list[sqlite3.Row]]) -> dict[str, list[dict]]:
    """按映射文档把现网行换算成 FA 目标行（纯内存，纯函数）。

    参数:
    - src (dict[str, list[sqlite3.Row]]): read_source 的结果。

    返回:
    - dict[str, list[dict]]: FA 表名 → 目标行列表（键与 INSERT 列名一致）。
    """
    tenants, users, keys, logs = src["tenants"], src["dashboard_users"], src["key_records"], src["audit_logs"]

    out_tenants = [
        {
            "id": r["id"],
            "ov_account_id": r["ov_account_id"],
            "admin_user_id": r["admin_user_id"],
            "display_name": r["display_name"],
            "remark": r["remark"],
            "synced_at": parse_dt_of(r, "synced_at"),
            "created_time": parse_dt_of(r, "created_at"),
            "updated_time": parse_dt_of(r, "created_at"),
        }
        for r in tenants
    ]

    out_sys_user: list[dict] = []
    out_profile: list[dict] = []
    for r in users:
        created = parse_dt_of(r, "created_at")
        # 现网 bcrypt 口令哈希（$2b$…）原样拷贝零重哈希；NULL（LDAP 绑定用户）→ 内存随机
        # 口令的 bcrypt 哨兵：FA password NOT NULL，且该账号本地口令不可登录（语义与
        # 现网「LDAP 用户本地口令作废」一致）。随机口令只活在内存，绝不落盘/日志。
        password = r["password_hash"] if r["password_hash"] else bcrypt.hashpw(secrets.token_bytes(32), bcrypt.gensalt()).decode()

        out_sys_user.append(
            {
                "id": r["id"],
                "uuid": str(uuid.uuid4()),
                "username": r["username"],
                "password": password,
                "name": r["username"],  # b7c3e9f2a8d1：现网无 name 列，显示名即 username
                "mobile": None,
                "email": None,
                "gender": "2",  # FA 模型默认（未知）
                "avatar": None,
                "is_superuser": r["role"] == "admin",  # 平台管理员位；team_admin 由 profile.ov_role 派生
                "last_login": parse_dt_of(r, "last_login_at"),
                "status": 0 if r["is_active"] else 1,  # FA status：0 启用 / 1 停用
                "description": None,
                "dept_id": None,
                "is_deleted": False,
                "created_time": created,
                "updated_time": created,
                "deleted_time": None,
                "created_id": None,
                "updated_id": None,
                "deleted_id": None,
            }
        )
        out_profile.append(
            {
                "user_id": r["id"],
                "tenant_id": r["tenant_id"],
                "ov_user_id": r["ov_user_id"],
                "ov_role": r["ov_role"],  # 逐字拷贝：dashboard_role_of 派生 team_admin 依赖它
                "ov_user_key_encrypted": r["ov_user_key_encrypted"],  # 密文原样，不解密不重加密
                "key_synced_at": parse_dt_of(r, "key_synced_at"),
                "must_change_password": bool(r["must_change_password"]),
                "created_time": created,
                "updated_time": created,
            }
        )

    out_keys = [
        {
            "id": r["id"],
            "tenant_id": r["tenant_id"],
            "user_id": r["dashboard_user_id"],  # DEC-035：现网 dashboard_user_id 改名 user_id
            "ov_user_id": r["ov_user_id"],
            "key_kind": r["key_kind"],
            "key_hint": r["key_hint"],
            "seed_used": bool(r["seed_used"]),
            "is_current": bool(r["is_current"]),
            "note": r["note"],
            "issued_by": r["issued_by"],
            "created_time": parse_dt_of(r, "created_at"),
            "updated_time": parse_dt_of(r, "created_at"),
        }
        for r in keys
    ]

    # DEC-033：FA audit_logs.tenant_id 为冗余列，现网无对应 → 按操作者团队回填
    tenant_by_user = {u["id"]: u["tenant_id"] for u in users}
    out_logs = [
        {
            "id": r["id"],
            "tenant_id": tenant_by_user.get(r["actor_user_id"]),
            "actor_user_id": r["actor_user_id"],
            "actor_name": r["actor_name"],
            "action": r["action"],
            "target_type": r["target_type"],
            "target_id": r["target_id"],
            "detail_json": r["detail_json"],
            "ip": r["ip"],
            "created_time": parse_dt_of(r, "created_at"),
            "updated_time": parse_dt_of(r, "created_at"),
        }
        for r in logs
    ]
    return {"tenants": out_tenants, "sys_user": out_sys_user, "ov_user_profile": out_profile, "key_records": out_keys, "audit_logs": out_logs}


INSERT_SQLS: dict[str, str] = {
    "tenants": (
        "INSERT INTO tenants (id, ov_account_id, admin_user_id, display_name, remark, synced_at, created_time, updated_time) "
        "VALUES (:id, :ov_account_id, :admin_user_id, :display_name, :remark, :synced_at, :created_time, :updated_time)"
    ),
    "sys_user": (
        "INSERT INTO sys_user (id, uuid, username, password, name, mobile, email, gender, avatar, is_superuser, last_login, "
        "status, description, dept_id, is_deleted, created_time, updated_time, deleted_time, created_id, updated_id, deleted_id) "
        "VALUES (:id, :uuid, :username, :password, :name, :mobile, :email, :gender, :avatar, :is_superuser, :last_login, "
        ":status, :description, :dept_id, :is_deleted, :created_time, :updated_time, :deleted_time, :created_id, :updated_id, :deleted_id)"
    ),
    "ov_user_profile": (
        "INSERT INTO ov_user_profile (user_id, tenant_id, ov_user_id, ov_role, ov_user_key_encrypted, key_synced_at, "
        "must_change_password, created_time, updated_time) VALUES (:user_id, :tenant_id, :ov_user_id, :ov_role, "
        ":ov_user_key_encrypted, :key_synced_at, :must_change_password, :created_time, :updated_time)"
    ),
    "key_records": (
        "INSERT INTO key_records (id, tenant_id, user_id, ov_user_id, key_kind, key_hint, seed_used, is_current, note, "
        "issued_by, created_time, updated_time) VALUES (:id, :tenant_id, :user_id, :ov_user_id, :key_kind, :key_hint, "
        ":seed_used, :is_current, :note, :issued_by, :created_time, :updated_time)"
    ),
    "audit_logs": (
        "INSERT INTO audit_logs (id, tenant_id, actor_user_id, actor_name, action, target_type, target_id, detail_json, ip, "
        "created_time, updated_time) VALUES (:id, :tenant_id, :actor_user_id, :actor_name, :action, :target_type, "
        ":target_id, :detail_json, :ip, :created_time, :updated_time)"
    ),
}


async def check_schema(engine: AsyncEngine) -> str | None:
    """读目标库 alembic_version（无表/无行返回 None）。

    参数:
    - engine (AsyncEngine): 目标库引擎。

    返回:
    - str | None: 目标库当前 revision 或 None。
    """
    async with engine.connect() as conn:
        has = await conn.run_sync(lambda c: inspect(c).has_table("alembic_version"))
        if not has:
            return None
        return (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalar_one_or_none()


async def table_counts(engine: AsyncEngine, tables: tuple[str, ...]) -> dict[str, int]:
    """读目标库各表行数。"""
    async with engine.connect() as conn:
        return {t: (await conn.execute(text(f"SELECT COUNT(*) FROM {t}"))).scalar_one() for t in tables}


#: 自举子进程代码：按当前模型 create_all + stamp head（README 迁移约定 #1 的官方空库路径，
#: 与 ``verify_fa_ddl_dual.py`` B 段一致；空库直接 ``alembic upgrade head`` 会因根迁移
#: e082c18b2f01 面向旧库的 drop_constraint 操作而失败，见任务报告 §1）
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


def run_schema_setup(target_url: str) -> None:
    """对空目标库跑官方自举路径（create_all + stamp head，子进程，连接参数经环境变量传入）。"""
    u = make_url(target_url)
    env = os.environ.copy()
    env.update(
        {
            "DATABASE_TYPE": "postgres",
            "DATABASE_HOST": u.host or "",
            "DATABASE_PORT": str(u.port or 5432),
            "DATABASE_USER": u.username or "",
            "DATABASE_PASSWORD": u.password or "",
            "DATABASE_NAME": u.database or "",
        }
    )
    proc = subprocess.run(
        [sys.executable, "-c", BOOTSTRAP_CODE, str(BACKEND_ROOT)],
        cwd=str(BACKEND_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0 or "bootstrap-ok" not in (proc.stdout or ""):
        tail = (proc.stderr or proc.stdout or "")[-800:]
        raise SystemExit(f"[FAIL] 空库自举（create_all + stamp head）失败（exit {proc.returncode}），尾部输出：\n{tail}")
    out("[schema] 空库自举完成（create_all + stamp head，README 迁移约定 #1）")


async def migrate(source_path: Path, target_url: str, dry_run: bool, replace: bool, setup_schema: bool, allow_username_clash: bool) -> None:
    """执行搬迁主流程（dry-run 只读；真实写入单事务）。

    参数:
    - source_path (Path): 现网 SQLite 库路径。
    - target_url (str): FA PostgreSQL 连接串（postgresql+asyncpg://…）。
    - dry_run (bool): 只打印映射与行数，不写库。
    - replace (bool): 目标五表非空时 TRUNCATE 后重搬。
    - setup_schema (bool): 目标库为空库时先走官方自举路径（create_all + stamp head）。
    - allow_username_clash (bool): username 冲突时显式放行（默认命中即中止零写入）。
    """
    if make_url(target_url).drivername.split("+")[0] != "postgresql":
        raise SystemExit("[FAIL] --target 必须是 PostgreSQL 连接串（postgresql+asyncpg://…）")
    src = read_source(source_path)
    rows = build_rows(src)
    head = alembic_head()
    engine = create_async_engine(target_url, pool_pre_ping=True)

    try:
        version = await check_schema(engine)
        if version is None:
            if not setup_schema:
                raise SystemExit(
                    "[FAIL] 目标库还没有 FA schema（无 alembic_version）。请先按 README 迁移约定自举（启动一次应用或跑 scripts/verify_fa_ddl_dual.py 的 B 段），或加 --setup-schema 让本脚本代跑。"
                )
            run_schema_setup(target_url)
            version = await check_schema(engine)
        if version != head:
            raise SystemExit(f"[FAIL] 目标库 schema 版本 {version} != 仓库 head {head}，请先完成自举/迁移。")

        existing = await table_counts(engine, MIGRATED_TABLES)
        non_empty = {t: n for t, n in existing.items() if n > 0}
        out("== M19 搬迁" + ("（dry-run，不写库）" if dry_run else "") + "==")
        out(f"源库: {source_path}")
        out(f"目标: {make_url(target_url).render_as_string(hide_password=True)}  alembic_version={version} (head={head})")

        ldap_rows = src[SKIP_TABLE][0]["n"]
        out("表映射与行数:")
        out(f"  tenants          {len(src['tenants']):>4} → tenants          {len(rows['tenants']):>4}")
        out(f"  dashboard_users  {len(src['dashboard_users']):>4} → sys_user         {len(rows['sys_user']):>4}")
        out(f"  {'':16}    → ov_user_profile  {len(rows['ov_user_profile']):>4}（一拆二，FA 新表不保留现网 id）")
        out(f"  key_records      {len(src['key_records']):>4} → key_records      {len(rows['key_records']):>4}（dashboard_user_id→user_id，DEC-035）")
        out(f"  audit_logs       {len(src['audit_logs']):>4} → audit_logs       {len(rows['audit_logs']):>4}（tenant_id 按 DEC-033 派生）")
        out(f"  {SKIP_TABLE:16}{ldap_rows:>4} → （跳过，D6 裁决不迁；仅计数留痕）")
        sentinel_users = sum(1 for u in src["dashboard_users"] if u["password_hash"] is None)
        out(f"哨兵口令用户（现网 password_hash 为空，本地不可登录）: {sentinel_users} 行")
        derived_audit = sum(1 for r in rows["audit_logs"] if r["tenant_id"] is not None)
        out(f"audit_logs.tenant_id 派生成功行: {derived_audit}/{len(rows['audit_logs'])}（其余 NULL：操作者无团队或为空）")

        if dry_run:
            out("插入顺序: tenants → sys_user → ov_user_profile → key_records → audit_logs；显式 id + " + ", ".join(SEQUENCE_TABLES) + " setval")
            out("（dry-run 未写任何数据）")
            return

        if non_empty and not replace:
            raise SystemExit(f"[FAIL] 目标表非空: {non_empty}。请换空库/重建，或确认后加 --replace（将 TRUNCATE 五表 CASCADE）。")
        if non_empty:
            out(f"[--replace] 将 TRUNCATE {', '.join(MIGRATED_TABLES)} CASCADE（现有行数 {non_empty}，.env 权威超管等种子行一并清除；连带 sys_user_roles/sys_user_positions/sys_notice_read 等派生表）")

        # username 唯一冲突前置检查：按 TRUNCATE **前**快照比较（修复轮 1 / I-1：原实现把查询放在
        # TRUNCATE 之后的同事务内，PG 事务内可见截断后空表 → 恒过不可达）。默认命中即中止零写入
        # （报告 §6.4 / 映射文档 §6-8 承诺）；--allow-username-clash 显式放行（警告后继续，覆盖决策归操作者）。
        async with engine.connect() as conn:
            pre_existing_names = set((await conn.execute(text("SELECT username FROM sys_user"))).scalars())
        clash = sorted({r["username"] for r in rows["sys_user"]} & pre_existing_names)
        if clash:
            if not allow_username_clash:
                raise SystemExit(
                    f"[FAIL] username 冲突（目标库已存在，TRUNCATE 前快照）: {clash}。默认中止零写入；"
                    "处置见任务报告 §6.4（改 .env 超管名错开 / 目标库暂不配置 FIRST_ADMIN_*；确认接受覆盖时加 --allow-username-clash）。"
                )
            out(f"[WARN] --allow-username-clash：目标库已有同名 username {clash}，将随 TRUNCATE 清除并以现网行覆盖，继续执行")

        async with engine.begin() as conn:
            if non_empty:
                await conn.execute(text(f"TRUNCATE TABLE {', '.join(MIGRATED_TABLES)} CASCADE"))
            for t in MIGRATED_TABLES:
                if rows[t]:
                    await conn.execute(text(INSERT_SQLS[t]), rows[t])  # 列表参数 → SQLAlchemy 自动 executemany
            for t in SEQUENCE_TABLES:
                seq = (await conn.execute(text("SELECT pg_get_serial_sequence(:t, 'id')"), {"t": t})).scalar_one()
                max_id = (await conn.execute(text(f"SELECT COALESCE(MAX(id), 0) FROM {t}"))).scalar_one()
                if max_id > 0:
                    await conn.execute(text("SELECT setval(:seq, :m, true)"), {"seq": seq, "m": max_id})
                else:
                    await conn.execute(text("SELECT setval(:seq, 1, false)"), {"seq": seq})

        after = await table_counts(engine, MIGRATED_TABLES)
        out("写入完成（单事务），目标行数:")
        for t in MIGRATED_TABLES:
            out(f"  {t:16}{after[t]:>4}")
        out("[OK] 搬迁完成。建议立即跑 --verify 三项比对。")
    finally:
        await engine.dispose()


async def verify(source_path: Path, target_url: str, crypto_secret: str | None) -> bool:
    """三项比对：行数 / 外键与约束 / 密文可解（输出只报行号与成败，无明文）。

    参数:
    - source_path (Path): 现网 SQLite 库路径。
    - target_url (str): FA PostgreSQL 连接串。
    - crypto_secret (str | None): 现网旧 SECRET_KEY 原值（缺失时第 3 项跳过）。

    返回:
    - bool: 三项全过返回 True（第 3 项跳过不算失败，但输出 SKIPPED 标记）。
    """
    src = read_source(source_path)
    engine = create_async_engine(target_url, pool_pre_ping=True)
    ok = True
    try:
        async with engine.connect() as conn:
            # ---- [1] 行数比对 ----
            out("== M19 --verify 三项比对 ==")
            out("[1] 行数比对")
            targets = {"tenants": "tenants", "sys_user": "sys_user", "key_records": "key_records", "audit_logs": "audit_logs"}
            tgt = await table_counts(engine, tuple(targets.values()))
            tgt["ov_user_profile"] = (await conn.execute(text("SELECT COUNT(*) FROM ov_user_profile"))).scalar_one()
            pairs = [
                ("tenants", len(src["tenants"]), "tenants"),
                ("dashboard_users", len(src["dashboard_users"]), "sys_user"),
                ("dashboard_users", len(src["dashboard_users"]), "ov_user_profile"),
                ("key_records", len(src["key_records"]), "key_records"),
                ("audit_logs", len(src["audit_logs"]), "audit_logs"),
            ]
            for src_name, want, tgt_name in pairs:
                good = tgt[tgt_name] == want
                ok = ok and good
                out(f"  {src_name:16}{want:>4} == {tgt_name:16}{tgt[tgt_name]:>4}  {'✓' if good else '✗ MISMATCH'}")

            # ---- [2] 外键/约束校验 ----
            out("[2] 外键/约束校验")
            fk_rows = (
                await conn.execute(
                    text(
                        "SELECT conrelid::regclass::text AS tbl, conname, convalidated FROM pg_constraint "
                        "WHERE contype='f' AND conrelid = ANY(ARRAY['tenants','sys_user','ov_user_profile','key_records','audit_logs']::regclass[]) "
                        "ORDER BY 1, 2"
                    )
                )
            ).fetchall()
            invalid = [r.conname for r in fk_rows if not r.convalidated]
            ok = ok and not invalid
            out(f"  PG FK 约束（五表）convalidated=true: {len(fk_rows) - len(invalid)}/{len(fk_rows)}  {'✓' if not invalid else '✗ ' + str(invalid)}")
            orphan_checks = [
                ("key_records.user_id", "SELECT COUNT(*) FROM key_records k LEFT JOIN sys_user u ON k.user_id=u.id WHERE u.id IS NULL"),
                ("key_records.tenant_id", "SELECT COUNT(*) FROM key_records k LEFT JOIN tenants t ON k.tenant_id=t.id WHERE t.id IS NULL"),
                ("key_records.issued_by", "SELECT COUNT(*) FROM key_records k LEFT JOIN sys_user u ON k.issued_by=u.id WHERE k.issued_by IS NOT NULL AND u.id IS NULL"),
                ("audit_logs.actor_user_id", "SELECT COUNT(*) FROM audit_logs a LEFT JOIN sys_user u ON a.actor_user_id=u.id WHERE a.actor_user_id IS NOT NULL AND u.id IS NULL"),
                ("audit_logs.tenant_id", "SELECT COUNT(*) FROM audit_logs a LEFT JOIN tenants t ON a.tenant_id=t.id WHERE a.tenant_id IS NOT NULL AND t.id IS NULL"),
                ("ov_user_profile.user_id", "SELECT COUNT(*) FROM ov_user_profile p LEFT JOIN sys_user u ON p.user_id=u.id WHERE u.id IS NULL"),
                ("ov_user_profile.tenant_id", "SELECT COUNT(*) FROM ov_user_profile p LEFT JOIN tenants t ON p.tenant_id=t.id WHERE p.tenant_id IS NOT NULL AND t.id IS NULL"),
            ]
            for label, sql in orphan_checks:
                n = (await conn.execute(text(sql))).scalar_one()
                good = n == 0
                ok = ok and good
                out(f"  孤儿行 {label:26}{n:>3}  {'✓' if good else '✗'}")

            # ---- [3] 密文可解比对 ----
            out("[3] 密文可解比对（解密只在内存，输出不含明文）")
            rows = (
                await conn.execute(
                    text("SELECT id, ov_user_key_encrypted FROM ov_user_profile WHERE ov_user_key_encrypted IS NOT NULL ORDER BY id")
                )
            ).fetchall()
            if not crypto_secret:
                out(f"  密文行: {len(rows)}；未提供加密口令（--crypto-secret / {SECRET_ENV}）→ 第 3 项 SKIPPED")
            else:
                from cryptography.fernet import Fernet, InvalidToken

                fernet = Fernet(base64.urlsafe_b64encode(hashlib.sha256(crypto_secret.encode()).digest()))
                failures: list[str] = []
                prefix_ok = 0
                lengths: list[int] = []
                for r in rows:
                    try:
                        plain = fernet.decrypt(r.ov_user_key_encrypted.encode()).decode()
                    except (InvalidToken, UnicodeDecodeError):
                        failures.append(f"profile_id={r.id} DECRYPT_FAIL")
                        continue
                    lengths.append(len(plain))
                    if plain.startswith("sk-"):
                        prefix_ok += 1
                    elif not plain:
                        failures.append(f"profile_id={r.id} EMPTY_PLAINTEXT")
                ok = ok and not failures
                out(f"  密文行: {len(rows)}；可解: {len(rows) - len(failures)}；解密失败: {len(failures)}  {'✓' if not failures else '✗ ' + '; '.join(failures[:10])}")
                if lengths:
                    out(f"  明文形态（仅元数据）: sk- 前缀 {prefix_ok}/{len(lengths)}；长度区间 [{min(lengths)}, {max(lengths)}]")
                # 形态口径（修复轮 1 / M-4）：key 由 OpenViking 服务端签发，现网 extract_user_key 对
                # 响应字段（key/api_key/user_key/apiKey）无前缀假定，M3 黄金向量亦含非 sk- 形态——
                # sk- 计数为形态观察项，不作失败判据；失败判据仅「不可解 / 空明文」。
                out("  明文形态口径: sk- 前缀为观察项不判失败（OV 签发 key 无前缀假定，证据见任务报告修复轮 1 / M-4）；失败判据 = 不可解或空明文")
        out("== verify 总结果: " + ("PASS" if ok else "FAIL") + " ==")
        return ok
    finally:
        await engine.dispose()


def main() -> None:
    """命令行入口：解析参数并分流 migrate / verify。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    parser = argparse.ArgumentParser(description="现网 SQLite → FA PostgreSQL 搬迁（M19/M20）；映射见 backend/scripts/legacy-migration-map.md")
    parser.add_argument("--source", required=True, help="现网 SQLite 库文件路径")
    parser.add_argument("--target", required=True, help="FA PostgreSQL 连接串 postgresql+asyncpg://user:pass@host:port/db")
    parser.add_argument("--dry-run", action="store_true", help="只打印映射与行数，不写库")
    parser.add_argument("--replace", action="store_true", help="目标五表非空时 TRUNCATE 后重搬（CASCADE 连带派生表，种子行一并清除）")
    parser.add_argument("--allow-username-clash", action="store_true", help="现网 username 与目标库同名时放行（默认命中即中止零写入，TRUNCATE 前快照检查）")
    parser.add_argument("--setup-schema", action="store_true", help="目标为空库时先自举（create_all + stamp head，README 迁移约定 #1；空库直跑 alembic upgrade 会失败）")
    parser.add_argument("--verify", action="store_true", help="单独执行三项比对（行数/外键/密文可解；与搬迁互斥分流，搬迁后另起一次运行）")
    parser.add_argument("--crypto-secret", default=None, help=f"现网旧 SECRET_KEY 原值（verify 第 3 项用）；优先取环境变量 {SECRET_ENV}")
    args = parser.parse_args()
    secret = args.crypto_secret or os.getenv(SECRET_ENV)
    if args.verify:
        good = asyncio.run(verify(Path(args.source), args.target, secret))
        sys.exit(0 if good else 2)
    asyncio.run(migrate(Path(args.source), args.target, args.dry_run, args.replace, args.setup_schema, args.allow_username_clash))


if __name__ == "__main__":
    main()
