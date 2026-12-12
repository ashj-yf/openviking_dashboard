# FA 迁移批次计划（2026-12-11）

| 项 | 内容 |
| --- | --- |
| 计划文件 | `.superpowers/plans/2026-12-11-fa-migration.md` |
| 分支 | `feat/fa-migration`（`dc27580` → 基线快照 `1925aac` → BRW 终审修复 `0042093`＝当前 HEAD，未推送）。站位已拍板「保留」：两条流共用此分支，tag 打在 `0042093` 上 |
| 方案 | `docs/superpowers/plans/2026-12-11-fastapiadmin-migration.md`（P0–P7 / 41.5 人日 / D1–D7 决策点） |
| 基线快照 | `upstream/fastapiadmin-v3.4.1/`（tag `v3.4.1` → annotated `9c98b14` → commit `27569a9`；tarball sha256 `4b410c43…59766`） |
| 执行流 | SDD：每任务独立 subagent 实现 → 独立评审 → 台账留痕 → 全分支终审 |
| 模型 | 架构拆解与终审用当前主力模型；机械搬运（M4/M7/M8）可用低配 |
| 停机条件 | 仅不可逆破坏性操作 / 安全敏感 / 分支推送发布 / 计划级缺陷 |

## 已实证前提（本轮就地核验，不再重复验证）

- **多租户：无**。`upstream/…/backend/app/` 检索 `tenant` 命中 0 处；全仓 17 处全在 `backend/templates/**/*.jinja2` 的字段排除列表里 → 三档身份映射必须自建，P3 不减人日（方案 R3 成立）。
- **插件机制：目录约定扫描**。`backend/app/core/discover.py`：从 `app.plugin` 起扫描顶级目录名以 `module_` 开头的包，定位其中 `controller.py` 动态 import；`plugin.toml` 仅为文档元数据，不参与运行时 → 上游所称 `BasePlugin`/`PluginManager` 在本版本不存在。
- **字典缓存：确定无 TTL**。`modules/system/dict/service.py` 第 122/177/329/397 行均 `expire=None`；`core/redis_crud.py:126` 的 `set()` 默认不带 `ex`（方案 R6 由推断转确定）。
- **版本锚定**：v3.4.1 发行包，`.git` 已含 36MB 快照（+20MB 压缩），不随上游更新。

## 契约红线（任何任务不得变更）

1. **44 路径 · 49 操作**：只增不改名、不改状态码；由 `contract/openapi.json` 快照与 `contract-check` 三方锁定。
2. `uri` 必须匹配 `^viking://`，否则 422。
3. `search/*` 请求体 `extra="forbid"`；`find/grep/glob` 参数白名单透传。
4. `content/read` 单次响应 > 1MB 返回 413；`content/download` 走流式不落盘。
5. `?as_user_id=` 代看：admin 任意 / team_admin 本团队 / user 仅本人，越权 403；代看审计 `browse.impersonate` **仅**在代看他人且 OV 调用成功时写入。
6. `/healthz` 恒为 `{status,db,openviking,version}` 形状（DB `SELECT 1` + OV `/health` + OV root `/health` 取版本）。
7. `FERNET_KEY` 原值保留 → `key_records` / `ldap_configs` 密文直搬，不得重加密（否则额外 +1 人日）。

## 关键设计决定（预扫描裁定，随任务落地复核）

1. **插件目录命名硬约束**：定制一律落 `app/plugin/module_ov_<域>/`，子域内含 `controller.py`。**目录名不带 `module_` 前缀 → `discover.py` 不发现 → 路由静默 404**（M4 首要复核项）。
2. **`app/modules/` 零改动**：FA 主模块一行不改，全部定制隔离在 `app/plugin/` 与 `app/core/` 的最小桥接面。目的：上游升级时可直接 diff 主模块，把 churn 风险（R1）压到可管理范围。
3. **数据库**：SQLite 起步（`DATABASE_URL=sqlite+aiosqlite:///…`，方案 D2 默认），结构由 Alembic 管理；切 PG 为独立后续项。
4. **Redis**：独立实例（方案 D4），`maxmemory-policy` 显式设置，**禁止 `allkeys-*`**；监控 `INFO keyspace` 的 `keys` 与 `expires` 差值。
5. **用户表独立**：`module_ov_user` 自带模型（方案 D5），不并入 FA `sys_user`——我方 `ov_user_id` / `ov_user_key_encrypted` / `auth_source` / `ldap_dn` 与 FA 用户模型耦合度低。
6. **审计双层**：通用 HTTP 动作由 `OperationLogRoute` 自动落；**仅 4 类语义动作显式 `audit()` 双写**（代看、密钥 reveal、密钥 copy、LDAP 绑定/解绑）。31 处显式调用按此收敛，清单在 M9 brief 中固化。
7. **`upstream/` 只读**：任何任务不得修改 `upstream/` 内文件；需要比对时以只读方式读取。
8. **响应封装统一**：业务接口一律走 FA 的 `SuccessResponse`；错误沿用既有全局 handler + `OpenVikingError` 冒泡模式，`ov_status` 透传语义不变。

## 任务 DAG

| # | 任务 | 依赖 | 交付 | 人日 |
| --- | --- | --- | --- | --- |
| M1 | 基线锚点与契约对账：在 `0042093`（当前 HEAD）上打 `pre-fa-migration` tag（主仓 + docs）、锁 v3.4.1、产出 44×49 逐条 `P/R/N` 对账表 | — | tag、对账表 | 1.5 |
| M2 | 骨架落盘与配置平移：FA `backend/` 为基线，合并 `pyproject.toml`，`.env` 平移（OV/JWT/FERNET/DATABASE_URL/REDIS_URL） | M1 | `backend/` 骨架、env | 1.5 |
| M3 | core 桥接与 Alembic 初始化：`AuthSchema`/`SuccessResponse`/`OperationLogRoute`/`crypto` 桥接，首条 revision | M2 | `app/core/` 桥接、`alembic/` | 1.0 |
| M4 | OV 插件移植：`module_ov_openviking/` 落 client/admin/data/system/payloads + 4 个测试文件与 fixtures | M3 | `plugin/module_ov_openviking/` | 1.5 |
| M5 | tenant 插件：团队=OV account CRUD、创建同步初始 team_admin、删除守卫、sync | M3 | `module_ov_tenant/` | 1.0 |
| M6 | user 插件：两段式开通、provision、角色、重签、重置密码、启停、销户、sync | M5 | `module_ov_user/` | 1.0 |
| M7 | credential 插件：Fernet 留存、reveal/copy/regenerate 三动作与审计 | M6 | `module_ov_credential/` | 0.5 |
| M8 | ldap 插件：`ldap_service` 293 行搬运、绑定迁移、JIT 建档、配置页接口、bind_token | M3 | `module_ov_ldap/` | 1.0 |
| M9 | 权限点挂载与三角色矩阵：19 个 `ov:*` 权限点挂 `AuthPermission`，越权用例 | M4,M6,M7,M8 | 权限矩阵、用例 | 0.5 |
| M10 | browse 插件：15 条 path + 视角解析 + 代看审计 + 红线校验 | M4,M6,M9 | `module_ov_browse/` | 0.5 |
| M11 | overview 与 healthz：`summary`/`observer`/`observer/{component}` 七组件并发降级、`/healthz` 重建 | M4,M9 | `module_ov_overview/` | 0.5 |
| M12 | 前端基座复用页 + 登录壳：用户/角色/菜单/字典/在线用户/操作日志六页按权限点裁剪挂载，登录页替换 + LDAP 绑定弹窗 | M3,契约冻结 | `frontend/web/src/views/` | 2.0 |
| M13 | 前端核心域页：租户列表/详情、用户管理 6 动作、我的凭证 + CLI 指引、LDAP 配置 | M12 | 各页 + 请求层 | 5.0 |
| M14 | 前端数据看板页：总览（KPI/健康/observer 七卡/ECharts）、Skills、检索三模、资源双栏树、会话时间线 | M13 | 各页 + 请求层 | 6.0 |
| M15 | 前端收口与契约生成：权限门禁/菜单/错误页/`AsUserBar`/个人空间 Tag、`api.generated.ts` 重生成 | M14 | 全局件、生成物 | 2.0 |
| M16 | 后端测试 fixture 重建：异步 DB session、`AuthSchema` 登录态、三角色矩阵、OV `_test_transport` 接线 | M10,M11 | `backend/tests/` | 3.0 |
| M17 | 前端测试重写：221 例 → Vitest + Vue Test Utils + MSW，页面级用例与现网同名同断言 | M13,M14,M15 | 前端测试 | 6.0 |
| M18 | 契约快照与 contract-check 适配：快照对齐 FA OpenAPI 输出格式，三方断言 | M9,M10,M11 | 快照、脚本 | 1.0 |
| M19 | 数据迁移与双跑比对：Alembic DDL + 搬迁脚本 + 行数/外键/密文可解三项比对 | M16,M17,M18 | 迁移脚本、比对报告 | 3.0 |
| M20 | 部署改造与真机验收：5 容器 compose、卷与健康检查、真机只读验收（临时租户 `ztdashbrw-` 严格自清理）、文档回写 | M19 | compose、验收记录 | 3.0 |

**合计 41.5 人日**，与方案 §3 一致。

## 阶段映射（方案 P0–P7）

| 阶段 | 任务 | 人日 | 出口判据 |
| --- | --- | --- | --- |
| P0 基线与锚点 | M1 | 1.5 | tag 可见、对账表每行有 `P/R/N` |
| P1 基座骨架 | M2、M3 | 2.5 | `uv run main.py run` 可起，`ruff` 零告警 |
| P2 OV 对接层 | M4 | 1.5 | OV 契约用例全绿（含包络剥壳锁死用例） |
| P3 领域插件 | M5–M9 | 4.0 | 三角色权限矩阵用例逐个证明 |
| P4 看板后端 | M10、M11 | 1.0 | 49 操作全部出现在 FA OpenAPI 且 schema 一致 |
| P5 前端重写 | M12–M15 | 15.0 | 逐页 parity checklist 全项打钩 |
| P6 测试重建 | M16–M18 | 10.0 | 后端 ≥300 例、前端 ≥221 例双门禁全绿 |
| P7 数据与部署 | M19、M20 | 6.0 | 5 容器 healthy、真机零残留 |

## 全局约束（每个任务隐含遵守）

- 后端：`uv run pytest -q` 与 `uv run pytest -W error -q` 双跑全绿；`ruff check app/` 零告警。
- 前端：`npm test` 全绿、`npx tsc -b` 零错、`npm run build` 零错。
- 契约：`contract-check` 三方断言通过；`api.generated.ts` 只能由快照生成，禁止手改。
- 不改 `upstream/`、不改 `app/modules/`；定制只在 `app/plugin/` 与 `app/core/` 桥接面。
- 不引入 FA 的 `modules/ai/`、`modules/generator/`、`frontend/app/`（UniApp）。
- 提交规范：Conventional Commits 中文主题，每任务至少一 commit。
- UI 文案中文，错误文案与 `docs/Features/*` 一致。

## Review Focus（最易咬人的六类）

1. **插件目录命名**：不带 `module_` 前缀 → `discover.py` 静默不注册 → 全路由 404 且无报错。M4 首验项。
2. **Alembic 与模型漂移**：`alembic revision --autogenerate` 漏检我方模型变更 → 生产建表缺列。
3. **越权三档身份**：`team_admin` 跨团队取到 200（数据范围未在 `crud` 单点注入，散落在 controller）。
4. **契约漂移**：`response_model` 改字段名、状态码从 422 变 400，`contract-check` 未覆盖的边角。
5. **密文与密钥**：`FERNET_KEY` 被重新生成 → 存量 user key 全不可解；审计 detail 泄漏明文 key。
6. **前端 parity**：资源树懒加载 + 根层隐藏 `viking://user/`、代看切换后详情未透传 `as_user_id`（BRW 已踩过的坑，勿重犯）。

## 范围外（明确不做）

- FA 多租户基座能力（已证不存在，自建在 M5/M6）。
- 字典/配置缓存 TTL 治理（独立约 1 人日，另批，见方案 R6）。
- SQLite → PostgreSQL 切换（M19 后独立项）。
- OV 真机抓包与契约再对齐（独立批次）。
- 移动端（UniApp）、AI 代码生成、工作流引擎。

## 台账

`.superpowers/sdd/2026-12-11-fa-migration/dashboard.md`（迁移进度看板，逐任务更新）
