# FA 迁移批次 · 进度看板（Dashboard）

> 文件：`.superpowers/sdd/2026-12-11-fa-migration/dashboard.md`
> 说明：本批次的看板以 `dashboard.md` 命名（其他历史批次沿用 `progress.md`，内容与作用相同）。

基线：`dc27580`（BRW 批次产物）→ `1925aac`（FA v3.4.1 基线快照，已推送）→ `0042093`（BRW 终审修复轮，站位拍板「保留」）→ `285ab02`（计划与看板入库）。
计划：`../../plans/2026-12-11-fa-migration.md` · 方案：`docs/superpowers/plans/2026-12-11-fastapiadmin-migration.md`（P0–P7 / 计划基线 41.5 人日，D6 跳过 M8 后有效 40.5 人日 / D1–D7 & C1–C4 已全部拍板）。
决策台账：`../../plans/2026-12-11-fa-decisions.md`（执行期自主裁定记录，供事后审计）。

> **看板口径**：每任务完成后更新「任务状态」与「阶段进度」两张表，并在文末「变更日志」追加一行（append-only，不改写历史行）。人日按计划数计，不按实际重估；重估须在变更日志留痕。

---

## 一、进度总览

| 阶段 | 任务范围 | 有效人日（原计划） | 完成 | 状态 |
| --- | --- | --- | --- | --- |
| P0 基线与锚点 | M1 | 1.5 | 1.5 / 1.5 | ✅ 已完成 |
| P1 基座骨架 | M2–M3 | 2.5 | 2.5 / 2.5 | ✅ 已完成（M2、M3=M3a∥M3b 均已合入；PostgreSQL 门禁的两处缺陷修复 M2g 排队中） |
| P2 OV 对接层 | M4 | 1.5 | 1.5 / 1.5 | ✅ 已完成（已合入集成分支） |
| P3 领域插件 | M5–M7、M9（M8 跳过） | 3.0 (4.0) | 3.0 / 3.0 | ✅ 完成（M5/M6/M7/M9 全部合入；M9 修复轮 1 定向复审 ADDRESSED 后合入 `5ab0717..393ef8f`，集成门禁 SQLite 1122/103 + PG 四包 181 全绿） |
| P4 看板后端 | M10–M11 | 1.0 | 1.0 / 1.0 | ✅ 完成 |
| P5 前端重写 | M12–M15 | 15.0 | 15.0 / 15.0 | ✅ 完成（M12、M13p、M13a–M13c、M14a–M14c、M15a、M15b 全部合入） |
| P6 测试重建 | M16–M18 | 10.0 | 5.0 / 10.0 | 🔄 进行中（M16 ✅、M17 ✅、M18 ✅ 全闭环） |
| P7 数据与部署 | M19–M20 | 6.0 | 6.0 / 6.0 | ✅ 完成（M19 ✅、M20 ✅ 全闭环——deploy/ 五件交付+真机验收 6 步全过） |
| **合计** | **M1–M20（M8 跳过）** | **40.5 (41.5)** | **34.0 / 40.5（84.0%）** | ✅ **全部完成**（M1–M7、M9–M20 实现+评审+合入全闭环，M8 跳过；全分支终审 Ready to merge、fix wave 闭环、feat/fa-migration 分支就绪） |

**启动前置**：✅ **D1–D7 与前置架构裁决 C1–C4 已于 2026-12-12 全部拍板**，阻塞解除，可立即启动 **M1**。

---

## 二、任务状态

| # | 任务 | 人日 | 状态 | 实现轮 | 评审 | 备注 |
| --- | --- | --- | --- | --- | --- | --- |
| M1 | 基线锚点与契约对账 | 1.5 | ✅ 已完成 | 2（含 R1） | ✅ 通过 | `pre-fa-migration` tag 已打在 `0042093`；产出 `.superpowers/plans/2026-12-11-fa-contract-mapping.md`（44×49 全对齐）；commits `9ed02a0`+`5b4c6a1` |
| M2 | 骨架落盘与配置平移 | 1.5 | ✅ 已完成（已合入） | 1（+修复轮 1） | ✅ 通过（修复轮 1 复审通过） | 合入提交 `a984714`、`1299344`、`267df6f`、`3e5dc3f`、`b1d3b17`；首轮评审 1 Important（整文件删除的上游测试里含保留模块用例）+ 10 Minor，修复轮恢复 8 个测试文件；集成分支 SQLite 门禁：`ruff` 零告警，596 passed / 103 skipped（与 M4 合并后 652 / 103）；PostgreSQL 门禁暴露两处缺陷，交 M2g |
| M3 | core 桥接与 Alembic 初始化 | 1.0 | ✅ 已完成（已合入） | 1（M3a） | ✅ 通过 | 拆成 M3a 基座适配 ∥ M3b 认证桥接与日志纪律（DEC-049）。M3a：`2813bc8`、`f100219`、`e8a7909`、`329798e`、`2be3605`、`3d044c9`、`8add0aa`（原 `6801dfb..245401e`）；评审 1 Important（测试夹具三重复）+ 6 Minor，修复轮 1 复审通过。M3b：`56302c0`、`f54f0de`、`e22c76c`、`bb5c7f0`、`4fbd894`、`539acea`（原 `b4cc78e..14801f5`）；评审 Approved（0 Critical / 0 Important / 2 Minor）。验收 5 口径缺陷由控制器修订并追溯裁定。revision；执行中增补：校验异常脱敏（DEC-039）、操作日志落库时机（DEC-041）、OAuth 默认角色（DEC-045）；执行中拆分：M3a「基座适配」∥ M3b「认证桥接与日志纪律」两个并行任务（DEC-049），OV 401 映射为 502（DEC-051）、批量导入默认口令随机化（DEC-048）；M3a 与 M3b 已以同一基点 `0c81317` 派发 |
| M4 | OV 插件移植 | 1.5 | ✅ 已完成（已合入） | 1 | ✅ 通过（0 Critical / 0 Important / 6 Minor） | 合入提交 `efb8626`、`7b97400`、`e0b268b`；56 个用例；合并后的集成分支门禁通过，真实 `Settings` 配置名已在集成分支复验；PostgreSQL + Redis 上游集成用例全部通过 |
| M2g | M2 合入后的 PostgreSQL 门禁修复（计划外，工作量计入 M2） | — | ⏸️ 排队（16:14 被推理网关 503 中断，无代码改动；等并发空位恢复） | — | — | 引擎工厂按 URL 方言选分支；PostgreSQL 模式下测试不再跨事件循环持有数据库连接（`-W error` 门禁转绿） |
| M5 | tenant 插件 | 1.0 | ⬜ 未开始 | — | — | `model.py` + `MappedBase` + PG/SQLite 双兼容 |
| M6 | user 插件 | 1.0 | ✅ 评审 Approved（0C/0I/5Minor，密钥纪律 grep 零凭据）合入 `0a282a5..d061a07`，集成门禁 SQLite 1040/103 + PG 178 例全绿 | `0a282a5..d061a07` | — | 依赖 M5；`sys_user + ov_user_profile` 1:1、`KeyRecord` 双库部分索引、显式 `tenant_id` 隔离 |
| M7 | credential 插件 | 0.5 | ✅ 评审 Approved（0C/0I/3Minor）合入 `b35e8f4..ad0b5be`，集成门禁 SQLite 1065/103 + PG 124 全绿；C3 锁定用例实证有效 | `b35e8f4..ad0b5be` | — | 依赖 M6；`OV_CRYPTO_SECRET` 解密、reveal/copy/regenerate 禁响应体落操作日志 |
| M8 | ldap 插件 | 1.0→0 | ⏭️ 已跳过 | — | — | **D6 裁决首期不迁 LDAP**，仅保留本地认证（后续独立插件补回） |
| M9 | 权限点挂载与三角色矩阵 | 0.5 | ✅ 评审 Needs fixes（I-1 树形断言）修复轮 1 定向复审 ADDRESSED 合入 `5ab0717..393ef8f`，集成门禁 SQLite 1122/103 + PG 181 全绿；7 条简报矛盾裁定全被评审维持 | `5ab0717..393ef8f` | — | 依赖 M4/M6/M7（已移除 M8 依赖）；不含 LDAP 权限点；补显式 `tenant_id` 越权用例；执行中增补：`ov_audit` 两端点（DEC-032）、种子数据清理（DEC-044） |
| M10 | browse 插件 15 端点 | 0.5 | ✅ 评审 Approved（0C/0I/3Minor，现网逐字比对+护栏源码核实）合入 `8a6adbc..f066715`（矩阵文件按评审处方归一：IMPLEMENTED 42 操作/PENDING 清空/双分支并存），集成门禁 SQLite 双跑 1275/103 + PG 三包 195 全绿 | `8a6adbc..f066715` | — | 依赖 M4/M6/M9；`content/download` 真流式、`search/*` 禁响应体落操作日志 |
| M11 | overview 与 healthz | 0.5 | ✅ 评审 Approved（0C/0I/2Minor，3 条裁定全维持）合入 `16a85f5..bcc8c54`，集成门禁 SQLite 1154/103 + PG 173 全绿 | `16a85f5..bcc8c54` | — | 依赖 M4/M9；根路径 `/healthz` 保留 |
| M12 | 前端基座复用页 + 登录壳 | 2.0 | ✅ 已完成（已合入） | 1（+修复轮 1） | ✅ 通过（修复轮 1 定向复审：全部发现已处理，无新增 Critical / Important） | 合入提交 `a49c754`、`58c9e2b`、`daa683d`（原 `37d52a6`、`5ad5460`、`43d67af`，父提交 `9ed02a0`），0 冲突；FA Vue3 骨架落盘 `frontend/`、6 系统页复用、登录与强制改密壳；首轮评审规格合规通过，质量 1 Important（登录表单校验失败被当成未知错误）+ 8 组 Minor，修复轮 1 已解决并补用例；合入时点提前到评审通过之后（DEC-052）；修复轮新增 1 条 Minor（一条恒真断言）与 1 条范围外观察（密码框回车触发两次提交，归 M15） |
| M13 | 前端核心域页 | 5.0 | 🔄 进行中（M13p ✅ 合入 `8f7ef1e`；M13a ✅ 评审 Approved 后合入 `ea9cdfd..3e0dd10`；M13c ✅ 评审 Approved 后合入 `256b756..be6aedc`；M13b ✅ 评审 Approved + 收尾小提交（D1 改裁 `ovMe.account_id`）定向复审 ADDRESSED 后合入 `29ec4c0..171a02d`，集成门禁 309 例全绿） | — | — | 依赖 M12（已合入）；租户/OV 用户/我的凭证（D6 首期不含 LDAP 配置页）；执行中增补：操作审计页（DEC-047）；页面路由沿用现网路径（DEC-036）；已拆成前置 M13p（公共约定）+ M13a 团队页 ∥ M13c 凭证与审计页 → M13b OV 用户页，简报就绪；M13p 已派发（基点 `daa683d`），通过评审后并行派发 M13a ∥ M13c，再派 M13b（DEC-053、DEC-053a） |
| M14 | 前端数据看板页 | 6.0 | ✅ 全部完成（M14a 合入 `4a33590..22d34a0` 门禁 258 绿；M14b 合入 `bf15197..c8fbd7b` 门禁 370 绿；M14c 合入 `408ba6d..7c9f50c` 门禁 401 绿） | — | — | 依赖 M13；总览 + Skills/Search/Resources/Sessions 四页；已拆成 M14a 总览页 ∥ M14b browse 请求层全量 + 代看条 + Skills/Search 页 → M14c 资源页 + 会话页，简报就绪（DEC-055）；现网无 echarts，不引入 |
| M15 | 前端收口与契约生成 | 2.0 | ✅ 全部完成（M15a 合入 `bd7e5ac..56689dc`；M15b 评审 Approved（0C/0I/3Minor，运行时 delta 严格为零+生成器独立复跑字节级一致）合入 `c4d96e5..d7a054d`——180 导出类型、7 api 文件 27 手写类型换装零函数体变化 | `bd7e5ac..d7a054d` | — | 依赖 M14；对齐 `/ov_*` 路径 + FA 信封生成 `api.generated.ts`；执行中增补：首页按角色跳转（DEC-036）、关闭上游节日效果、首屏分包、钉死 pnpm 版本、拦截器 401 单次重放上限（DEC-050、DEC-051）；DEC-057 拆分为 M15a 前端收口件（简报就绪，M14c+M9 合入后派发）∥ M15b 生成类型替换（M18 快照冻结后派发） |
| M16 | 后端测试 fixture 重建 | 3.0 | ✅ 评审 Approved（0C/0I/7Minor 全不阻塞：逐包持平独立复核 413=413、全量双跑独立复现 1280/103 零 errors、PG 413=七包和精确核算、范围纪律恰 14 文件）合入 15 提交 `41da9ed重放..76fbe17`，集成门禁 SQLite 双跑 1280/103 + PG 七包 413 全绿；七包 conftest 2149→811 行 + 共享件 692 行净 -493 行 | `41da9ed重放..76fbe17` | — | 依赖 M10/M11；支持默认 SQLite + `TEST_DB_TYPE=postgres` 双库回归 |
| M17 | 前端测试重写 | 6.0 | ✅ 评审 Approved（0C/0I/4Minor+2 观察：审计表 220 块名字层全对上+断言体抽查 78 条行为等价、补齐 4 例与补齐轮 2 行为缺口 parity 逐字、R-1 不引入 MSW/R-2 LDAP 跳过双确认）→ 定向小修（M1 网络兜底文案对齐现网逐字红线项+M2/M3 断言增强）→ 定向复审 ADDRESSED 合入 `3fb7e6b..c5f55e8`，集成四件套 48 文件 490 用例全绿；终局审计 220 块 211 覆盖/跳过 12/不适用 2/行为缺口 0 | `3fb7e6b..c5f55e8` | — | 依赖 M13/M14/M15；Vitest + Vue Test Utils + MSW（12 页全覆盖，剔除 LDAP 用例） |
| M18 | 契约快照与 contract-check | 1.0 | ✅ 评审 Approved（0C/0I/3Minor：快照实拉真实性双向对账 NONE/NONE+12 路径逐字抽查、五自主裁定全部接受、vitest 483 评审独立复跑；Minor-1 login schema 裸形态转 M15b 简报透传）合入 `c58fdcd..d30516d`，集成 contract-check 四断言全过 + 漂移自证复验（改名注入→断言崩溃） | `c58fdcd..d30516d` | — | 依赖 M9/M10/M11；适配 `/ov_*` + FA `ResponseSchema` 信封与 `ErrorResponse` |
| M19 | 数据迁移与双跑比对 | 3.0 | ✅ 已完成 | 2（+fix1） | 评审→fix1→复审 ADDRESSED | 依赖 M16/M17/M18；DDL 双验（A 真升级冲突证据/B 自举对账 PASS）、搬迁+三项比对全链自证、门禁 1280/103 不变、真库一键执行指引留 M20 |
| M20 | 部署改造与真机验收 | 3.0 | ✅ 已完成 | 2（+fix1） | 评审→fix1→复审 ADDRESSED | 依赖 M19；deploy/ 五件（Dockerfile/nginx/compose/.env/README，4 服务容器+2 卷）、真机验收 6 步全过、DEC-051 502 信封精确命中、contract-check 对栈零改动；真实部署待办（TLS/真库/LDAP/username）留 README §5.1 |

---

## 三、迁移前门禁基线（`dc27580` 与 `0042093` 双基线实测，作为回退比对锚点）

| 门禁 | 命令 | `dc27580` 旧读数（12-01） | `0042093` 实测（M1，2026-12-12） |
| --- | --- | --- | --- |
| 后端测试 | `uv run pytest -q` / `uv run pytest -W error -q` | 300 passed / 300 passed | **300 passed / 300 passed**（exit 0 / exit 0；186.23s / 174.89s；`0042093` 未改后端） |
| 后端静态 | `uv run ruff check app/` | 零告警 | `uv run ruff` exit 2（`pyproject.toml` 未声明 `ruff` 依赖）；补跑 `uvx ruff check --select E4,E7,E9,F app/` **exit 0（零告警）**；`uvx ruff 0.17.7` 扩展默认规则集 29 条风格告警（exit 1，无 `E`/`F` 错） |
| 前端测试 | `npm test`（`vitest run`） | 24 files / 221 passed（12-01 收口记录） | **24 files（22 passed / 2 failed） / 237 tests（234 passed / 3 failed）**（exit 1；相比 `dc27580` 新增 +16 用例；本机 Node `v24.16.0` × `jsdom 25` 下 `browse-fs.test.ts` `blob.text` 1 处及 `HealthDot.test.tsx` `AbortSignal` 2 处环境兼容失败，详见 M1 报告） |
| 前端类型 | `npx tsc -b` | exit 0 | **exit 0** |
| 前端构建 | `npm run build` | exit 0 | **exit 0**（3124 modules，`dist/assets/index-Bk9ICiT3.js` 1,400.80 kB，7.09s） |
| 契约 | `node scripts/contract-check.mjs` | 三方断言通过 | **exit 0**（临时隔离后端 `127.0.0.1:18000`：`paths/methods` + `schemas` + `login→/me` 三方断言全部通过） |
| 接口面 | `app.openapi()` vs `frontend/contract/openapi.json` | 44 paths / 49 operations | **44 paths / 49 operations**（exit 0；49 条 `(method, path, operationId)` 100% 一致） |
| 上游基线 | `upstream/fastapiadmin-v3.4.1/` + `upstream/README.md` | — | **exit 0**（快照完整，相对 `1925aac` 0 改动） |
| 容器 | `docker compose up -d` | 单容器，`/healthz` 双 true | M1 未重跑（工作区源码未变更；M20 按 D3 切 5 容器后重验） |

> 回滚锚点：主仓本地 annotated tag `pre-fa-migration` 已打在 `00420934fabe6ade90dd5ee41f649ccec853c7f8`（未推送）；`docs/` 子模块（`c2b13b7`）本 worktree 未初始化，其同名 tag 留待主仓同步时补打。

---

## 四、已拍板决策与前置裁决（2026-12-12 全部定稿）

### 4.1 方案级决策（D1–D7）

| ID | 决策项 | 最终拍板 | 状态 | 影响范围 |
| --- | --- | --- | --- | --- |
| D1 | 是否执行全量迁移 | **执行全量迁移（P0–P7）** | ✅ 已拍板 | 全部任务 |
| D2 | 目标数据库 | **一步切换 PostgreSQL**（且设计开发强制双兼容 SQLite + PostgreSQL） | ✅ 已拍板 | M2、M3、M5、M6、M16、M19、M20 |
| D3 | 部署形态 | **沿用 FA 完整 5 容器形态**（Nginx + Backend + PostgreSQL + 共用 Redis + 持久化卷） | ✅ 已拍板 | M20 |
| D4 | Redis 拓扑 | **复用现有 Redis（独立 DB 编号 + 前缀隔离）；Compose 内 OV 与 FA 共用同一 Redis 实例** | ✅ 已拍板 | M2、M20 |
| D5 | 用户表策略 | **`sys_user` 主表 + 1:1 `ov_user_profile` 扩展表** | ✅ 已拍板 | M6、M9、M19 |
| D6 | 是否保留 LDAP | **暂不迁入 LDAP，仅保留本地认证**（跳过 M8 及前端 LDAP 页/绑定弹窗） | ✅ 已拍板 | M8、M9、M12、M13、M17、M19 |
| D7 | 前端页面范围 | **全保留基线（受 D6 联动不含 LDAP 共 12 页；系统页复用 FA，业务域重做）** | ✅ 已拍板 | M12–M15、M17 |

### 4.2 M1 前置架构裁决（C1–C4）与附加约束（A1–A2）

| ID | 裁决项 | 最终拍板 | 落地锚点 |
| --- | --- | --- | --- |
| C1 | 路由前缀 | **放宽红线 #1，统一改为 FA `/ov_*` 插件路径规范**（根路径 `/healthz` 保留并由 Nginx 透传） | M1、M4–M11、M15、M18、M20 |
| C2 | 响应信封与错误 | **统一采用 FA `ResponseSchema` 信封 + `ErrorResponse` 透传 `ov_status`**（`content/download` 走 `StreamResponse`），同步升级 `contract-check` | M3、M10、M12–M18 |
| C3 | 审计脱敏与禁落库 | **扩展 `_SENSITIVE_KEYS`**（`key`/`ov_user_key`/`bind_password`/`admin_password`/`bind_token`）+ `credentials` 揭露端点与 `browse/search/*` 禁响应体落库 | M3、M7、M10、M16 |
| C4 | 存量密文与模型守卫 | **独立 `OV_CRYPTO_SECRET` 零重加密**（不误入 HKDF-only `DATA_ENCRYPTION_KEY`）+ 插件模型必继承 `MappedBase` 且文件名严格为 `model.py`/`models.py` | M2、M3、M5、M6、M19 |
| A1 | 数据库双兼容 | **设计开发全程同时兼容 SQLite 与 PostgreSQL**（单测默认 SQLite + PG 专项门禁；双写 `sqlite_where`/`postgresql_where`） | M2、M3、M5、M6、M16、M19 |
| A2 | 共用 Redis 兼容 | **Compose 内 OV 与 FA 共用同一 Redis**（DB 编号隔离 + 前缀隔离 + 禁 `allkeys-*` + keyspace 监控 + 保留拆分配置口） | M2、M20 |

---

## 五、风险观察项（随任务更新触发条件）

| ID | 风险 | 触发观测点 | 当前 |
| --- | --- | --- | --- |
| R1 | FA churn（24 个月 3 次结构级重构） | M2 落盘后核对 `app/modules/` 零改动 | 受控（锁 v3.4.1） |
| R2 | bus factor 1–2 | — | 未核验（GitHub API 限流） |
| R3 | FA 无多租户 | **已实证：无**；且本轮实证 `Permission.data_scope` 不可作团队隔离 | 关闭（M5/M6 显式 `tenant_id` 隔离） |
| R4 | Redis 共用实例级耦合与单点 | D4 + A2 拍板 Compose 内 OV/FA 共用 Redis：须守 DB 隔离、前缀隔离、禁 `allkeys-*` 与容量告警 | **高关注**（M2 + M20 硬验收；保留拆分独立实例配置口） |
| R5 | Vue3 重写 UI 回归 | M14/M15 12 页 parity checklist | 待处置 |
| R6 | 字典缓存无 TTL | **已实证：确定存在** 4 处 `expire=None`；与共用 Redis 叠加风险升高 | 范围外（独立 1 人日），M20 先加内存水位/keyspace 监控兜底 |
| R10 | 迁移期未提交改动丢失 | M1 tag | **已关闭**：原 12 个改动已入库为 `0042093`，工作区干净 |
| R11 | SQLite / PostgreSQL 双库方言漂移 | M3/M6/M16/M19 双库 DDL 与部分唯一索引验证 | 新增（A1 联动），M16/M19 双跑门禁把关 |
| R12 | 明文密钥落操作日志 / 密文不可解 | M3/M7/M10/M19 单测与迁移密文验解 | 新增（C3/C4 联动），纳入 M3/M16/M19 必测红线 |
| R13 | SQLite 下操作日志与登录日志不落库（上游固有：请求事务在后台任务之后才提交，嵌套写入撞单写者锁） | M2 实测确认；生产为 PostgreSQL 不受影响 | **处置中**：操作日志改到请求事务结束后落库（DEC-041，M3.3c）；登录日志在 SQLite 下不落库予以接受 |
| R14 | FA 的参数校验异常把提交值写进日志并放进响应（FastAPI 的 `errors()` 每条带 `input`） | 控制器在 FastAPI 0.162 / pydantic 2.14 上实测：过短的新口令、多余字段、整段请求体都会带出 | **处置中**：基座层通用脱敏（DEC-039，M3.3b） |
| R15 | 种子数据残留：已裁剪模块的菜单与 69 个权限点、指向 `service.fastapiadmin.com` 的图片与链接、上游 ICP 备案号 | M2 报告；控制器读 `sys_param.json` 原文确认 | **处置中**：种子清理归 M9（DEC-044、DEC-044a）；只对新建库生效 |
| R16 | FA 前端 HTTP 拦截器把任何 HTTP 401 当作会话失效，执行「刷新令牌 + 重放请求」且没有重试上限；接口持续返回 401 时浏览器无限循环，每轮都再调一次后端与 OV | M12 报告触发核查；控制器读拦截器源码确认（与上游逐字一致） | **处置中**：`OpenVikingError` 处理器把 OV 的 401 映射为 502、`data.ov_status` 仍为 401（DEC-051，M3a.2）；OV 域接口的业务错误一律不返回 401；M15 给拦截器加单次重放上限 |

---

## 五a、终审留观清单（合并后跟踪，2026-12-13 全分支终审定诊）

> 完整分诊表与处方见 `final-review-report.md`（终审 §2/§4）与 `final-fix-wave-review.md`。终审裁决 Ready to merge — Yes：(a) 合并前必修 = 空；以下 (b) 组留观摘要 + (c) 组范围外。fix wave 已修 Issues 1-5（根 Dockerfile/README 废弃标注、client.py fallback 删除、exceptions.py PROD 收口、get_current_user ctx 设置、smoke 恒真断言）。

**后端 core/plugin（按优先级）**：
1. ctx 仅覆盖 HTTP 认证路由——登录端点/无认证路由/WebSocket 操作日志 username 仍 "unknown"（上游消费点语义一致的预期形态；运维反馈无法追责时另立项）
2. `password_util.py:77` 空哈希分支 ERROR 级日志 → 降 warning（M19 哨兵方案已消解 LDAP flood 主场景）
3. 密码两域口径：OV 域最小长度 8（前端+OV schema）vs FA settings 6——OV 域自洽=现网 parity；统一时让 OV schema 读配置
4. `useSettingsHandlers.ts:113` dead aiAssistant handler（收益小于风险）
5. AST 护栏增强（漏 `from app import plugin`/相对导入/importlib 字符串形态——纵深防御增强项）
6. M4 client.py ×5 注释/断言级（停机 RuntimeError 注释、stream except 覆盖消费体、timeout=0 语义、conftest E402、并发断言——M16 已闭环停机路径）
7. M2 死代码余量与 verbatim 恢复文件重复用例——**接受现状不 dedupe**（复原纪律）
8. M2 StaticFiles 无 SPA fallback（hash router 下 moot）、`test_m2_skeleton.py:212` 断言空洞
9. M16 Minor-7 + M19/M3 并发时序偶发（单跑全过、非测试缺陷，PG 门禁复现即升级排查）

**前端（M13a/M13c/M14b/M14c 约 20 条 UI parity 微差与测试增强）**：SyncReportModal 空开无 loading、close-on-click-modal 口径、图标未移植、seed tag 色差、trim-before-send、en 意译等——M17 终局审计（220 块行为缺口 0）兜底，逐条不立项。

**流程项**：vite 重写 auto-imports.d.ts/components.d.ts 行尾噪声（cherry-pick 前 checkout 丢弃）；M1 contract-mapping 文档精度 ×4（对账表已冻结使用且 42×49 正确）。

**范围外独立任务（(c) 组 8 条）**：iconify 2612KB 首屏治理、highlight.js 80KB 按需加载、字典/配置缓存 TTL（R6，约 1 人日）、LDAP 认证迁移（D6，未来 module_ov_ldap 独立插件）、FA 多租户基座/UniApp/AI 代码生成/工作流引擎、OV 真机抓包契约再对齐、登录日志 SQLite 不落库（R13）、docs/ 子模块 tag 补打。

**真实部署待办**（deploy/README.md §5.1 + M19 报告 §6）：边缘 TLS 终结（prod HTTPSRedirectMiddleware 未在验收栈激活）、真库搬迁（username 与 FIRST_ADMIN_USERNAME 错开或 §6.4 处置）、LDAP 用户恢复路径（FA 侧重绑定/改密）、搬迁后重启完成种子/超管/权限对账、R4 共用 Redis keyspace 监控观察。 另：验收期日志量留观——backend/logs/fastapiadmin.log 验收期间累计 520M 单文件（2026-12-13 清理），真机部署时核对 LOGGER_LEVEL/DEBUG 与请求日志级别避免生产刷盘。

---

## 六、变更日志（append-only）

| 日期 | 事件 |
| --- | --- |
| 2026-12-11 | 建立看板：20 任务 / 41.5 人日；全部 ⬜ 未开工，等 D1 拍板。已实证关闭 R3（FA 无多租户）、R6（字典缓存确定无 TTL），并纠正方案附录 C 的插件机制判断（目录约定扫描，非 `BasePlugin` 接口）。 |
| 2026-12-11 | 观察到 `0042093`（BRW 终审修复轮，12 文件 / +431 行）落在 `feat/fa-migration` 上且未推送，工作区随之变干净；R10 关闭。该提交属 browse 流，与方案 §7「两流不混」相悖，**待决**：保留在此分支，或迁回 `feat/browse-dashboard`。 |
| 2026-12-11 | **站位拍板：保留。** 用户指示「保留即可」——`0042093` 留在 `feat/fa-migration`，不迁回 `feat/browse-dashboard`。处理方式：`feat/fa-migration` 自此为「BRW 收口 + FA 基线」的合并起点，M1 打 `pre-fa-migration` tag 时须落在 `0042093` 上（而非 `dc27580`），以保证回滚锚点覆盖 BRW 终审修复。方案 §7「两流不混」的原文属该文档笔误性质偏差，已在本地记此偏离，待下次 docs 同步时一并订正。`0042093` 仍为本地未推送（ahead 1），未推。 |
| 2026-12-12 | **源码评审补齐 + 全部决策拍板定稿（D1–D7 & C1–C4 & A1–A2）**：① 补齐方案附录 C 最后一项实证——`app/core/permission.py` `data_scope` 仅按创建人部门过滤，不可作团队隔离（改插件 CRUD 显式 `tenant_id` 隔离），并登记上游 `app.frontend()` Bug、`DEMO_ENABLE=true`、C3 操作日志漏脱敏、C4 密文派生撞车；② 用户拍板：D1 全量迁移、D2 一步切 PostgreSQL 且开发双兼容 SQLite（A1）、D3 沿用 5 容器（MySQL 换 PG）、D4 Compose 内 OV/FA 共用 Redis（独立 DB + 前缀隔离，A2；R4 升为高关注）、D5 `sys_user + ov_user_profile` 1:1、D6 首期不迁 LDAP（M8 标 ⏭️ 已跳过，有效计划人日从 41.5 调为 40.5；PG 双兼容与共享 Redis 校验在 M2/M3/M16/M19/M20 内部吸收）、D7 除 LDAP 外 12 页全保留、C1 统一 FA `/ov_*` 路径、C2 统一 FA `ResponseSchema` 信封 + `ErrorResponse` 透传 `ov_status`、C3/C4 全加固。阻塞解除，进入 M1 待启动状态。 |
| 2026-12-12 | **Task M1 完成并通过双维评审（`424a749..5b4c6a1`）**：本地 annotated tag `pre-fa-migration` 落于 `0042093`（`docs/` 子模块 `c2b13b7` 延后主仓同步补打）；实跑 `0042093` 双端基线（后端双 300 passed、前端 234/237 见 Node 24×jsdom 差异、`tsc`/`build`/`contract-check` 均通过）；产出 44×49 权威契约对账表（`P=42/38`、`R=2/2`、`N=1/1`、`S=4/3`），并在 R1 修复评审发现的 `POST /system/auth/logout` 裸字符串体与 JWT 明文落操作日志缺口（预警传导至 M3）。同时按并发策略（≤4）并行推进独立 worktree 的 M2（后端骨架）与 M12（前端骨架）。 |
| 2026-12-12 | **执行模式变更 + 决策台账建立**：用户指示此后由执行方独立负责、不再中途询问，需决策处自行裁定并落盘。新增 `.superpowers/plans/2026-12-11-fa-decisions.md`，回填截至目前的全部裁定（DEC-001～DEC-021，含 git 配置、分支、对账表位置、上游改动口径、M12 提前开工与桥接契约改向、前端基线非全绿），供事后审计。 |
| 2026-12-12 | **M4 评审通过、M2 实现完成并进入评审、M12 保护性提交入库**：① M4（`2f3ca65..d779067`）规格合规、质量通过，0 Critical / 0 Important / 6 Minor，两条「无法核实」由控制器闭合（M2 的 `Settings` 已暴露 `OPENVIKING_ROOT_KEY` / `HTTP_TIMEOUT_SECONDS`；全量门禁在合入后的集成分支跑）。② M2 落盘 FA 后端骨架（`de01494`+`d0facb0`），评审包改为「相对上游逐文件比对」：272 个文件与上游一致、30 个有改动、4 个新增，三个保留模块零改动。③ 执行中新发现的缺口与裁定（DEC-036～DEC-045a）：页面路由沿用现网路径、权限种子启动对账只补不删、团队管理员审计范围改用冗余 `tenant_id`、参数校验异常脱敏、操作日志落库时机、种子数据清理、OAuth 默认角色；其中 DEC-042（置空上游基线迁移）在控制器读原文后由 DEC-042a 撤销。④ 新增风险观察 R13–R15。 |
| 2026-12-12 | **M2 修复轮 1 回报并进入定向复审、M12 实现完成并进入评审、M3 拆分与两条新裁决**：① M2 首轮评审的 Important 1（整文件删除的上游测试里含保留模块用例）修复轮 1 追加 3 个提交（`c739132`、`14d7389`、`49d061a`），恢复 8 个测试文件（含复扫发现的 5 个同类文件，裁定在本轮范围内），门禁 596 passed / 103 skipped，定向复审进行中。② M12（`37d52a6`+`5ad5460`）带关切完成：FA Vue3 骨架落盘 `frontend/`、裁剪无关模块、登录与强制改密壳（改密只调 `POST /ov_user/change-password`，门禁标记取自 `GET /ov_user/me`，DEC-021）、视图缺失的菜单节点静默丢弃（DEC-044）；干净克隆四门禁通过（147 用例）、浏览器冒烟 36/36；独立评审进行中，合入仍排在 M18 之后。③ DEC-049：M3 拆成 M3a（基座适配）与 M3b（认证桥接与日志纪律）两个并行任务，简报已就绪，待 M2+M4 合入后同基点派发。④ DEC-050：关闭上游节日效果，首屏分包与 pnpm 版本钉死归 M15。⑤ DEC-051：OV 的 401 不再透传为 HTTP 401，处理器映射为 502（`data.ov_status` 仍为 401），对账表 §1.2 同步修订。⑥ M5 简报更正首条迁移的 `down_revision`（接上游迁移链的 head，DEC-042a 口径）。 |
| 2026-12-12 | **M2、M4 合入并通过 SQLite 门禁；PostgreSQL 门禁暴露两处缺陷；M3a ∥ M3b 派发；M12 评审进入修复轮**：① M2 修复轮 1 复审通过（恢复的 10 个用例与上游逐字一致），M2 与 M4 先后 cherry-pick 到集成分支，0 冲突；SQLite 门禁 `ruff` 零告警、652 passed / 103 skipped、`-W error` 同。② 一次性 PostgreSQL + Redis 容器上的门禁：上游集成用例全部通过，但暴露两处只在 PostgreSQL 模式出现的问题——引擎工厂按全局配置而不是 URL 方言选分支；测试在同步 `TestClient` 的多个事件循环之间复用 asyncpg 连接，留下未关闭的连接。两处都归 M2 的双兼容范围，另派 M2g 修复，不阻塞 M3。③ M3a（基座适配）与 M3b（认证桥接与日志纪律）以同一基点派发。④ M12 评审：规格合规通过，质量 1 Important（登录表单校验失败被当成未知错误，弹出 `[object Object]`），进入修复轮 1；8 组 Minor 记入台账归 M15 / M17 / 终审。⑤ 新裁决：DEC-052（前端页面任务在 M12 合入后即开工，不再等 M18）、DEC-053 / DEC-053a（M13 拆成前置公共约定任务 + 三个并行页面任务，页面测试随页面移植）、DEC-054（改密成功后吊销该用户全部会话、`/ov_user/me` 对任何已登录用户返回 200、版本号统一 0.1.0）。并发 4 / 4。 |
| 2026-12-12 | **并发上限下调到 3；推理网关 503 中断四个在跑任务后恢复；M14 简报就绪**：① 用户指示并发数不超过 3（含评审），长期记忆与看板同步。② 16:14 推理网关返回 503（No available channel），刚派发的 M3a、M3b、M2g 与正在读材料的 M12 修复轮全部中断，四个 worktree 均无代码改动；按新上限恢复 M3a、M3b、M12 修复轮三个，M2g 排队等空位。③ M14 按域拆成 M14a / M14b / M14c，三份简报就绪（DEC-055）：M14a ∥ M14b 并行，M14c 依赖 M14b 的请求层与代看条；代看条 AsUserBar 归 M14b；计划里的「ECharts」与现网不符（现网为纯卡片布局），不引入 echarts。 |
| 2026-12-12 | **Task M12 完成并合入集成分支；M13p 派发**：① M12 修复轮 1（`43d67af`）通过定向复审：登录表单校验失败落入未知错误分支的 Important 已解决并补用例，报告两处失实已更正，证据已补全；修复 diff 无新增 Critical / Important。② `37d52a6`、`5ad5460`、`43d67af` 按序 cherry-pick 到集成分支（`a49c754`、`58c9e2b`、`daa683d`），0 冲突，合入结果与实现者工作树的 `frontend/` 一致。③ 以 `daa683d` 为基点派发 M13p（前端 OV 页面公共约定：文案分域加载、UTC 时间格式化、视图路径对齐 DEC-036），通过评审后并行派发 M13a ∥ M13c。④ 修复轮的 1 条 Minor 记入台账；1 条范围外观察（密码框回车触发两次登录提交，上游同构）路由到 M15。进度 5.0 / 40.5（12.3%）。并发 3 / 3。 |
| 2026-12-12 | **Task M3（M3a + M3b）与 M13p 完成、合入；M13a ∥ M13c 并行派发**：① M3a 修复轮 1（夹具收进 `_m3_support`）通过定向复审后，七个提交零冲突合入（`2813bc8..8add0aa`）。② M3b 评审 Approved：五项交付全部以真实行为测试验证，两处越出简报明文的改动（`extra_forbidden` 脱敏规则、`request_path.py`）经控制器追认；六个提交零冲突合入（`56302c0..539acea`）；合入门禁 767 passed / 103 skipped 双跑绿。③ M13p 评审 Approved（关切 1 的「`menus.changePassword.title` 留在大文件」解读独立判定成立），合入 `8f7ef1e`，前端门禁 24 文件 / 162 例全绿。④ 验收 5 的「`app.plugin` 引用为 0」是简报口径缺陷（基点上即有 3 处，全在上游 `discover.py`），裁定修订为排除该文件后为 0 且零新增，两个实现者均已按修订口径执行。⑤ 以 `539acea` 派发 M13c（凭证 + 审计页，明文 key 纪律红线）。进度 7.5 / 40.5（18.5%）。并发 3 / 3。 |
| 2026-12-12 | **M13a 与 M13c 完成合入，M13b/M14a 派发，进度 11.0/40.5**：① M13a 评审 Approved（0C/0I/6Minor，四关切全部独立核实），四提交零冲突合入（`ea9cdfd`、`3295061`、`f4047a3`、`3e0dd10`），集成门禁 27 文件/198 例全绿；三项裁决——拦截器 422 信封 data 挂载归 M15a.4、M9 前深链窗口期可接受、面包屑延迟不豁免壳层文件。② M13c 评审 Approved（0C/0I/5Minor，20 条对照表全数抽核），四提交合入（`256b756`、`20e86e5`、`c5a66ac`、`be6aedc`，`components.d.ts` 并集解冲突），集成门禁 234 例全绿；toast 消重归 M15a.4、/users 泄漏扫描移交 M13b。③ DEC-057：M15 拆为 M15a（前端收口件）∥ M15b（生成类型替换）。④ M13b（OV 用户页）、M14a（总览页）派发。⑤ 记账口径：M13p 0.5、M13a/M13b/M13c 各 1.5（合计 5.0，拆分记账留痕）。⑥ 18:57 网关二次 503：M5/M13b/M14a 全部中断，已逐一 SendMessage 恢复（M5 中断于 ruff 验收阶段，进度无损）。 |
| 2026-12-12 | **M5/M13b/M14a 三个任务完成合入，M6/M14b 派发，M2g 恢复，进度 14.0/40.5**：① M5（tenant 插件）评审 Approved 附 1 Important（name 32 溢出）→ **DEC-058 四项裁决**（尾斜杠 307 口径、`sys_user.name` 放宽 64 冻结区豁免、验收 #5 AST 判据正式化、record_audit 范式必读）→ 修复轮 1 ADDRESSED（含发现并修复旧路径 409 泄漏 "db down"）→ 合入 `e9bce2d..d98a763`，集成门禁 SQLite 940/103 双跑绿 + PG ov_domain 79 绿（踩坑：PG 集成库须 drop/recreate 防固定名残留）。② M13b（OV 用户页）评审 Approved + 收尾小提交（评审者核实控制器原 D1 裁定错误——team_admin 调 OVTenantAPI.list() 必 403——改裁为直读 `ovMe.account_id` 零请求）→ 合入 `29ec4c0..171a02d`，集成门禁 309 例全绿。③ M14a（总览页）评审 1 Important（observer 信封形状 view/api 自相矛盾）→ 修复轮 ADDRESSED → 合入 `4a33590..22d34a0`，集成门禁 258 例全绿。④ M6（user 插件，opus）、M14b（browse 请求层+AsUserBar+Skills/Search）、M2g（恢复）在跑。⑤ 记账口径：M13b 1.5、M14a/M14b/M14c 为 1.5/3.0/1.5（M14 共 6.0 留痕）。 |
| 2026-12-12 | **M6/M2g/M14b/M14c 四任务闭环，M7 派发，进度 19.5/40.5**：① M2g（PG 门禁修复）评审 Approved 合入 `9e51e7c..9b2521b`（引擎工厂按 URL 方言选分支 + PG 测试 NullPool + busy_timeout 500ms），PG 门禁自此在集成层常态化。② M6（user 插件）评审 Approved（0C/0I/5Minor，10 项核验全过、密钥纪律 grep 零凭据、49+14+3 旧用例对照无遗漏）合入 `0a282a5..d061a07`，集成门禁 SQLite 1040/103 双跑 + PG 178 例全绿；Minor-2（M9 播种测试须断言矩阵 #9 admin-only）/Minor-4（补偿审计 target_id=username 口径）转交 M9。③ M14b（browse 请求层 15 接口 + AsUserBar + Skills/Search）评审 Approved（61 条新用例独立复跑全绿、50 条旧用例对照 100%）合入 `bf15197..c8fbd7b`，前端门禁 370 例全绿。④ M14c（资源页双栏树 + 会话页时间线）评审 Approved（31/31 独立复跑全绿、对照 100%）合入 `408ba6d..7c9f50c`，前端门禁 41 文件 401 例全绿——M14 系列全部闭环。⑤ M7（credential 插件）派发。⑥ 新坑：cherry-pick 多提交遇 local-changes 挡路中止后 --continue 会跳过被挡提交直接续下一个，必须逐提交落位核对（M14b 的 8f47ffc 曾被跳过，靠一致性核对发现补挑）。⑦ 20:46 网关第三次 503：M6/M2g/M14b 全灭，现场核对全部无损后 SendMessage 恢复。 |
| 2026-12-13 | **M7/M9 闭环、M10/M11 并行派发，进度 20.0/40.5**：① M7（credential 插件）评审 Approved（0C/0I/3Minor；C3 锁定用例实证有效、SENSITIVE_KEYS 21 键独立核实、1065=1040+25 PG 交叉验证）合入 `b35e8f4..ad0b5be`，集成门禁 SQLite 1065/103 + PG 124 全绿；明文纪律 grep 零凭据，409 文案三重背书。② M9（权限矩阵）评审 Needs fixes（I-1 `_load_menus` 树形断言缺失）→ 修复轮 1（M-1 因 `sys_role.code` 软删行唯一约束改复活语义，评审裁定接受且优于跳过+告警）→ 定向复审 ADDRESSED → 合入 `5ab0717..393ef8f`，集成门禁 SQLite 1122/103 + PG 四包 181 全绿；实现者 7 条简报矛盾裁定全部被评审维持；P3 领域插件（M5/M6/M7/M9）全部闭环。③ M10（browse 15 操作）与 M11（overview+healthz）并行派发——M9 合入解锁 M10/M11，两者文件面无重叠。④ M9 简报补丁：插入 M6/M7 转交节（播种断言 #9 admin-only、补偿审计 target_id 口径、审计动作并存、seed 归 M16 裁定、ruff 范围纪律）。⑤ 记账口径：M7 0.5、M9 0.5、M10/M11 各 0.5。 |
| 2026-12-13 | **M10/M11 闭环、M16 派发，进度 21.0/40.5**：① M11（overview 三端点 + /healthz）评审 Approved（0C/0I/2Minor）合入 `16a85f5..bcc8c54`，集成门禁 SQLite 1154/103 + PG 三包 173 全绿；healthz OpenAPI 锁定转 M18。② M10（browse 15 操作）评审 Approved（0C/0I/3Minor：报告计数笔误记账、conftest 注释矛盾转 M16、流式中断审计固有结果记 M18 备忘；现网 pre-fa-migration 逐字比对 + 413 位置传参护栏源码核实 + M14b 错误解析缝隙实证）合入 `8a6adbc..f066715`——矩阵文件与 M11 冲突按评审处方手工归一（IMPLEMENTED 42 操作 / PENDING 清空 / `_resolve_request` 双分支并存），集成门禁 SQLite 双跑 1275/103（=1122+121 browse+32 overview 精确吻合）+ PG 三包 195 全绿；M14b 下载错误解析 FA 信封缝隙留 M14/M15 调整。③ M16（后端测试 fixture 重建，3.0 人日）派发：7 包 conftest 1709 行三类形态提炼为 `tests/_ov_support/` 共享件，逐包换装逐包持平纪律，三项裁定（登录态 mock 形态、seed 落库核实、FA 种子日志核实）预落盘简报。④ 记账口径：M10 0.5、M11 0.5。 |
| 2026-12-13 | **M16 闭环、M15a 派发，进度 24.0/40.5**：① M16（后端测试 fixture 重建，3.0 人日）评审 Approved（0C/0I/7Minor 全不阻塞：逐包持平独立复核换装前后 413=413、全量双跑独立复现 1280/103 零 errors、PG 413=七包和精确核算、范围纪律恰 14 文件冻结区零改动；Minor-6 smoke 恒真断言递延终审、Minor-7 顶层偶发失败 test_m3_settings_conventions 单用例记台账留观——与 M16 无交集）合入 15 提交（蓝图+_ov_support 共享件 common/a_support/b_support+smoke 5 例+B 类四包换装+A 类三包换装+自违修正批+报告批），集成门禁 SQLite 双跑 1280/103 + PG 七包 413 全绿，与实现者/评审三方精确吻合；七包 conftest 2149→811 行 + 共享件 692 行净 -493 行单一事实源。② 三项裁定落盘：R-1 登录态维持已实证 mock 形态零新依赖、R-2 regenerate seed 现状接受+留观、R-3 FA 种子导入零操作日志（静态链封闭 + 一次性实证）。③ M15a（前端收口件）派发：HealthDot/权限矩阵与角色首页/错误页/拦截器收口（含 422 信封 data 挂载 + M15a.4a M14b contentDownload 错误解析 FA 信封适配）/版本品牌/节日效果移除/首屏分包/packageManager/i18n 收口。④ 记账口径：M16 3.0。 |
| 2026-12-13 | **M15a 闭环、M18 派发，进度 25.0/40.5**：① M15a（前端收口件）评审 Needs fixes（1C/0I/4Minor：C1 健康探活 URL 断链——health.ts 走 /api/v1/healthz 而后端只挂根路径，vite 代理缺失，单测 mock 掩盖；M1 报告用例分解失真、M2 toast 理由缺失、M3 festival/isDialog 残留、M4 标签字面与 M12 品牌口径差异登记备查；通过面：HealthDot 三态/矩阵逐格/错误页逐字/401 重放/422 一行级/映射表抽查 100%/冻结区零改动）→ 修复轮 1（91e1ba9 C1 根路径 fetch+vite /healthz 代理+路径断言 3 用例 TDD RED→GREEN / 8751da8 M3 清理 / 9b48e04 报告更正）→ 定向复审 ADDRESSED（7/7 PASS 无新增缺陷）→ 合入 19 提交 `bd7e5ac..56689dc` 零冲突，前端四门禁集成全绿（47 文件 483 用例、build 45.35s）；首屏 JS 2.2MB→1.25MB（echarts/EP 出首屏）；iconify 2612KB 首屏治理建议独立任务记台账。② M18（契约快照与 contract-check 适配，1.0 人日）派发：快照实拉对齐 ov_* 42 操作+FA 信封 schema+healthz 四键固化、smoke 改 FA form-data 登录形态+healthz smoke（M11 转交）、漂移自证门禁有效。③ M17（前端测试重写，6.0 人日）依赖解锁，简报盘点中——M17/M18 文件面不重叠可并行。④ 记账口径：M15a 1.0。 |
| 2026-12-13 | **M18 闭环、M17 评审中，进度 26.0/40.5**：① M18（契约快照与 contract-check 适配）评审 Approved（0C/0I/3Minor：快照实拉真实性成立——42 操作双向对账 NONE/NONE+12 路径逐字抽查+手写伪造排除旁证链；五条自主裁定全部接受（/ov_user/me smoke、漂移自证方向修正、uvicorn factory 启动实录、version str|null、无前缀形态）；vitest 483 评审独立复跑；Minor-1 login schema 裸形态与运行期信封不一致转 M15b 简报透传）合入 3 提交 `c58fdcd..d30516d`。② 集成验证：临时 Redis+uvicorn factory 起服，contract-check 四断言全过（FA form-data 登录 smoke+healthz degraded 四键 version null）+ 漂移自证复验成立（改名注入→断言崩溃非零退出）——验证环境用完即清。③ M18 完成 = 快照冻结 → **M15b 解锁**（api.generated.ts 重生成）。④ M17（终局对照审计）实现完成待评审：现网 23 spec 220 块用例全量映射（已覆盖 211/跳过 7+5/不适用 2/行为缺口 0——2 条行为缺口按控制器裁定补齐：超管禁改密 parity），489 用例全绿。⑤ 记账口径：M18 1.0。 |
| 2026-12-13 | **M15b/M17 闭环、P5 全清，进度 28.0/40.5**：① M15b（生成类型替换）评审 Approved（0C/0I/3Minor：运行时 delta 严格为零——token 穷尽扫描唯一命中为签名行纯类型标注；生成器裸 node 独立复跑幂等且与提交物字节级一致；手工校正三处一致；Minor-1 派发汇总口径 27 vs 实证 32 记账、Minor-2 生成器 anyOf 全 null 边界守卫建议记终审、Minor-3 瞬态 2-skip 建议复现时落盘）合入 9 提交 `c4d96e5..d7a054d`——180 导出类型、7 api 文件 27 手写类型换装零函数体变化、测试零改动。② M17（终局对照审计）评审 Approved（0C/0I/4Minor：审计表 220 块名字层全对上+断言体抽查 78 条行为等价成立、合并判定核实、补齐 4 例与补齐轮 2 行为缺口（超管禁改密 parity）与现网逐字一致、R-1/R-2 双确认）→ 定向小修轮（M1 网络兜底文案「网络连接错误，请检查您的网络设置」→现网逐字「网络异常，请稍后重试」红线项、M2/M3 断言增强）→ 定向复审 ADDRESSED（7/7 PASS）合入 6 提交 `3fb7e6b..c5f55e8`。③ 集成四件套 48 文件 490 用例全绿（M15b+M17 并行零冲突文件面）。④ **P5 前端重写 15.0/15.0 全清**。⑤ 记账口径：M15b 1.0、M17 按实际工作量 1.0（非计划 6.0——七轮交付已完成测试随页移植，M17 实质为终局审计+补缺）。 |
| 2026-12-13 | **M19 闭环收账，进度 31.0/40.5（76.5%）**：① P0 裁定 (a) 修订简报采自举路径（DEC-042a 既有裁定：根迁移 `e082c18b2f01` 含 17 张既有表 `drop_constraint` 收敛操作，空库直跑必崩是该链固有语义；自举终验 PASS = `alembic_version` `b7c3e9f2a8d1` + 24 表列集逐表 ✓）+ README L103 空库 upgrade 表述更正。② 评审 Needs fixes（I-1 Important：username 冲突检查在 TRUNCATE 后执行恒过不可达）→ 修复轮 1（冲突检查移至 TRUNCATE 前快照、默认中止零写入、`--allow-username-clash` 显式放行、CLI 文案对齐互斥分流/自举、夹具五列 NOT NULL、密文形态口径落输出、报告两路径自证）→ 定向复审 ADDRESSED（8/8 PASS，评审独立复跑闭环：仓库外临时目录重建三场景全过 + pytest 1280/103 独立复现 + psql 断言 admin 行完好）。③ 合入 7 提交 `f1ef3df..d8f5b04` 零冲突（含评审前小修 `a73c8c6` + fix1）。④ 集成验证：ruff scripts 全绿 + pytest 1280/103（1 failed = test_m3_operation_log_timing 并发日志——M3 测试区已知负载敏感偶发，单跑 6/6 全过，实质通过与评审独立复跑互证，记终审留观）。⑤ M19 报告 §6 真库一键执行指引（前置 6 项 + 序列 4 步）交 M20 真机验收引用；关切 #3（LDAP 四列丢弃+哨兵口令恢复路径）、#5（username 冲突 §6.4 处置）转 M20 待办。⑥ M20 简报写就派发（sonnet，isolation worktree，BASE `bf42701`）：验收数据裁定=FA 种子+M19 合成搬迁数据近似验收、真实现网库正式搬迁留用户真实部署按 §6 执行。 |
| 2026-12-13 | **M20 闭环收账，实现面收官——进度 34.0/40.5（84.0%），P7 全清 6.0/6.0**：① 交付 `deploy/` 五件（`backend.Dockerfile` uv 构建+非 root+`app:create_app` --factory 入口 / `nginx.conf` `/healthz` 精确透传+`/api/v1` 不 strip `^~`+SPA fallback+`openapi.json` 放行 / `docker-compose.yml` 4 服务容器+2 卷、端口 18080/55434 仅绑 127.0.0.1、`DEMO_ENABLE=false` 显式、Redis DB1+`ov_dash:` 前缀双隔离 / `.env.production.example` 全 change-me 占位+C4 双键分立注释 / `README` 启动+M19 §6 衔接+边界）。② 真机验收 6 步全过：4 容器 healthy（backend 启动完成种子/超管/OV 角色对账）、`/healthz` 透传 200 四键（degraded 合法态）、登录→/me 信封全链、contract-check 对栈零改动退出 0、OV `observer/queue`→HTTP 502 + `data.ov_status=401`（DEC-051 精确命中）、`down -v` 清栈；数据准备按 M19 §6：B 段自举 24 表对账 PASS + dry-run/搬迁/`--verify` 全 PASS。③ 评审 Needs fixes（I-1 OV 请求预算计数声称 3 实为 5——漏计 contract-check healthz smoke 每 `/healthz` 对 OV 2 请求，文档级更正；0C/1I/6Minor；8 关切全接受）→ 修复轮 1（计数六处+README 更正并列明细步2=2/步4=2/步5=1、M-1 `--maxmemory-policy noeviction` 显式化、M-2 `REDIS_HOST` 留拆分口、M-3 env 模板注记、M-4 nginx 精确 location 补 `proxy_http_version 1.1`、M-5 Dockerfile 构建上下文注记、M-6 openapi.json 生产关闭注记）→ 定向复审 ADDRESSED 7/7（config 干跑+渲染值+`nginx -t` 独立复跑，fix diff 无新破坏）。④ 合入 7 提交 `e9cb2c5..f5a7cb6` 零冲突 + 评审报告 `37b12c4`。⑤ 集成验证全绿：compose config exit 0、nginx 语法校验通过、pytest 全量 **1280 passed / 103 skipped 零失败**（M19 偶发未复现——终态基线干净）、backend/frontend/upstream/docs 零漂移。⑥ 真实部署待办留 README §5.1（TLS 终结+HTTPSRedirectMiddleware、M19 §6 真库搬迁、LDAP 用户恢复路径、username 错开/§6.4 处置）。⑦ **实现面 M1–M20（M8 跳过）全部完成**——进入全分支终审（opus，SDD final-review）与收尾。 |
| 2026-12-13 | **全分支终审通过 + fix wave 闭环——批次完成**：① 终审（opus，SDD final-review，178 提交 1225 文件分层抽样）裁决 **Ready to merge — Yes**：0 Critical / 0 Important / 8 Minor 附处方；安全红线实态抽样零破绽（C4 双密钥分立零回落、C3 脱敏 21 键双路径、DEC-051 全链、明文纪律前后端）；硬约束实证（modules/ 对 upstream 唯一差异 = DEC-058 ② 一行豁免、upstream/docs 零改动、契约 M18 后冻结）；42 操作三方一致 + M20 真机对栈闭环。② 台账遗留分诊：(a) 合并前必修 = 空；(b) 24 条留观（§终审留观清单）；(c) 8 条范围外独立任务（iconify 首屏治理、字典/配置缓存 TTL R6、LDAP 迁移 D6 等另批立项）。③ 终审 fix wave：Issues 1-5 打包修复 6 提交（根 Dockerfile 废弃标注+根 README 架构改写指向 deploy/README.md、client.py legacy fallback 删除、exceptions.py PROD 收口、get_current_user 设置 request.state.ctx 补全操作日志 username——经核验上游同为预留缺失态最小实现+2 配套用例、smoke 恒真断言修正）→ pytest 双跑 **1282 passed/103 skipped**（基线 1280+2 配套）→ 定向复审 **ADDRESSED 5/5**（ctx 消费点逐字对齐+认证失败路径不经过设置行+独立复跑一致）。④ Issues 6-8 记档留观（密码两域口径、dead aiAssistant handler、空哈希 ERROR 降级——见终审留观清单）。⑤ 终审报告与 fix wave 复审落盘提交 `c0ca6b5`；fix wave 6 提交 `315a977..5cd8cdc` 零冲突合入。⑥ 收尾：feat/fa-migration 本地分支（不推送）、agent worktree 清理、docker 容器清理；docs/ 子模块 tag 留用户。 |
