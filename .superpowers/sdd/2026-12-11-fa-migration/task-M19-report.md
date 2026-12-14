# Task M19 报告：数据迁移与双库双跑比对（3.0 人日，P6 收官件）

> 状态：**DONE_WITH_CONCERNS** —— 五项交付全部落地且全链自证通过；1 条 P0 级关切（简报 M19.1 的「真升级」要求与 README 迁移约定 #1 / DEC-042a 既有裁定冲突，实证为两方言硬崩溃）留控制器裁定，见 §1-A / §7-1。

## §0 状态与基点

- worktree：`D:\python-workspace\openviking_dashboard\.claude\worktrees\agent-a045fea1af7d0335d`（开工硬检查通过：非控制器工作区）。
- 对齐：开工 HEAD 为 `c4f12af`，执行 `git merge a89d615 --no-edit` fast-forward 至集成分支 HEAD **a89d615**，无冲突。
- 需求源：简报 `task-M19-brief.md`；报告路径以派发消息为准（worktree 内本文件）。
- 数据源裁定（简报 §1 Ruling）**确认可行**：现网 schema 已从 tag `pre-fa-migration` 离线完整还原（五表逐列 DDL），合成数据集全链路自证通过；真库一键执行入口已参数化留 M20（§6）。未触发 BLOCKED 条件。
- **改动面合规**：`git diff --name-only a89d615..HEAD -- backend/app/ upstream/ docs/ frontend/ backend/pyproject.toml backend/uv.lock` 为空；全部改动仅 `backend/scripts/` 4 文件（+1210 行实现 +147 行文档，scripts 净增 1357；修复轮 1 前统计笔误 +1064，已更正）与本报告。`backend/app/` 零改动红线 ✓，零新增依赖（stdlib + 既有 SQLAlchemy/asyncpg/aiosqlite/cryptography/bcrypt）✓。
- 提交清单（纪律：映射文档→搬迁脚本→合成/双验工具→报告）：

| 提交 | 内容 |
| --- | --- |
| `f1ef3df` | docs(scripts): M19.2 映射对账文档（文档先行） |
| `e7f1e23` | feat(scripts): M19.2 搬迁脚本（dry-run / --replace / --verify / --setup-schema） |
| `9108299` | feat(scripts): M19.4 夹具生成器 + M19.1 DDL 双库终验脚本 |
| `f3e0e5f` | fix(scripts): 搬迁 executemany 适配 SQLAlchemy 2.0 AsyncConnection |
| （本提交） | 报告 |

## §1 FA Alembic DDL 双库终验（M19.1）

执行脚本：`backend/scripts/verify_fa_ddl_dual.py`（复跑入口，M20 直接重跑）。PG = 容器 `openviking_dashboard-dev-pg` 新库 `m19_fresh`（每轮 DROP/CREATE，未触碰 m16/m10 等既有库）；SQLite = 临时文件库（每轮重建）。

### §1-A 真 upgrade 尝试（简报 M19.1 字面要求）——**两方言均硬失败，实证证据**

简报要求「空库从零 `alembic upgrade head` 零错误」。实测（原样粘贴 stderr 尾部）：

- PostgreSQL：

  ```
  sqlalchemy.exc.ProgrammingError: (sqlalchemy.dialects.postgresql.asyncpg.ProgrammingError) <class 'asyncpg.exceptions.UndefinedTableError'>: relation "example_demo" does not exist
  [SQL: ALTER TABLE example_demo DROP CONSTRAINT fk_example_demo_deleted_id_sys_user]
  ```

- SQLite：

  ```
  sqlalchemy.exc.NoSuchTableError: example_demo
  ```

**根因**：根迁移 `e082c18b2f01` 面向 FastapiAdmin **旧库**——`upgrade()` 除建三张 ops 表外，还对 17 张既有表做 `drop_constraint` 审计列收敛（迁移文件 L113–L196）；这些表没有任何迁移会创建，空库上直接崩。这与 README《迁移约定》#1（「**不要对空库直接执行 `alembic upgrade head`**」）与 DEC-042a（「**M19 的新库与 M20 的容器初始化都走自举路径**」）的既有裁定相印证。修复需改 `backend/app/alembic/versions/`（冻结红线内）→ **留控制器裁定**（选项：修订简报 M19.1 采官方自举路径＝与既有裁定一致；或解冻 app/alembic 让链可从零跑）。附带发现：README L103「会建出三张没有模型对应的 ops 表」的表述不完整——实际是**直接失败**而非建出孤儿表，README 文案修正不在本任务改动面，一并提请。

### §1-B 自举路径终验（README 迁移约定 #1 + DEC-042a 官方空库路径）——**PASS**

空库 `create_all`（当前模型全量 DDL）+ `stamp head`，两库对账（脚本原样输出）：

```
== B 段｜双库自举终验对账 ==
[version] alembic_version: pg=b7c3e9f2a8d1 / sqlite=b7c3e9f2a8d1  ✓ 一致
[tables] sqlite=24 表 / pg=24 表  ✓ 集合一致
[columns] 逐表列集对账（表名 × 两库列数 × 差异）：
  alembic_version                1 /   1 列  ✓
  audit_logs                    11 /  11 列  ✓
  key_records                   12 /  12 列  ✓
  ov_user_profile               10 /  10 列  ✓
  sys_dept                      15 /  15 列  ✓
  sys_dict_data                 16 /  16 列  ✓
  sys_dict_type                 10 /  10 列  ✓
  sys_login_log                 14 /  14 列  ✓
  sys_menu                      31 /  31 列  ✓
  sys_notice                    14 /  14 列  ✓
  sys_notice_read                9 /   9 列  ✓
  sys_operation_log             16 /  16 列  ✓
  sys_param                     12 /  12 列  ✓
  sys_position                  14 /  14 列  ✓
  sys_role                      15 /  15 列  ✓
  sys_role_depts                 2 /   2 列  ✓
  sys_role_menus                 2 /   2 列  ✓
  sys_ticket                    18 /  18 列  ✓
  sys_ticket_comment            11 /  11 列  ✓
  sys_user                      25 /  25 列  ✓
  sys_user_positions             2 /   2 列  ✓
  sys_user_roles                 2 /   2 列  ✓
  sys_version                   17 /  17 列  ✓
  tenants                        8 /   8 列  ✓
== B 段｜双库自举终验对账 总结果: PASS ==
```

五映射表（`sys_user` 25 列 / `tenants` 8 / `ov_user_profile` 10 / `key_records` 12 / `audit_logs` 11）在两库列集一致；对账口径为**列名集合**（类型渲染差异属双方言预期，见 §7-10）。自举路径不含 `dbconsole_connection`/`ops_ssh_host`/`ops_ssh_snippet` 三张无模型孤儿表（DEC-042a 已裁定，24 表口径与 M20 容器初始化一致，见 §7-7）。

## 简报修订裁定（控制器裁定，2026-12-13 评审前小修轮）

针对 §1-A 末尾与 §7-1 提请的 P0 关切（简报 M19.1「空库真 upgrade 零错误」与 README 迁移约定 #1 / DEC-042a 冲突），控制器裁定如下（本节为裁定收口；§1-A 硬崩证据与 §7-1 原文保留供审计，其余章节未动）：

- **裁定：选项 (a) 修订简报 M19.1，采自举路径为正式口径。**
- 理由：① DEC-042a「M19 新库走自举路径」是先于本简报的既有裁定——简报 M19.1「空库真 upgrade 零错误」是控制器未查 README 迁移约定的简报缺陷，责任在简报不在实现；② 根迁移 e082c18b2f01 的 drop_constraint 收敛操作设计上假定从 FA 基线库升级（非空），空库必崩是该链固有语义——真升级路径在「FA v3.4.1 基线库升级」的真实部署场景（M20 部署）才适用；③ 自举终验已 PASS（alembic_version 一致 b7c3e9f2a8d1 + 24 表列集逐表 ✓）——DDL 等价性验证目标已达成；④ 解冻修 app/alembic/ 的风险远大于收益。
- **交付口径**：§1-A 两方言硬崩证据保留（供审计，简报缺陷的实证记录）；**§1-B 自举终验 PASS 即 M19.1 的正式交付形态**；§7-1 关切就此收口。
- **README 更正记录**：`backend/README.md` L103「（会建出没有模型对应的 ops 表）」更正为实际行为——空库直接执行根迁移会因对不存在的表做约束收敛而**直接失败**，并非建出孤儿表；新库一律走自举路径（依据 DEC-042a）。单一表述修正，未动其他段落。残留项：《迁移约定》#1（L137–139）含同一过时表述，按「只改这一处表述」的指令范围未改，建议后续文档轮处理。

## §2 映射表（M19.2，文档先行）

权威映射对账文档：**`backend/scripts/legacy-migration-map.md`**（提交 `f1ef3df`，先于代码）。要点：

| 现网表 | FA 目标 | 关键决策 |
| --- | --- | --- |
| `tenants` | `tenants` | 1:1 整行搬迁，保留 id + setval |
| `dashboard_users` | `sys_user` + `ov_user_profile` | **一拆二**；`role=admin→is_superuser`，`team_admin/user` 由 `ov_role` 逐字拷贝派生（`dashboard_role_of`）；`password_hash`（bcrypt）零重哈希直拷，NULL（LDAP 用户）→ 内存随机哨兵哈希；`is_active→status(0/1)`；`name=username`（b7c3e9f2a8d1） |
| `key_records` | `key_records` | `dashboard_user_id→user_id`（DEC-035 改名）；hint 原样；`uq_key_record_current` 部分唯一索引双侧同定义 |
| `audit_logs` | `audit_logs` | `tenant_id` 无现网对应 → 按 DEC-033 取操作者团队派生回填 |
| `ldap_config` | —（跳过） | D6 裁决不迁，仅计数留痕 |

统一规则：现网仅 `created_at`（naive UTC）→ `created_time` 附 UTC tzinfo、`updated_time` 同值；显式 id 插入 + `pg_get_serial_sequence` setval 重置序列；密文列 `ov_user_key_encrypted` **原样搬运不解密不重加密**。映射歧义 11 条全文见映射文档 §6（本报告 §7 摘录关键项）。

## §3 搬迁 + 三项比对输出（M19.4 合成数据集自证，原样粘贴）

夹具生成：`backend/scripts/make_legacy_fixture_db.py`（seed=20261213 可复现；明文 key 内存随机生成、只进密文列）。夹具库 = 现网 pre-fa-migration schema 逐列还原的 SQLite（五表全字段）。

```
== M19 合成夹具库已生成: …\Temp\m19\fixture_legacy.db（seed=20261213）==
  tenants           22 行
  dashboard_users   26 行
  key_records       24 行
  audit_logs        26 行
  ldap_config        3 行
密文档案行: 18（SHA-256(SECRET_KEY)→Fernet 真实派生形态）；current key 行 18（覆盖 18 用户）
明文 key 只存在于生成过程内存与密文列，未打印/未落盘。
```

四张搬迁表均 ≥20 行 ✓；边界数据覆盖：NULL（口令/密文/团队/last_login/synced_at…）、空串（display_name/remark/note/ip/target_id/detail_json）、Unicode 长文本（>300 字符 remark、>200 字符中文 detail_json）、布尔双值（is_active/seed_used/is_current/must_change_password/seed_used）、时间戳边界（2020-01-01 / 闰日 2024-02-29 / 2035-12-31）、64 长 username；多租户（22 团队，3 个带成员）多用户（26 用户，含平台管理员/团队管理员/LDAP 绑定/未开通/停用/须改密六形态）使 FK 校验有意义。

### §3-1 dry-run（幂等自证：只读不写）

```
== M19 搬迁（dry-run，不写库）==
源库: …\Temp\m19\fixture_legacy.db
目标: postgresql+asyncpg://postgres:***@127.0.0.1:55433/m19_fresh  alembic_version=b7c3e9f2a8d1 (head=b7c3e9f2a8d1)
表映射与行数:
  tenants            22 → tenants            22
  dashboard_users    26 → sys_user           26
                      → ov_user_profile    26（一拆二，FA 新表不保留现网 id）
  key_records        24 → key_records        24（dashboard_user_id→user_id，DEC-035）
  audit_logs         26 → audit_logs         26（tenant_id 按 DEC-033 派生）
  ldap_config        3 → （跳过，D6 裁决不迁；仅计数留痕）
哨兵口令用户（现网 password_hash 为空，本地不可登录）: 3 行
audit_logs.tenant_id 派生成功行: 23/26（其余 NULL：操作者无团队或为空）
插入顺序: tenants → sys_user → ov_user_profile → key_records → audit_logs；显式 id + tenants, sys_user, key_records, audit_logs setval
（dry-run 未写任何数据）
```

### §3-2 真实搬迁（单事务）

```
== M19 搬迁==
源库: …\Temp\m19\fixture_legacy.db
目标: postgresql+asyncpg://postgres:***@127.0.0.1:55433/m19_fresh  alembic_version=b7c3e9f2a8d1 (head=b7c3e9f2a8d1)
表映射与行数:（同上）
写入完成（单事务），目标行数:
  tenants           22
  sys_user          26
  ov_user_profile   26
  key_records       24
  audit_logs        26
[OK] 搬迁完成。建议立即跑 --verify 三项比对。
```

### §3-3 三项比对（--verify）——**PASS**

```
== M19 --verify 三项比对 ==
[1] 行数比对
  tenants           22 == tenants           22  ✓
  dashboard_users   26 == sys_user          26  ✓
  dashboard_users   26 == ov_user_profile   26  ✓
  key_records       24 == key_records       24  ✓
  audit_logs       26 == audit_logs        26  ✓
[2] 外键/约束校验
  PG FK 约束（五表）convalidated=true: 8/8  ✓
  孤儿行 key_records.user_id         0  ✓
  孤儿行 key_records.tenant_id       0  ✓
  孤儿行 key_records.issued_by       0  ✓
  孤儿行 audit_logs.actor_user_id    0  ✓
  孤儿行 audit_logs.tenant_id        0  ✓
  孤儿行 ov_user_profile.user_id     0  ✓
  孤儿行 ov_user_profile.tenant_id   0  ✓
[3] 密文可解比对（解密只在内存，输出不含明文）
  密文行: 18；可解: 18；解密失败: 0  ✓
  明文形态（仅元数据）: sk- 前缀 18/18；长度区间 [55, 55]
== verify 总结果: PASS ==
```

零解密失败（零重加密兼容实证：夹具密文由 SHA-256(SECRET_KEY)→Fernet 派生形态生成，与现网 `app/core/crypto.py` 逐字节一致）；比对输出只报行号/成败/长度区间与 sk- 前缀布尔，**无任何明文 key、无 Fernet 令牌、无口令值**（已 grep 五份输出文件：0 泄漏）。

### §3-4 幂等重搬（--replace）+ verify 复跑——**PASS**

`--replace --verify` 复跑（TRUNCATE 五表 CASCADE → 重搬 → 三项比对）：输出与 §3-3 全同，总结果 PASS（`…\Temp\m19\replace_output.txt`）。dry-run 不写库已由 §3-1 实证（跑完 dry-run 后目标库五表仍为 0 行，随后真实搬迁一次成功）。

### §3-5 搬迁保真抽查（m19_fresh 实测）

```
sys_user 总数: 26
is_superuser=True（现网 role=admin）: 2
status=1（现网 is_active=False）: 4
哨兵口令（现网 password_hash 为空，$2b 开头）: 26   ← 23 条现网 bcrypt + 3 条哨兵，全部 $2b 形态
64 长 username/name 行: 3
profile 总数: 26
profile.ov_role='admin'（team_admin 派生）: 3
must_change_password=True: 3
key_records 总数: 24
audit_logs 总数: 26
audit_logs.tenant_id 非空（DEC-033 派生）: 23
sys_user_id_seq 当前值: (26, True)   ← setval 生效，下次自增 27
tenants_id_seq 当前值: (22, True)
uuid 唯一: 26
```

**口令零重哈希兼容实证**：迁移后 `sys_user` 中 `admin` 行的 `$2b$` 哈希经 FA `PwdUtil.verify_password` 校验——正确口令 `True`、错误口令 `False`（前缀分派存量 bcrypt 路径），与映射文档 §2 决策一致。

## §4 裁定确认（数据源 Ruling）

确认简报 §1 裁定可行且已闭环：真实现网库本机无副本 → 以 tag `pre-fa-migration` 为唯一权威离线还原现网 schema（五表逐列 DDL，含 `ldap_config`），合成数据集完成搬迁逻辑全链自证（生成 → dry-run → 单事务搬迁 → 三项比对 → 幂等重搬 → 保真抽查）；搬迁脚本入口 `--source/--target` 全参数化，真库副本到位后 M20 直接跑（§6）。未发现「现网 schema 无法离线还原」情形，未触发 BLOCKED。

## §5 门禁输出

- ruff（范围纪律：只查改动路径）：`uv run ruff check scripts/` → **All checks passed!**（4 文件 0 告警；未触碰全仓 --fix）
- 全量回归：`PYTHONIOENCODING=utf-8 uv run pytest -q`（backend/，2026-12-13 实测，HEAD `f3e0e5f`）→

  ```
  ........................................................................ [ 93%]
  ..................................ssss.................................. [ 98%]
  ...............                                                          [100%]
  1280 passed, 103 skipped in 281.45s (0:04:41)
  ```

  与 M16 收账基线 **1280 passed, 103 skipped** 完全一致（零新增用例、零回归）；脚本与合成工具不在收集面：无 `test_` 前缀、不在 `tests/`。

## §6 真实库执行指引（M20 用）

入口：`backend/scripts/migrate_legacy_sqlite_to_pg.py`（映射文档 `backend/scripts/legacy-migration-map.md`；DDL 复验 `backend/scripts/verify_fa_ddl_dual.py`）。

**前置条件清单：**

1. 真实现网库 SQLite 副本落本机（只读使用；脚本以 `mode=ro` 打开）。
2. FA PostgreSQL 目标库：建议容器新库（如 `m20_legacy`），先按 **DEC-042a 自举路径**布局 schema——三选一：启动一次应用（`InitializeData.init_db` 自动 create_all + stamp head）；或跑 `uv run python scripts/verify_fa_ddl_dual.py --pg-url <目标库>`（B 段顺带对账）；或搬迁命令加 `--setup-schema`（空库时自动自举）。**不要对空库直接 `alembic upgrade head`**（§1-A 实证硬失败）。
3. 加密口令：FA 侧 `OV_CRYPTO_SECRET` 配置与搬迁验证口令**同为现网旧 `.env` 的 `SECRET_KEY` 原值**（零重加密兼容的关键）；搬迁 `--verify` 用环境变量 `M19_CRYPTO_SECRET` 传入（不落命令行历史/日志）。
4. **username 冲突裁定（搬迁前必做）**：现网 `admin` 与 FA `.env` 权威超管（`FIRST_ADMIN_USERNAME`，默认值可能同为 `admin`）同名时**默认中止零写入**（TRUNCATE 前快照检查，修复轮 1 / I-1 起 true-fail 可达）；确认接受覆盖时加 `--allow-username-clash` 显式放行（警告后继续，同名行随 TRUNCATE 清除并以现网行覆盖）。两种预处置：目标库暂不配置 `FIRST_ADMIN_*`（搬迁后再配，让超管行由现网行承载 + 启动期 `sync_env_admin` 刷新口令）；或将 env 超管改名错开。
5. LDAP 用户预期：现网 `password_hash` 为空的 LDAP 绑定用户迁后本地口令为哨兵（不可登录）、`auth_source/ldap_username/ldap_dn/bound_at` 四列丢弃——恢复登录需 FA 侧重新走绑定/改密流程（FA LDAP 能力不在 M19 范围）。
6. 建议搬迁前对目标库做快照（pg_dump）；搬迁单事务、失败整体回滚，`--replace` 会 TRUNCATE 五表 CASCADE（连带 `sys_user_roles`/`sys_user_positions`/`sys_notice_read` 等派生表，均启动期可再生成）。

**执行序列：**

```bash
cd backend
# 1) 干跑对账（只读不写）
M19_CRYPTO_SECRET=<现网SECRET_KEY原值> uv run python scripts/migrate_legacy_sqlite_to_pg.py \
    --source <现网副本.db> --target postgresql+asyncpg://<user>:<pass>@<host>:<port>/<目标库> --dry-run
# 2) 真实搬迁（目标五表非空则中止；确认后可加 --replace）
M19_CRYPTO_SECRET=<同上> uv run python scripts/migrate_legacy_sqlite_to_pg.py \
    --source <现网副本.db> --target postgresql+asyncpg://.../<目标库>
# 3) 三项比对（行数/外键/密文可解）
M19_CRYPTO_SECRET=<同上> uv run python scripts/migrate_legacy_sqlite_to_pg.py \
    --source <现网副本.db> --target postgresql+asyncpg://.../<目标库> --verify
# 4) 搬迁后启动 FA 应用：完成种子导入、超管同步（sync_env_admin）与 OV 角色对账（M9 sync_fa_roles
#    会把派生角色对齐到 sys_user_roles），前端登录验证 migrated 账号
```

## §7 非阻塞关切（含映射歧义清单）

1. **【P0 关切，需裁定】简报 M19.1「空库真 upgrade 零错误」与 README 迁移约定 #1 / DEC-042a 冲突**：实测两方言硬崩（§1-A），修复需改 `backend/app/alembic/versions/e082c18b2f01`（冻结红线内，不得自行改）。裁定选项：(a) 修订简报，M19.1 采官方自举路径（本报告 §1-B 已完成且 PASS，与 DEC-042a「M19 新库走自举」原裁定一致）；(b) 解冻 app/alembic 修链（如给根迁移的 drop_constraint 加存在性守卫）。另请顺带更正 README L103 文案（「会建出三张 ops 表」→ 实为直接失败）——README 不在本任务改动面。
2. **简报「五表」命名与实际 schema 不符**：pre-fa-migration 实际为 `dashboard_users`（OV 档案内联，无独立 profile 表）+ `tenants`/`key_records`/`audit_logs`（+`ldap_config` 跳过）；简报写作 `sys_user`/`ov_user_profile` 是目标侧名字。「五表纪律」落实为 4 搬迁 + 1 跳过；映射为**一拆二**（映射文档 §6.1）。
3. **LDAP 域迁移缺口（D6 既定）**：四列丢弃 + 哨兵口令 + 重绑定流程未定义（§6.5）——M20 执行前需明确 LDAP 用户恢复路径或接受「迁移后 LDAP 用户暂不可登录」。
4. **audit_logs.tenant_id 派生的悬挂 actor 情形**：现网 SQLite 默认未开 `PRAGMA foreign_keys` 时理论上存在 actor 指向已删用户的行——脚本派生失败置 NULL（保 DEC-033 语义，SET NULL 外键兼容）；M20 dry-run 会打印派生成功行数供核对。
5. **username 冲突裁定**（§6.4）——脚本侧已零写入中止，M20 前需选定处置。
6. **夹具对现网不变式的一处偏离（夹具限定）**：现网 `ldap_config` 整表恒 id=1 单行；夹具造 3 行仅为「跳过表也有数据」，映射文档已注明。
7. **自举路径不含三张无模型孤儿表**（dbconsole_connection/ops_ssh_host/ops_ssh_snippet）——DEC-042a 已裁定为预期行为；§1-B 对账 24 表口径与之自洽，M20 容器初始化不受影响。
8. **created_at 时区按 UTC 解释**是假设（SQLite `CURRENT_TIMESTAMP`=UTC，与现网 `server_default func.now()` 一致）；若现网库曾被非常规工具写入本地时间会有偏差，M20 dry-run 后抽样核对几行即可。
9. **夹具口令兜底值**（`DEFAULT_FIXTURE_SECRET`）入库源码仅供夹具离线复现，明确非生产口令；真库执行必须传现网 `SECRET_KEY` 原值（§6.3）。
10. **DDL 对账口径为列名集合**（information_schema/sqlite_master 对账）：类型渲染差异（JSONB vs JSON、TIMESTAMP tz 等）属双方言预期，未逐列比类型；如需类型级对账可扩展 verify 脚本（非本任务范围）。
11. **映射歧义完整清单**（11 条全文）：见 `backend/scripts/legacy-migration-map.md` §6——本报告 §2 表格为其摘要；其中 ④（LDAP 四列丢弃）、⑤（role→is_superuser 派生）、⑥（audit tenant 派生）、⑧（username 冲突）在本 §7 有对应展开，其余（updated_time 取 created_at、UTC 附时区、gender='2'、uuid 新生成、description NULL、must_change_password 显式值）均为 FA 语义内的安全默认，无业务信息损失。

## 修复轮 1（评审 `task-M19-review.md`：Needs fixes，1 Important + 6 Minor；控制器处方四条全落地）

### 修复清单与处置

| 项 | 处置 | 落点 |
| --- | --- | --- |
| **I-1**（必修）username 冲突检查恒过 | **处方 1**：冲突查询移到 TRUNCATE **之前**（`engine.connect()` 独立连接取 TRUNCATE 前快照，再进写事务）；**处方 2**：默认命中即中止零写入 + 新增 `--allow-username-clash` 显式放行（警告后继续）；**处方 4**：两路径自证（见下） | `migrate_legacy_sqlite_to_pg.py`（migrate() 签名加参、检查前移、argparse 新旗标） |
| I-1 处方 3 | 报告 §6.4 与映射文档 §6-8 承诺措辞同步更正（默认中止 + 开关语义 + 修复说明） | 两文档已改 |
| **M-1** | 夹具 DDL 五列补 NOT NULL（`role`/`is_active`/`must_change_password`/`seed_used`/`is_current`，行号 63/64/70/90/91 与评审一致）——现网模型均为 `Mapped[非 Optional]` → NOT NULL | `make_legacy_fixture_db.py`；本节偏离清单补记 |
| **M-2** | `--setup-schema` 文案改自举路径实际行为（docstring L22 段 + help）；`--verify` 文案改互斥分流实际行为（docstring + help） | `migrate_legacy_sqlite_to_pg.py` |
| **M-3** | §0 行数笔误更正：+1064 → **+1210 行实现 +147 行文档（scripts 净增 1357）** | 本报告 §0 已改 |
| **M-4** | **证据裁定后未升级为 failure**：现网 `extract_user_key`（`services/openviking/payloads.py:24`）对 OV 响应字段（key/api_key/user_key/apiKey）**无前缀假定**，M3 黄金向量亦含 `vk_` 形态（`test_m3_ov_crypto.py` GOLDEN_PLAINTEXT_2）——「一律 sk-」证据不成立，按评审给的第二分支处理：sk- 计数保持观察项不判失败，**verify 输出固定落口径说明行**（失败判据 = 不可解或空明文） | `migrate_legacy_sqlite_to_pg.py` verify 第 3 项 + 本节记录 |
| M-5 / M-6 | 记账不修（凭据入源码两处与夹具 ldap_config 差异均为已声明低风险项） | 无改动 |

### I-1 三态分析修正与自证（两路径真实输出原样）

修复前三态：空库（目标空 → 快照即空集，检查无效但无害）/ 非空无 --replace（在「目标表非空」守卫处先中止，到不了冲突检查）/ **非空有 --replace（唯一危险路径：TRUNCATE 后同事务查询 → 空表 → 恒过 → 超管行被静默清除）**。修复后冲突检查取 TRUNCATE 前快照，三态均可达：空库自然无冲突；非空无 --replace 先被守卫中止；**非空有 --replace 命中冲突 → 默认中止零写入 / `--allow-username-clash` 警告后继续**。

自证场景：`m19_fresh` 重建 + DDL 双验脚本 B 段自举（顺带复验 24 表列集 PASS）→ 插入模拟 `.env` 权威超管行（username=`admin`，bcrypt 口令，is_superuser=true）→ 夹具源库（26 用户，含现网 `admin`）对它搬迁：

**路径 1：默认 `--replace`（无开关）→ 命中冲突中止，零写入断言 PASS**（修复前该命令会静默 TRUNCATE 超管）：

```
[--replace] 将 TRUNCATE tenants, sys_user, ov_user_profile, key_records, audit_logs CASCADE（现有行数 {'sys_user': 1}，.env 权威超管等种子行一并清除；连带 sys_user_roles/sys_user_positions/sys_notice_read 等派生表）
[FAIL] username 冲突（目标库已存在，TRUNCATE 前快照）: ['admin']。默认中止零写入；处置见任务报告 §6.4（改 .env 超管名错开 / 目标库暂不配置 FIRST_ADMIN_*；确认接受覆盖时加 --allow-username-clash）。
零写入断言: 五表行数 {'tenants': 0, 'sys_user': 1, 'ov_user_profile': 0, 'key_records': 0, 'audit_logs': 0}; username=admin 行仍在: 1
零写入断言 PASS（--replace 下冲突即中止，超管行未被 TRUNCATE）
```

（退出码 1；另 captured 默认无 `--replace` 运行在「目标表非空」守卫处中止，`[FAIL] 目标表非空: {'sys_user': 1}`，同样零写入——既有守卫行为不变。）

**路径 2：`--replace --allow-username-clash` → 警告后完成，覆盖语义实证 + verify PASS**：

```
[--replace] 将 TRUNCATE tenants, sys_user, ov_user_profile, key_records, audit_logs CASCADE（现有行数 {'sys_user': 1}，.env 权威超管等种子行一并清除；连带 sys_user_roles/sys_user_positions/sys_notice_read 等派生表）
[WARN] --allow-username-clash：目标库已有同名 username ['admin']，将随 TRUNCATE 清除并以现网行覆盖，继续执行
写入完成（单事务），目标行数:
  tenants           22
  sys_user          26
  ov_user_profile   26
  key_records       24
  audit_logs        26
[OK] 搬迁完成。建议立即跑 --verify 三项比对。
```

```
[3] 密文可解比对（解密只在内存，输出不含明文）
  密文行: 18；可解: 18；解密失败: 0  ✓
  明文形态（仅元数据）: sk- 前缀 18/18；长度区间 [55, 55]
  明文形态口径: sk- 前缀为观察项不判失败（OV 签发 key 无前缀假定，证据见任务报告修复轮 1 / M-4）；失败判据 = 不可解或空明文
== verify 总结果: PASS ==
```

覆盖语义旁证：放行后 `username=admin` 行由现网数据承载（id=1、`is_superuser=True` 来自现网 role=admin、bcrypt 口令；全表 is_superuser 2 行 = 现网两名平台管理员）。

### 全链重跑（修复后代码，场景 A）

空库起点 `--setup-schema` 实跑（自举 + 搬迁一次完成，顺带验证 M-2 新文案）：

```
[schema] 空库自举完成（create_all + stamp head，README 迁移约定 #1）
== M19 搬迁==
源库: C:\Users\Joker\AppData\Local\Temp\m19\fixture_legacy.db
目标: postgresql+asyncpg://postgres:***@127.0.0.1:55433/m19_fresh  alembic_version=b7c3e9f2a8d1 (head=b7c3e9f2a8d1)
表映射与行数:
  tenants            22 → tenants            22
  dashboard_users    26 → sys_user           26
                      → ov_user_profile    26（一拆二，FA 新表不保留现网 id）
  key_records        24 → key_records        24（dashboard_user_id→user_id，DEC-035）
  audit_logs         26 → audit_logs         26（tenant_id 按 DEC-033 派生）
  ldap_config        3 → （跳过，D6 裁决不迁；仅计数留痕）
哨兵口令用户（现网 password_hash 为空，本地不可登录）: 3 行
audit_logs.tenant_id 派生成功行: 23/26（其余 NULL：操作者无团队或为空）
写入完成（单事务），目标行数:
  tenants           22
  sys_user          26
  ov_user_profile   26
  key_records       24
  audit_logs        26
[OK] 搬迁完成。建议立即跑 --verify 三项比对。
```

随后独立 `--verify` → **PASS**（行数五对 ✓ / FK 8/8 convalidated + 7 孤儿 0 ✓ / 密文 18 可解 0 失败 + sk- 18/18 ✓）。DDL 双验脚本 B 段在本轮复跑 **PASS**（24 表列集一致，`…\Temp\m19ix1_ddl_recheck.txt`）。

### §3-4 更正（M-2 连带披露）

原 §3-4 所记 `--replace --verify` 运行在**互斥分流**下实际只执行了 verify（搬迁未重跑）——M-2 指出的 CLI 文案问题暴露了这一不实描述。本轮场景 C 以真实重搬补证：`--replace --allow-username-clash`（目标已持有夹具数据，26 个同名按覆盖语义放行）→ 写入完成 22/26/26/24/26 → 独立 `--verify` **PASS**。§3-4 原文按「其他部分不动」纪律保留，以本节为准。

### 偏离清单补记（M-1）

夹具 DDL 与现网模型的偏离从「仅 ldap_config 三行」扩记为：① `ldap_config` 三行（现网恒 id=1 单行，§7-6 已记）；② 修复轮 1 前五布尔/枚举列（role/is_active/must_change_password/seed_used/is_current）缺 NOT NULL——本轮已补齐，补后夹具 DDL 与现网模型逐列同构；③ `ldap_config.bind_password_enc` 现网 NOT NULL 而夹具可空——同类偏差，跳过表不读列值、按处方范围（5 列）未改，留档。

### 门禁输出（修复轮 1）

- ruff（改动路径限定）：`uv run ruff check scripts/` → **All checks passed!**
- 全量回归：`PYTHONIOENCODING=utf-8 uv run pytest -q`（2026-12-13 实测，修复轮改动后）→

  ```
  1280 passed, 103 skipped in 273.94s (0:04:33)
  ```

  与基线 **1280 passed, 103 skipped** 完全一致（零新增用例、零回归）。

