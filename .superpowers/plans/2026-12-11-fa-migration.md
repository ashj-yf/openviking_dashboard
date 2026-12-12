# FA 迁移批次计划（2026-12-11｜2026-12-12 评审拍板修订）

| 项 | 内容 |
| --- | --- |
| 计划文件 | `.superpowers/plans/2026-12-11-fa-migration.md` |
| 分支 | `feat/fa-migration`（`dc27580` → 基线快照 `1925aac` → BRW 终审修复 `0042093` → 计划看板入库 `285ab02`）。站位已拍板「保留」：两条流共用此分支，M1 tag 打在 `0042093` 上 |
| 方案 | `docs/superpowers/plans/2026-12-11-fastapiadmin-migration.md`（P0–P7 / 计划基线 41.5 人日 / 拍板后有效 40.5 人日；D1–D7 与 C1–C4 全部定稿） |
| 拍板状态 | **✅ 已拍板（2026-12-12）**：D1 执行全量迁移；D2 一步切 PostgreSQL（开发双兼容 SQLite）；D3 沿用 5 容器；D4 Compose 内 OV/FA 共用 Redis（独立 DB + 前缀隔离）；D5 `sys_user + ov_user_profile`；D6 首期不迁 LDAP；D7 全保留（除 LDAP 外 12 页）；C1 统一 FA `/ov_*` 路径；C2 统一 FA `ResponseSchema` 信封；C3/C4 安全与加密全加固 |
| 基线快照 | `upstream/fastapiadmin-v3.4.1/`（tag `v3.4.1` → annotated `9c98b14` → commit `27569a9`；tarball sha256 `4b410c43…59766`） |
| 执行流 | SDD：每任务独立 subagent 实现 → 独立评审 → 台账留痕 → 全分支终审 |
| 模型 | 架构拆解与终审用当前主力模型；机械搬运（M4/M7）可用低配 |
| 停机条件 | 仅不可逆破坏性操作 / 安全敏感 / 分支推送发布 / 计划级缺陷 |

## 已实证前提（就地源码核验闭环，不再重复验证）

- **多租户：无**。`upstream/…/backend/app/` 检索 `tenant` 命中 0 处；全仓 17 处全在 `backend/templates/**/*.jinja2` 的字段排除列表里 → 三档身份映射必须自建，P3 不减人日（方案 R3 成立）。
- **插件机制：目录约定扫描**。`backend/app/core/discover.py:59-64`：从 `app.plugin` 起扫描顶级目录名以 `module_` 开头的包，定位其中 `controller.py` 动态 import，并自动拼接 `/{suffix}` 路由前缀；`plugin.toml` 仅为文档元数据，不参与运行时 → 上游所称 `BasePlugin`/`PluginManager` 在本版本不存在。
- **字典缓存：确定无 TTL**。`modules/system/dict/service.py` 第 122/177/329/397 行均 `expire=None`；`core/redis_crud.py:126` 的 `set()` 默认不带 `ex`（方案 R6 由推断转确定）。
- **`data_scope` 数据权限：不可用作团队隔离**。`app/core/permission.py:39-60` 仅含 `SELF(1)` / `DEPT_AND_CHILD(2)` / `ALL(3)`，强绑定 `created_id` 与 `created_by.dept_id`，与 `tenant_id` 租户语义不兼容（平台 `admin` 建的团队成员其 `created_id` 不属于 `team_admin`）→ 团队隔离必须在插件 CRUD/Service 层显式按 `tenant_id` 单点注入。
- **上游基座实测隐患**：`app/__init__.py:129` 存在 `app.frontend()` 无效方法调用 Bug；`app/__init__.py:24,33` 与 `api/v1/routers.py` 硬耦合 `ai/generator/ops/task`；`docker-compose.yaml:124` 默认 `DEMO_ENABLE=true` 且 `ALLOWED_HOSTS` 硬编码 `service.fastapiadmin.com`；`OperationLogRoute._SENSITIVE_KEYS` 遗漏 `key`/`bind_password`；`CryptoUtil._legacy_key` 仅作用于 `SECRET_KEY` 不作用于 `DATA_ENCRYPTION_KEY`。
- **版本锚定**：v3.4.1 发行包，`.git` 已含 36MB 快照（+20MB 压缩），不随上游更新。

## 契约红线（按 2026-12-12 裁决 C1–C4 修订，任何任务不得违反）

1. **路径规范（C1 裁决）**：放宽旧路径不改名约束，统一采用 FA `/api/v1/ov_*` 插件路径规范（遵循 `discover.py` 自动前缀）；原 44 路径 / 49 操作除 D6 裁决首期不迁的 LDAP 端点外，业务能力只增不减；M1 产出「旧 44×49 → 新 `/ov_*` 路径与操作」逐条映射对账表，后续由 `contract/openapi.json` 快照与 `contract-check` 锁定。
2. **响应信封与错误映射（C2 裁决）**：业务接口一律走 FA `ResponseSchema[T]`（`SuccessResponse`）信封；`OpenVikingError` 统一映射入 `ErrorResponse(msg=exc.message, status_code=exc.status_code, data={"ov_status": exc.status_code})`；`content/download` 走 `StreamResponse` 豁免；M18 同步升级 `contract-check.mjs` 支持信封解包与新路径断言。
3. **数据面与代理红线**：`uri` 必须匹配 `^viking://`（否则 422）；`search/*` 请求体 `extra="forbid"`、`find/grep/glob` 参数白名单透传；`content/read` 单次响应 > 1MB 返回 413；`content/download` 升级为 `client.stream()` 真流式不落盘。
4. **代看权限与审计**：`?as_user_id=` 代看：admin 任意 / team_admin 本团队 / user 仅本人，越权 403；代看审计 `browse.impersonate` **仅**在代看他人且 OV 调用成功时写入。
5. **健康探活**：`/healthz` 保留根路径，恒返回 `{status,db,openviking,version}`（DB `SELECT 1` + OV `/api/v1/debug/health` + OV 根 `/health` 取版本），Nginx 必须显式透传 `/healthz`。
6. **存量密文零重加密（C4 裁决）**：新增独立配置 `OV_CRYPTO_SECRET` 承接现网原 `SECRET_KEY`（保持原 `SHA-256` 派生或显式注入 `CryptoUtil` 解密环），与 FA JWT `SECRET_KEY` 和 `DATA_ENCRYPTION_KEY`（HKDF）彻底隔离，确保存量 `ov_user_key_encrypted` 零重加密可解。
7. **审计脱敏与禁落库（C3 裁决）**：扩展 `OperationLogRoute._SENSITIVE_KEYS`，必含 `key`、`ov_user_key`、`bind_password`、`admin_password`、`bind_token`；`credentials`（reveal/copy/regenerate）与 `browse/search/*` 禁止响应体落入 `sys_operation_log`。

## 关键设计决定（2026-12-12 拍板定稿，随任务落地复核）

1. **插件目录与 ORM 文件命名硬约束（C1 + C3/C4）**：定制一律落 `app/plugin/module_ov_<域>/`，路由在 `controller.py`（目录名须带 `module_` 前缀，否则 `discover.py` 静默忽略）；**所有插件 ORM 模型必须继承 `app.core.base_model.MappedBase` 且文件严格命名为 `model.py` 或 `models.py`**（否则 `ImportUtil.find_models` 漏扫导致 Alembic 缺表/缺列）。
2. **`app/modules/` 零改动**：FA 主业务模块一行不改，全部定制隔离在 `app/plugin/` 与 `app/core/` 桥接面，控制上游 churn 风险（R1）。M2 裁剪不引入的 `modules/ai/`、`modules/generator/`、`modules/ops/`、`modules/task/` 时，同步清理 `app/__init__.py`（含修复 `app.frontend()` Bug）、`api/v1/routers.py`、`scripts/initialize.py` 与 `pyproject.toml` 无关重型 SDK。
3. **数据库：生产切 PostgreSQL + 开发全程双兼容 SQLite & PostgreSQL（D2 + 附加意见 #1）**：
   - 生产与 Compose 一步切换 **PostgreSQL**（`asyncpg` + `psycopg[binary]`）；
   - 设计开发期**强制同时兼容 SQLite 与 PostgreSQL**：本地快速单测默认走 SQLite，关键迁移与集成门禁须跑通 `TEST_DB_TYPE=postgres` 双库验证；
   - ORM 与 Alembic 铁律：禁止单方言专属语法；`KeyRecord` 部分唯一索引必须同时声明 `sqlite_where=sql_text("is_current")` 与 `postgresql_where=sql_text("is_current")`；Alembic 保持 `render_as_batch=True`（兼容 SQLite 改表且对 PG 无害）；时间字段统一 UTC aware，布尔与枚举值跨方言一致。
4. **Redis：Compose 内 OV 与 FA 共用同一实例，逻辑强隔离（D4 + 附加意见 #2）**：
   - Compose 内只起一套 Redis 服务，同时承接 OpenViking 与 FastapiAdmin；
   - **必须落实三层隔离与防互相拖垮保护**：① **DB 编号隔离**（环境变量可配，默认约定 OV 使用 `DB 0`、FA 使用 `REDIS_DB_NAME=1`）；② **键前缀隔离**（OV 配置显式 `storage.key_prefix`，FA 仅操作本 DB 内带前缀 key，严禁跨库 `FLUSHALL`）；③ **淘汰策略与容量红线**：`redis.conf` 显式设 `maxmemory` 与 `maxmemory-policy volatile-lru` 或 `noeviction`，**严禁 `allkeys-*`**（避免驱逐 OV PathLock/鉴权态或 FA 在线会话）；监控 `INFO keyspace` 中 `db0`/`db1` 的 `keys` 与 `expires` 差值（防 R6 字典无 TTL 缓存撑爆内存拖垮 OV）；配置接口保留随时拆分为双 Redis 实例的扩展口。
5. **用户表与认证整合（D5 裁决）**：采用 **`sys_user` 主表 + 1:1 `ov_user_profile` 扩展表**（`user_id FK → sys_user.id, UNIQUE`）：
   - 登录、Redis Session、在线用户、三角色映射到 `sys_role` + 19 个 `ov:*` 权限点（首期剔除 LDAP 权限点）与动态菜单全部原生复用 `sys_user`；
   - OV 领域属性（`tenant_id`, `ov_user_id`, `ov_role`, `ov_user_key_encrypted`, `key_synced_at`, `must_change_password`）存于 `ov_user_profile`；
   - `core` 桥接依赖包装 `get_current_user` / `AuthPermission`，补齐现网 **`must_change_password` 初始改密强制门禁**与 **`.env` 权威超管启动同步及 UI 禁改守卫**；
   - 团队级数据范围在插件 CRUD/Service 层显式按 `tenant_id` 单点注入，**不使用 FA `Permission.data_scope`**。
6. **LDAP 认证首期不迁（D6 裁决）**：首期仅保留本地认证，跳过 M8、前端 LDAP 配置页及登录绑定弹窗；老库 `ldap_config` 归档不动；未来恢复时作为独立插件 `module_ov_ldap` 增量接入，不改核心表。
7. **前端范围（D7 + D6 联动）**：保留全部能力（除 D6 跳过 LDAP 外共 **12 页**）：系统用户/角色/菜单/字典/在线用户/操作日志直接复用 FA 内置页（裁剪无关菜单），重做登录壳 + 业务域页（总览、团队列表/详情、OV 用户、我的凭证、Skills、Search、Resources、Sessions）。
8. **部署形态（D3 裁决）**：沿用 FA 完整 **5 容器形态**（Nginx + Backend + PostgreSQL + 共用 Redis + 持久化卷），以 PostgreSQL 替换 FA 默认 MySQL；重写 `nginx.conf` 透传 `/healthz`；显式设置 `DEMO_ENABLE=false`、`ALLOWED_HOSTS`、`FORWARDED_ALLOW_IPS` 与 `CORS`。
9. **审计双层（C3 裁决）**：非敏感写操作由扩展脱敏后的 `OperationLogRoute` 自动落 `sys_operation_log`；**3 类语义动作显式双写**（代看 `browse.impersonate`、密钥 `reveal`、密钥 `copy`），敏感揭露与 `browse/search/*` 禁记响应体。
10. **`upstream/` 只读**：任何任务不得修改 `upstream/` 内文件；比对时只读访问。

## 任务 DAG

| # | 任务 | 依赖 | 交付 | 人日 |
| --- | --- | --- | --- | --- |
| M1 | 基线锚点与契约对账：在 `0042093` 上打 `pre-fa-migration` tag（主仓 + docs）、实跑双端门禁基线、锁 v3.4.1、产出「旧 44×49 → 新 `/ov_*` 路径 + 信封格式」`P/R/N` 对账表（标注 D6 LDAP 4 端点首期跳过） | — | tag、基线实数、对账表 | 1.5 |
| M2 | 骨架落盘与配置平移：FA `backend/` 落盘，裁剪 `ai/generator/ops/task` 启动钩子与无关 SDK，修 `app.frontend()` Bug，合并 `pyproject.toml`（含 `asyncpg`/`psycopg`/`aiosqlite`/`bcrypt`），配置支持 PG/SQLite 双兼容、共用 Redis DB 隔离与 `OV_CRYPTO_SECRET` | M1 | `backend/` 骨架、env 模板 | 1.5 |
| M3 | core 桥接与 Alembic 初始化：`AuthSchema` 扩展（`must_change_password` 门禁 + env 超管守卫）、`SuccessResponse`/`ErrorResponse`（`OpenVikingError` 透传 `ov_status`）、`OperationLogRoute` 扩展脱敏（C3）、`OV_CRYPTO_SECRET` 解密环（C4）、PG/SQLite 双兼容首条 Alembic revision | M2 | `app/core/` 桥接、`alembic/` | 1.0 |
| M4 | OV 插件移植：`module_ov_openviking/` 落 client/admin/data/system/payloads + 4 个测试文件与 fixtures（顺手修复 `OVClient` `AsyncClient` 连接池复用） | M3 | `plugin/module_ov_openviking/` | 1.5 |
| M5 | tenant 插件：`module_ov_tenant/`（`model.py` 继承 `MappedBase` + 双库兼容），团队=OV account CRUD、创建同步初始 team_admin、删除守卫、sync | M3 | `module_ov_tenant/` | 1.0 |
| M6 | user 插件：`module_ov_user/`（`sys_user` 主表 + `ov_user_profile` 1:1 扩展表 + `KeyRecord` 双库部分唯一索引），本地两段式开通、provision、角色、重签、重置密码、启停、销户、sync、显式 `tenant_id` 隔离 | M5 | `module_ov_user/` | 1.0 |
| M7 | credential 插件：`module_ov_credential/`，Fernet 留存（`OV_CRYPTO_SECRET`）、reveal/copy/regenerate 三动作显式审计且禁响应体落 `OperationLogRoute` | M6 | `module_ov_credential/` | 0.5 |
| ~~M8~~ | ~~ldap 插件~~（**D6 裁决首期跳过**，仅保留本地认证；后续独立插件增量恢复） | — | ⏭️ 跳过 | ~~1.0~~ (0) |
| M9 | 权限点挂载与三角色矩阵：`ov:*` 权限点（不含 LDAP）挂 `AuthPermission` 与三档种子角色、显式 `tenant_id` 越权用例、初始改密门禁与 env 超管守卫用例 | M4,M6,M7 | 权限矩阵、用例 | 0.5 |
| M10 | browse 插件：`module_ov_browse/` 15 条 path + 视角解析 + 代看审计 + 红线校验（`content/download` 升级 `client.stream()` 真流式，`search/*` 禁响应体落操作日志） | M4,M6,M9 | `module_ov_browse/` | 0.5 |
| M11 | overview 与 healthz：`module_ov_overview/` `summary`/`observer`/`observer/{component}` 七组件并发降级 + 根路径 `/healthz` 重建 | M4,M9 | `module_ov_overview/` | 0.5 |
| M12 | 前端基座复用页 + 登录壳：用户/角色/菜单/字典/在线用户/操作日志六页按权限点裁剪挂载，登录页与改密页替换（不含 LDAP 绑定弹窗） | M3,契约冻结 | `frontend/web/src/views/` | 2.0 |
| M13 | 前端核心域页：租户列表/详情、OV 用户管理 6 动作、我的凭证 + CLI 指引（D6 首期不含 LDAP 配置页） | M12 | 各页 + 请求层 | 5.0 |
| M14 | 前端数据看板页：总览（KPI/健康/observer 七卡/ECharts）、Skills、检索三模、资源双栏树、会话时间线 | M13 | 各页 + 请求层 | 6.0 |
| M15 | 前端收口与契约生成：权限门禁/菜单/错误页/`AsUserBar`/个人空间 Tag、`api.generated.ts` 重生成（对接 FA 信封与 `/ov_*` 路径） | M14 | 全局件、生成物 | 2.0 |
| M16 | 后端测试 fixture 重建：异步 DB session（支持默认 SQLite + `TEST_DB_TYPE=postgres` 双库回归）、`AuthSchema` + FakeRedis 登录态、三角色矩阵、OV `_test_transport` 接线、脱敏与密文专项回归 | M10,M11 | `backend/tests/` | 3.0 |
| M17 | 前端测试重写：Vitest + Vue Test Utils + MSW，覆盖 12 页核心交互与权限门禁断言（剔除 LDAP 页对应用例） | M13,M14,M15 | 前端测试 | 6.0 |
| M18 | 契约快照与 contract-check 适配：快照对齐 FA OpenAPI（`/ov_*` + `ResponseSchema` 信封），三方断言与登录→`/me` smoke 适配 | M9,M10,M11 | 快照、脚本 | 1.0 |
| M19 | 数据迁移与双库双跑比对：Alembic DDL（SQLite & PostgreSQL 双验）+ 现网 SQLite → PostgreSQL 搬迁脚本（映射到 `sys_user` + `ov_user_profile` + `tenants` + `key_records` + `audit_logs`，跳过 `ldap_config`）+ 行数/外键/`OV_CRYPTO_SECRET` 密文可解三项比对 | M16,M17,M18 | 迁移脚本、双库比对报告 | 3.0 |
| M20 | 部署改造与真机验收：5 容器 Compose（Nginx + Backend + PostgreSQL + OV/FA 共用 Redis + 卷）、`/healthz` 透传、`DEMO_ENABLE=false`、OV/FA 共用 Redis 隔离验证、真机只读验收（临时租户 `ztdashbrw-` 严格自清理）、文档回写 | M19 | compose、nginx、验收记录 | 3.0 |

**人日口径**：原计划基线 **41.5 人日**；D6 跳过 M8（-1.0d）后有效计划 **40.5 人日**（D2 PG 双库兼容与 D4 共享 Redis 验证工作量在 M2/M3/M16/M19/M20 内部吸收；M13 不含 LDAP 配置页的余量优先覆盖前端信封与 `/ov_*` 适配）。

## 阶段映射（方案 P0–P7）

| 阶段 | 任务 | 有效人日 | 出口判据 |
| --- | --- | --- | --- |
| P0 基线与锚点 | M1 | 1.5 | tag 可见、旧→新 `/ov_*` + 信封对账表逐条定稿 |
| P1 基座骨架 | M2、M3 | 2.5 | `uv run main.py run` 可起（SQLite & PG 双通），`ruff` 零告警，C3/C4 单测通过 |
| P2 OV 对接层 | M4 | 1.5 | OV 契约用例全绿（含包络剥壳锁死用例与连接池复用） |
| P3 领域插件 | M5–M7、M9（M8 跳过） | 3.0 | 三角色权限矩阵、显式 `tenant_id` 隔离、改密门禁与 env 超管守卫全绿 |
| P4 看板后端 | M10、M11 | 1.0 | 全部有效操作出现在 FA OpenAPI 且信封 schema 一致、真流式下载与敏感禁落库验证通过 |
| P5 前端重写 | M12–M15 | 15.0 | 12 页逐页 parity checklist 全项打钩 |
| P6 测试重建 | M16–M18 | 10.0 | 后端 SQLite 全绿 + PG 专项门禁全绿、前端测试与 `contract-check` 三方断言全绿 |
| P7 数据与部署 | M19、M20 | 6.0 | 5 容器 healthy（PG + 共享 Redis）、SQLite→PG 密文可解比对 100%、真机零残留 |

## 全局约束（每个任务隐含遵守）

- 后端：`uv run pytest -q` 与 `uv run pytest -W error -q` 双跑全绿（关键迁移与模型变更补跑 `TEST_DB_TYPE=postgres`）；`ruff check app/` 零告警。
- 前端：`pnpm test`（或 `npm test`）全绿、`vue-tsc --noEmit` 零错、`build` 零错。
- 契约：`contract-check` 三方断言通过；`api.generated.ts` 只能由快照生成，禁止手改。
- 数据库：任何模型、索引与 Alembic 迁移均须同时兼容 **SQLite 与 PostgreSQL**。
- 不改 `upstream/`、不改 `app/modules/`；定制只在 `app/plugin/` 与 `app/core/` 桥接面。
- 不引入 FA 的 `modules/ai/`、`modules/generator/`、`frontend/app/`（UniApp）。
- 提交规范：Conventional Commits 中文主题，每任务至少一 commit。
- UI 文案中文，错误文案与 `docs/Features/*` 一致。

## Review Focus（最易咬人的八类）

1. **插件与模型命名**：目录不带 `module_` 前缀 → `discover.py` 静默 404；ORM 文件不叫 `model.py`/`models.py` 或不继承 `MappedBase` → `ImportUtil.find_models` 静默漏检导致 Alembic 缺表。
2. **PG / SQLite 双库漂移**：`KeyRecord` 部分唯一索引漏写 `postgresql_where`、SQLite 隐式类型宽容掩盖 PG 严格类型报错（如时区 aware/naive、Boolean 与 Integer 混比）。
3. **越权三档身份**：`team_admin` 跨团队取到 200（误用 FA `Permission.data_scope` 或 `tenant_id` 过滤散落在 controller 而非 CRUD/Service 单点）。
4. **敏感信息明文落库（C3）**：`OperationLogRoute` 漏脱敏 `key`/`bind_password`/`admin_password`，或把 `credentials/reveal`、`browse/search/*` 响应体写入 `sys_operation_log`。
5. **密文与密钥隔离（C4）**：把现网原 `SECRET_KEY` 误填入 FA `DATA_ENCRYPTION_KEY`（只走 HKDF 不走 SHA-256）导致存量 `ov_user_key_encrypted` 全不可解。
6. **共用 Redis 互相拖垮（D4 + A2）**：OV 与 FA 未做好 DB 编号隔离 / 前缀隔离，或 Redis 配了 `allkeys-*` 淘汰策略，或 FA 无 TTL 字典缓存撑爆内存把 OV 鉴权打成 `503`。
7. **契约与信封一致性（C1/C2）**：`OpenVikingError` 未按约透传 `ov_status`、`/healthz` 被信封包变形或未在 Nginx 放行、`content/download` 误经 JSON 序列化。
8. **前端 parity**：资源树懒加载 + 根层隐藏 `viking://user/`、代看切换后详情未透传 `as_user_id`（BRW 已踩过的坑，勿重犯）。

## 范围外（明确不做）

- FA 多租户基座能力（已证不存在，自建在 M5/M6）。
- LDAP 认证迁移（D6 裁决首期不迁；未来按独立插件 `module_ov_ldap` 增补）。
- 字典/配置缓存 TTL 治理（独立约 1 人日，另批，见方案 R6；共用 Redis 期先靠内存监控与容量兜底）。
- OV 真机抓包与契约再对齐（独立批次）。
- 移动端（UniApp）、AI 代码生成、工作流引擎。

## 台账

`.superpowers/sdd/2026-12-11-fa-migration/dashboard.md`（迁移进度看板，逐任务更新）
