# 现网 SQLite → FA PostgreSQL 数据搬迁映射对账表（M19.2）

> 源 = 现网生产库（`sqlite+aiosqlite:///./data/dashboard.db`）的 schema，以 tag
> `pre-fa-migration` 的 `backend/app/models/` 为唯一权威离线副本；目标 = FA 全量
> schema（`alembic upgrade head` 产出，head = `b7c3e9f2a8d1`）。
> 本文档先于搬迁代码提交（简报 M19.2 纪律）；代码实现以本文档为准。

## 0. 表级总览

| 现网表（pre-fa-migration） | FA 目标表 | 策略 |
| --- | --- | --- |
| `tenants` | `tenants` | 一对一整行搬迁，保留 id |
| `dashboard_users` | `sys_user` + `ov_user_profile` | **一拆二**：账户主体进 `sys_user`，OV 身份/密文档案进 `ov_user_profile` |
| `key_records` | `key_records` | 整行搬迁，`dashboard_user_id` 改名 `user_id`（DEC-035） |
| `audit_logs` | `audit_logs` | 整行搬迁 + `tenant_id` 冗余列按 DEC-033 派生 |
| `ldap_config` | —（跳过） | D6 裁决不迁；脚本只统计行数留痕，不读列值 |

插入顺序（FK 依赖）：`tenants` → `sys_user` → `ov_user_profile` → `key_records` → `audit_logs`，单事务提交。

主键/序列纪律：`tenants`/`sys_user`/`key_records`/`audit_logs` 显式插入现网原 id，
完成后按 `pg_get_serial_sequence('<表>', 'id')` `setval` 重置序列（`max(id)` >0 时
`setval(seq, max, true)`；空表 `setval(seq, 1, false)`）。`ov_user_profile` 为 FA 新表、
不保留现网 id，INSERT 省略 id 由序列自增（无需 setval）。

时间列纪律：现网 `TimestampMixin` 只有 `created_at`（SQLite `CURRENT_TIMESTAMP` 存
**naive UTC** 字符串）；FA 两侧列名不同且带时区（`DateTime(timezone=True)`）。统一规则：

- `created_at` → `created_time`：按 UTC 附加 tzinfo（与现网 `server_default func.now()` 的 UTC 语义一致）；
- `updated_time`（FA NOT NULL，现网无对应列）→ 取 `created_at` 同值（最忠实的可用值，宁可重复不造时间）。

## 1. `tenants` → `tenants`（逐列）

| 现网列 | 现网类型 | FA 列 | FA 类型 | 转换规则 |
| --- | --- | --- | --- | --- |
| `id` | INTEGER PK 自增 | `id` | Integer PK 自增 | 显式插入原值 + setval |
| `ov_account_id` | VARCHAR(128) NOT NULL UNIQUE | `ov_account_id` | String(128) NOT NULL 唯一索引 | 1:1 |
| `admin_user_id` | VARCHAR(128) NOT NULL | `admin_user_id` | String(128) NOT NULL | 1:1（OV 侧 user_id 字符串，非看板 FK） |
| `display_name` | VARCHAR(128) NULL | `display_name` | String(128) NULL | 1:1（含 NULL/空串/Unicode 原样） |
| `remark` | TEXT NULL | `remark` | Text NULL | 1:1 |
| `synced_at` | DATETIME NULL | `synced_at` | DateTime(tz) NULL | naive UTC → 附 UTC tzinfo |
| `created_at` | DATETIME NOT NULL | `created_time` | DateTime(tz) NOT NULL | 改名 + 附 UTC tzinfo |
| （无） | — | `updated_time` | DateTime(tz) NOT NULL | = `created_at` |

## 2. `dashboard_users` → `sys_user`（账户主体，逐列）

| 现网列 | 现网类型 | FA 列 | FA 类型 | 转换规则 |
| --- | --- | --- | --- | --- |
| `id` | INTEGER PK 自增 | `id` | Integer PK 自增 | 显式插入原值 + setval（下游 FK 全部同值重定） |
| `username` | VARCHAR(64) NOT NULL UNIQUE | `username` | String(64) NOT NULL 唯一 | 1:1；与目标库既有 username 冲突即中止（见 §6 歧义 ⑧） |
| `password_hash` | VARCHAR(128) NULL | `password` | String(255) NOT NULL | bcrypt 串（`$2b$…`）**原样拷贝零重哈希**——FA `PwdUtil.verify_password` 按前缀分派校验存量 bcrypt；NULL（LDAP 绑定用户）→ 内存随机口令 bcrypt 哈希（哨兵，明文永不落盘/日志），该账号本地口令不可登录（语义与现网一致） |
| `role` | VARCHAR(16) NOT NULL | `is_superuser` | Boolean NOT NULL | `admin` → True；`team_admin`/`user`/未知值 → False（团队管理员由档案 `ov_role='admin'` 派生，见 `dashboard_role_of`） |
| `is_active` | BOOLEAN NOT NULL | `status` | Integer NOT NULL | True → 0（启用）；False → 1（停用） |
| `last_login_at` | DATETIME NULL | `last_login` | DateTime(tz) NULL | 改名 + 附 UTC tzinfo |
| （无） | — | `name` | String(64) NOT NULL | = `username`（b7c3e9f2a8d1 裁定：现网无 name 列、显示名即 username；FA name 已放宽 64） |
| （无） | — | `gender` | String(1) NULL | = FA 模型默认 `'2'`（未知） |
| （无） | — | `uuid` | String(64) NOT NULL 唯一 | 新生成 `uuid.uuid4()` 字符串（与 FA `uuid4_str` 同形态） |
| （无） | — | `mobile`/`email`/`avatar`/`description`/`dept_id`/`gitee_login`/`github_login`/`wx_login`/`qq_login` | NULL | 现网无对应，置 NULL |
| （无） | — | `created_id`/`updated_id`/`deleted_id`/`deleted_time` | NULL | FA 审计列，现网无对应 |
| （无） | — | `is_deleted` | Boolean NOT NULL | False |
| `created_at` | DATETIME NOT NULL | `created_time` | DateTime(tz) NOT NULL | 附 UTC tzinfo |
| （无） | — | `updated_time` | DateTime(tz) NOT NULL | = `created_at` |

现网列 `auth_source`/`ldap_username`/`ldap_dn`/`bound_at` 在 FA `sys_user` **无对应 → 丢弃**
（LDAP 域不迁，D6；见 §6 歧义 ④）。

## 3. `dashboard_users` → `ov_user_profile`（OV 档案，逐列）

FA 新表，不保留现网 id（INSERT 省略 id，序列自增）；以 `user_id` 唯一约束对应现网一行。

| 现网列 | FA 列 | FA 类型 | 转换规则 |
| --- | --- | --- | --- |
| `id` | — | Integer PK 自增 | 不保留，省略插入 |
| `id` | `user_id` | Integer NOT NULL FK→`sys_user.id` CASCADE 唯一 | = 现网 `id`（一对一） |
| `tenant_id` | `tenant_id` | Integer NULL FK→`tenants.id` CASCADE | 1:1（平台管理员为 NULL） |
| `ov_user_id` | `ov_user_id` | String(128) NULL | 1:1 |
| `ov_role` | `ov_role` | String(32) NULL | 1:1 原样（`dashboard_role_of` 派生 team_admin 依赖它，勿换算） |
| `ov_user_key_encrypted` | `ov_user_key_encrypted` | Text NULL | **密文原样搬运，不解密不重加密**（SHA-256(SECRET_KEY) 派生零重加密兼容，M3/M7） |
| `key_synced_at` | `key_synced_at` | DateTime(tz) NULL | 附 UTC tzinfo |
| `must_change_password` | `must_change_password` | Boolean NOT NULL | 1:1 |
| `created_at` | `created_time` | DateTime(tz) NOT NULL | 附 UTC tzinfo |
| （无） | `updated_time` | DateTime(tz) NOT NULL | = `created_at` |

唯一约束 `uq_tenant_ov_user`（`tenant_id`,`ov_user_id`）两侧同名同定义，数据天然满足。

## 4. `key_records` → `key_records`（逐列）

| 现网列 | FA 列 | FA 类型 | 转换规则 |
| --- | --- | --- | --- |
| `id` | `id` | Integer PK 自增 | 显式插入原值 + setval |
| `tenant_id` | `tenant_id` | Integer NOT NULL FK→`tenants.id` CASCADE | 1:1 |
| `dashboard_user_id` | `user_id` | Integer NOT NULL FK→`sys_user.id` CASCADE | **改名（DEC-035 已裁定）**，同值重定指向 `sys_user.id` |
| `ov_user_id` | `ov_user_id` | String(128) NOT NULL | 1:1 |
| `key_kind` | `key_kind` | String(16) NOT NULL | 1:1（admin/user） |
| `key_hint` | `key_hint` | String(32) NOT NULL | 1:1（只存前缀 hint，无明文） |
| `seed_used` | `seed_used` | Boolean NOT NULL | 1:1 |
| `is_current` | `is_current` | Boolean NOT NULL | 1:1；部分唯一索引 `uq_key_record_current`（`user_id` WHERE `is_current`）双侧同定义 |
| `note` | `note` | Text NULL | 1:1 |
| `issued_by` | `issued_by` | Integer NULL FK→`sys_user.id` SET NULL | 同值重定指向 `sys_user.id` |
| `created_at` | `created_time` | DateTime(tz) NOT NULL | 附 UTC tzinfo |
| （无） | `updated_time` | DateTime(tz) NOT NULL | = `created_at` |

## 5. `audit_logs` → `audit_logs`（逐列）

| 现网列 | FA 列 | FA 类型 | 转换规则 |
| --- | --- | --- | --- |
| `id` | `id` | Integer PK 自增 | 显式插入原值 + setval |
| （无） | `tenant_id` | Integer NULL FK→`tenants.id` SET NULL | **派生（DEC-033 冗余列回填）**：= 操作者（`actor_user_id`）在现网 `dashboard_users.tenant_id` 的值；actor 为 NULL 或操作者无团队 → NULL |
| `actor_user_id` | `actor_user_id` | Integer NULL FK→`sys_user.id` SET NULL | 同值重定指向 `sys_user.id` |
| `actor_name` | `actor_name` | String(64) NOT NULL | 1:1 |
| `action` | `action` | String(64) NOT NULL 索引 | 1:1 |
| `target_type` | `target_type` | String(32) NULL | 1:1 |
| `target_id` | `target_id` | String(128) NULL | 1:1 |
| `detail_json` | `detail_json` | Text NULL | 1:1（脱敏 JSON 原样） |
| `ip` | `ip` | String(64) NULL | 1:1 |
| `created_at` | `created_time` | DateTime(tz) NOT NULL | 附 UTC tzinfo |
| （无） | `updated_time` | DateTime(tz) NOT NULL | = `created_at` |

## 6. 映射歧义 / 关切清单（逐条，未自行改 app/ model）

1. **简报表名与实际 schema 不符（记档不改码）**：简报把现网五表记作
   `sys_user`/`ov_user_profile`/`tenants`/`key_records`/`audit_logs`；tag
   `pre-fa-migration` 的现网实际为 `dashboard_users`（OV 档案字段内联，无独立
   profile 表）+ `tenants` + `key_records` + `audit_logs`（+`ldap_config` 跳过）。
   本映射按实际 schema 编写，"五表纪律"落实为 4 张搬迁表 + 1 张跳过表。
2. **现网无 `updated_at`**：`TimestampMixin` 仅 `created_at`；FA `updated_time`
   NOT NULL → 取 `created_at` 同值。
3. **时区语义**：现网 `created_at` 为 SQLite naive UTC 字符串；FA 列带时区 →
   统一按 UTC 附加 tzinfo（现网 `server_default func.now()` 在 SQLite 即 UTC）。
4. **LDAP 绑定用户四列丢弃**：`auth_source`/`ldap_username`/`ldap_dn`/`bound_at`
   在 FA 无对应（D6 不迁 LDAP 域）。副作用：LDAP 用户的本地口令哨兵化（§2），
   迁后只能经 LDAP 重新绑定流程恢复登录——FA 侧 LDAP 能力不在 M19 范围，留 M20 指引。
5. **`role` 三值 → 单布尔位**：FA 侧团队管理员是派生角色
   （`dashboard_role_of(is_superuser, ov_role)`），`ov_role` 逐字拷贝即可无损还原。
6. **`audit_logs.tenant_id` 为派生列**：现网无此列，按 DEC-033 取操作者团队回填；
   操作者被物理删除的历史日志（悬挂 actor_user_id 在现网 FK 下不可能存在，SQLite
   未开 pragma foreign_keys 时理论可悬挂）→ 派生失败置 NULL，报告关切。
7. **`key_records.dashboard_user_id → user_id` 改名**：DEC-035 已裁定，非歧义，记录备查。
8. **username 唯一冲突**：目标库若已有 `.env` 权威超管（`FIRST_ADMIN_USERNAME`，
   现网默认同为 `admin`）与现网同名 → **默认中止零写入**（TRUNCATE 前快照检查；修复轮 1 /
   I-1 前实现把查询放在 TRUNCATE 后的同事务内，PG 事务内可见截断后空表 → 恒过不可达，已修复）；
   `--allow-username-clash` 显式放行（警告后继续，同名行随 TRUNCATE 清除并以现网行覆盖，决策归操作者）。
   M20 执行前仍需按任务报告 §6.4 预裁定：改 env 超管名错开 / 目标库暂不配置 FIRST_ADMIN_*。
9. **`must_change_password` server_default**：FA 有 `DEFAULT false`，搬迁行显式带
   现网值，不依赖 server_default。
10. **FA 新增列的填充值**：`uuid` 新生成；`gender='2'`（FA 默认）；
    `name=username`；`description`/`mobile`/`email`/`avatar`/`dept_id`/审计三 id
    置 NULL——均为 FA 语义内的安全默认，不虚构业务数据。
11. **`ldap_config` 行数统计纪律**：跳过表只 `SELECT COUNT(*)` 留痕，不读
    `bind_password_enc` 等列值（密文纪律）。
