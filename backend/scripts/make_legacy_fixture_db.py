"""合成现网 schema 数据集生成器（M19.4，可复现）。

按 tag ``pre-fa-migration`` 的 ``backend/app/models/`` 逐列还原现网 SQLite DDL
（``tenants`` / ``dashboard_users`` / ``key_records`` / ``audit_logs`` / ``ldap_config``），
灌入代表性合成数据：四张搬迁表各 ≥20 行，覆盖 NULL / 空串 / Unicode 长文本 / 布尔双值 /
时间戳边界 / 64 长 username；``key_records`` 与 ``dashboard_users.ov_user_key_encrypted``
含 ≥3 条真实派生形态密文（SHA-256(SECRET_KEY) → Fernet，与现网 ``app/core/crypto.py``
逐字节一致）。明文 key 由脚本内存随机生成，**只进密文列，绝不打印/落盘**。

产物是纯测试夹具，不是真实数据；真实现网库副本到位后由
``migrate_legacy_sqlite_to_pg.py`` 直接对副本执行（M20）。

用法（后端目录下）::

    uv run python scripts/make_legacy_fixture_db.py --out <fixture.db> [--seed 20261213] \
        [--crypto-secret <夹具口令；建议用环境变量 M19_CRYPTO_SECRET 传入>]

夹具口令只用于生成夹具密文，与搬迁 ``--verify`` 传同一值即可解；本文件内置默认值仅为
离线复现兜底，**不得**用于任何真实环境。
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import os
import random
import secrets
import sqlite3
import sys
from pathlib import Path

import bcrypt
from cryptography.fernet import Fernet

#: 夹具加密口令兜底值（仅夹具复现用；优先环境变量 M19_CRYPTO_SECRET）
DEFAULT_FIXTURE_SECRET = "m19-fixture-secret-NOT-FOR-PRODUCTION-00"
SECRET_ENV = "M19_CRYPTO_SECRET"


def out(msg: str = "") -> None:
    """打印一行（UTF-8 兜底，Windows 控制台不因中文炸编码）。"""
    print(msg)

DDL: tuple[str, ...] = (
    """
    CREATE TABLE tenants (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ov_account_id VARCHAR(128) NOT NULL UNIQUE,
        admin_user_id VARCHAR(128) NOT NULL,
        display_name VARCHAR(128),
        remark TEXT,
        synced_at DATETIME,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE dashboard_users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username VARCHAR(64) NOT NULL UNIQUE,
        password_hash VARCHAR(128),
        role VARCHAR(16) NOT NULL,
        is_active BOOLEAN NOT NULL,
        tenant_id INTEGER REFERENCES tenants(id) ON DELETE CASCADE,
        ov_user_id VARCHAR(128),
        ov_role VARCHAR(32),
        ov_user_key_encrypted TEXT,
        key_synced_at DATETIME,
        must_change_password BOOLEAN NOT NULL,
        last_login_at DATETIME,
        auth_source VARCHAR(8) NOT NULL DEFAULT 'local',
        ldap_username VARCHAR(128),
        ldap_dn VARCHAR(256),
        bound_at DATETIME,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    "CREATE UNIQUE INDEX ix_dashboard_users_username ON dashboard_users (username)",
    "CREATE INDEX ix_dashboard_users_tenant_id ON dashboard_users (tenant_id)",
    "CREATE UNIQUE INDEX uq_dashboard_users_ldap_username ON dashboard_users (ldap_username)",
    """
    CREATE TABLE key_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        dashboard_user_id INTEGER NOT NULL REFERENCES dashboard_users(id) ON DELETE CASCADE,
        ov_user_id VARCHAR(128) NOT NULL,
        key_kind VARCHAR(16) NOT NULL,
        key_hint VARCHAR(32) NOT NULL,
        seed_used BOOLEAN NOT NULL,
        is_current BOOLEAN NOT NULL,
        note TEXT,
        issued_by INTEGER REFERENCES dashboard_users(id) ON DELETE SET NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    "CREATE INDEX ix_key_records_tenant_id ON key_records (tenant_id)",
    "CREATE INDEX ix_key_records_dashboard_user_id ON key_records (dashboard_user_id)",
    "CREATE INDEX ix_key_records_is_current ON key_records (is_current)",
    "CREATE UNIQUE INDEX uq_key_record_current ON key_records (dashboard_user_id) WHERE is_current",
    """
    CREATE TABLE audit_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        actor_user_id INTEGER REFERENCES dashboard_users(id) ON DELETE SET NULL,
        actor_name VARCHAR(64) NOT NULL,
        action VARCHAR(64) NOT NULL,
        target_type VARCHAR(32),
        target_id VARCHAR(128),
        detail_json TEXT,
        ip VARCHAR(64),
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    "CREATE INDEX ix_audit_logs_actor_user_id ON audit_logs (actor_user_id)",
    "CREATE INDEX ix_audit_logs_action ON audit_logs (action)",
    """
    CREATE TABLE ldap_config (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        enabled BOOLEAN,
        server_host VARCHAR(256),
        server_port INTEGER,
        encryption VARCHAR(16),
        bind_dn VARCHAR(256),
        bind_password_enc TEXT,
        user_base_dn VARCHAR(256),
        user_filter VARCHAR(256),
        attr_uid VARCHAR(64),
        attr_mail VARCHAR(64),
        attr_display_name VARCHAR(64),
        updated_at DATETIME,
        updated_by_id INTEGER REFERENCES dashboard_users(id) ON DELETE SET NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
)

#: 时间戳边界样本（naive UTC 字符串，与 SQLite CURRENT_TIMESTAMP 同形态）
TS_OLD = "2020-01-01 00:00:00"
TS_LEAP = "2024-02-29 12:34:56"
TS_NOW = "2026-12-13 08:00:00"
TS_FUTURE = "2035-12-31 23:59:59"
BOUNDARY_TS = [TS_OLD, TS_LEAP, TS_NOW, TS_FUTURE]

LONG_UNICODE_REMARK = "超长 Unicode 备注：" + ("风控复核要点·多租户密钥轮换审计留痕。" * 9)  # ~300+ 字符
LONG_UNICODE_DETAIL = f'{{"ctx": "详情含中文与 emoji 形态样本 €—【】-以及超长文本{"。" * 200}", "n": 7}}'


def fixture_fernet(secret: str) -> Fernet:
    """按现网派生形态构造 Fernet（SHA-256 → urlsafe_b64）。"""
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def gen_plain_key(rng: random.Random) -> str:
    """内存随机生成明文 key（sk- 前缀 + 40 hex，形似现网 OV user key）；只返回值进密文列。"""
    return f"sk-m19-fixture-{rng.getrandbits(160):040x}"


def hash_pw(plain: str) -> str:
    """bcrypt 哈希（夹具用 rounds=4 提速；FA 校验不敏感 rounds，真库搬迁不涉及本函数）。"""
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt(rounds=4)).decode()


def build_dataset(rng: random.Random, fernet: Fernet) -> dict[str, list[tuple]]:
    """构造五表合成数据（纯内存）。

    参数:
    - rng (random.Random): 种子化的随机源（可复现）。
    - fernet (Fernet): 夹具密文加密器。

    返回:
    - dict[str, list[tuple]]: 表名 → 插入行（列序与 DDL 一致）。
    """
    tenants = [
        (1, "acct-m19-t1", "ov-user-acc1-admin", "研发一组", None, TS_LEAP, TS_OLD),
        (2, "acct-m19-t2", "ov-user-acc2-admin", "", LONG_UNICODE_REMARK, None, TS_NOW),
        (3, "acct-m19-t3", "ov-user-acc3-admin", "测试租户³—Unicode", "空格  尾部  保留", TS_FUTURE, TS_LEAP),
    ]
    # 19 个「缓存无成员」租户（OV 账户缓存可独立于成员存在），凑足 ≥20 行并铺边界数据
    for i in range(4, 23):
        tenants.append(
            (
                i, f"acct-m19-cache-{i:02d}", f"ov-user-acc{i}-admin",
                None if i % 3 == 0 else ("" if i % 3 == 1 else f"缓存租户{i}—Unicode €"),
                None if i % 4 == 0 else ("" if i % 4 == 1 else LONG_UNICODE_REMARK if i % 4 == 2 else f"普通备注{i}"),
                None if i % 5 == 0 else BOUNDARY_TS[i % len(BOUNDARY_TS)],
                BOUNDARY_TS[(i + 1) % len(BOUNDARY_TS)],
            )
        )

    users: list[tuple] = []
    keys: list[tuple] = []
    logs: list[tuple] = []
    key_seq = 0

    def add_key(user_id: int, tenant_id: int, ov_user_id: str, kind: str, hint: str, seed_used: bool, current: bool, note: str | None, issued_by: int | None, ts: str) -> None:
        nonlocal key_seq
        key_seq += 1
        keys.append((key_seq, tenant_id, user_id, ov_user_id, kind, hint, seed_used, current, note, issued_by, ts))

    def add_user(uid: int, username: str, password: str | None, role: str, active: bool, tenant_id: int | None,
                 ov_user_id: str | None, ov_role: str | None, encrypted: str | None, key_synced: str | None,
                 must_change: bool, last_login: str | None, auth_source: str, ldap_username: str | None,
                 ldap_dn: str | None, bound_at: str | None, created: str) -> None:
        users.append((uid, username, password, role, active, tenant_id, ov_user_id, ov_role, encrypted, key_synced,
                      must_change, last_login, auth_source, ldap_username, ldap_dn, bound_at, created))

    # 平台管理员（无团队，role=admin；ov_role 为 NULL：平台管理员不走 OV user 角色）
    add_user(1, "admin", hash_pw("m19-admin-pw"), "admin", True, None, None, None, None, None, False, TS_NOW, "local", None, None, None, TS_OLD)
    add_user(2, "admin-legacy-2", hash_pw("m19-admin-pw2"), "admin", False, None, None, None, None, None, False, None, "local", None, None, None, TS_LEAP)

    uid = 2
    team_admin_ids: dict[int, int] = {}
    for t in (1, 2, 3):
        uid += 1
        admin_id = uid
        team_admin_ids[t] = admin_id
        ov_admin = f"ov-user-{admin_id:03d}"
        admin_plain = gen_plain_key(rng)
        add_user(admin_id, f"team{t}-admin", hash_pw(f"m19-t{t}-admin-pw"), "team_admin", True, t, ov_admin, "admin",
                 fernet.encrypt(admin_plain.encode()).decode(), TS_NOW, False, TS_LEAP, "local", None, None, None, TS_OLD)
        # 团队管理员密文 + current admin key（key_hint 只留前 8 位，绝不存明文）
        add_key(admin_id, t, ov_admin, "admin", admin_plain[:8], True, True, None, None, TS_LEAP)
        # 历史（已翻转）key：同用户第二条 is_current=0（hint 同样只留前 8 位）
        old_plain = gen_plain_key(rng)
        add_key(admin_id, t, ov_admin, "admin", old_plain[:8], False, False, "轮换前历史行", admin_id, TS_OLD)

        for m in range(1, 8):
            uid += 1
            ov_uid = f"ov-user-{uid:03d}"
            created = BOUNDARY_TS[(uid) % len(BOUNDARY_TS)]
            # 七类成员形态：普通 / 空串 note / 长备注 / LDAP 绑定 / 未开通 OV / 停用 / 须改密
            variant = m % 7
            password: str | None = hash_pw(f"m19-t{t}-u{m}-pw")
            ldap_u = ldap_dn = bound = None
            auth = "local"
            ov_id: str | None = ov_uid
            ov_role: str | None = "user"
            active = True
            must = False
            note_variants = [None, "", "成员备注—Unicode € 【】", None, None, None, None]
            if variant == 3:  # LDAP 绑定：本地口令作废置空（现网语义）
                password = None
                auth = "ldap"
                ldap_u = f"ldap-user-{uid:03d}"
                ldap_dn = f"uid=ldap-user-{uid:03d},ou=people,dc=m19,dc=fixture"
                bound = TS_NOW
            elif variant == 4:  # 两段式开通前的本地未开通用户：无 OV 身份
                ov_id = None
                ov_role = None
            elif variant == 5:
                active = False
            elif variant == 6:
                must = True
            encrypted: str | None = None
            key_synced: str | None = None
            if ov_id is not None and variant != 5:  # 停用用户不签新 key
                plain = gen_plain_key(rng)
                encrypted = fernet.encrypt(plain.encode()).decode()
                key_synced = TS_NOW if uid % 2 == 0 else TS_LEAP
                add_key(uid, t, ov_uid, "user", plain[:8], uid % 3 == 0, True, note_variants[variant - 1], admin_id, created)
                if variant == 1:  # 额外一条历史 key 行
                    his_plain = gen_plain_key(rng)
                    add_key(uid, t, ov_uid, "user", his_plain[:8], False, False, "", admin_id, TS_OLD)
            add_user(uid, f"team{t}-user{m:02d}" if m != 6 else f"team{t}-" + "x" * 58,  # 64 长 username 边界（按租户唯一）
                     password, "user", active, t, ov_id, ov_role, encrypted, key_synced, must,
                     TS_NOW if uid % 4 == 0 else None, auth, ldap_u, ldap_dn, bound, created)

    # 审计日志：≥20 行，覆盖 NULL actor（系统动作）/ 空 target / 长 Unicode detail / ip 变体
    actions = ["tenant.create", "user.create", "user.key", "user.key.regenerate", "credential.view", "user.disable", "tenant.update"]
    user_by_id = {u[0]: u for u in users}
    for i in range(1, 27):
        if i == 9:  # 系统/外部动作：actor 为 NULL（SET NULL 边界；FA 侧 tenant_id 由搬迁脚本按 DEC-033 派生为 NULL）
            actor_id, actor_name = None, "system"
        else:
            actor_id = 1 + (i % (len(users)))
            actor_name = str(user_by_id[actor_id][1])
        detail = LONG_UNICODE_DETAIL if i % 5 == 0 else ("" if i % 7 == 0 else None)
        logs.append(
            (
                i, actor_id, actor_name, actions[i % len(actions)],
                None if i % 6 == 0 else ("tenant" if i % 2 == 0 else "dashboard_user"),
                "" if i % 11 == 0 else (str(i) if i % 6 != 0 else None),
                detail, "" if i % 8 == 0 else ("203.0.113." + str(i) if i % 3 == 0 else None),
                BOUNDARY_TS[i % len(BOUNDARY_TS)],
            )
        )

    ldap_rows = []
    for i in (1, 2, 3):
        # 夹具偏离说明：现网 ldap_config 整表恒 id=1 单行；夹具造 3 行仅为"跳过表也有数据"，
        # bind_password_enc 用内存随机口令加密（明文不落盘）
        enc = fernet.encrypt(secrets.token_bytes(24)).decode()
        ldap_rows.append((i, i == 1, f"ldap{i}.m19.fixture", 389 + i, ["none", "starttls", "ldaps"][i - 1],
                          f"cn=admin,dc=m{i},dc=fixture", enc, "ou=people,dc=m19,dc=fixture",
                          "(uid={{username}})", "uid", "mail", "displayName", TS_NOW, 1 if i == 1 else None, TS_OLD))

    return {"tenants": tenants, "dashboard_users": users, "key_records": keys, "audit_logs": logs, "ldap_config": ldap_rows}


def main() -> None:
    """命令行入口：生成夹具 SQLite 库并打印行数账目（无任何明文 key 输出）。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    parser = argparse.ArgumentParser(description="生成合成现网 schema 夹具库（M19.4，可复现）")
    parser.add_argument("--out", default="m19_fixture_legacy.db", help="输出 SQLite 文件路径（已存在则覆盖）")
    parser.add_argument("--seed", type=int, default=20261213, help="随机种子（默认固定，可复现）")
    parser.add_argument("--crypto-secret", default=None, help=f"夹具加密口令；优先环境变量 {SECRET_ENV}（不打印）")
    args = parser.parse_args()
    secret = args.crypto_secret or os.getenv(SECRET_ENV) or DEFAULT_FIXTURE_SECRET

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        out_path.unlink()

    rng = random.Random(args.seed)
    data = build_dataset(rng, fixture_fernet(secret))

    conn = sqlite3.connect(str(out_path))
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        for stmt in DDL:
            conn.execute(stmt)
        order = ("tenants", "dashboard_users", "key_records", "audit_logs", "ldap_config")
        for table in order:
            rows = data[table]
            placeholders = ",".join("?" * len(rows[0]))
            conn.executemany(f"INSERT INTO {table} VALUES ({placeholders})", rows)
        conn.commit()
        out(f"== M19 合成夹具库已生成: {out_path}（seed={args.seed}）==")
        for table in order:
            n = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            out(f"  {table:16}{n:>4} 行")
        n_enc = conn.execute("SELECT COUNT(*) FROM dashboard_users WHERE ov_user_key_encrypted IS NOT NULL").fetchone()[0]
        n_current = conn.execute("SELECT COUNT(*) FROM key_records WHERE is_current").fetchone()[0]
        n_current_users = conn.execute("SELECT COUNT(DISTINCT dashboard_user_id) FROM key_records WHERE is_current").fetchone()[0]
        out(f"密文档案行: {n_enc}（SHA-256(SECRET_KEY)→Fernet 真实派生形态）；current key 行 {n_current}（覆盖 {n_current_users} 用户）")
        out("明文 key 只存在于生成过程内存与密文列，未打印/未落盘。")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
