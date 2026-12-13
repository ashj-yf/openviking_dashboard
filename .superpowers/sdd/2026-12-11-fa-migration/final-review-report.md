# OpenViking Dashboard FA 迁移批次 · 全分支终审报告（SDD final-review）

终审员：opus · 评审范围：`285ab02..c21f5ab`（178 提交，1225 文件 +179k/−34k）· 分支 `analyze-project-analysis` · 2026-12-13

## 1. 阅读覆盖面声明

**结构层全文精读**：计划（DAG + Global Constraints + Review Focus）、dashboard.md（152 行全量）、progress.md 台账全文（330 行，含全部 Minor/parked/ruling 行）。

**关键域实态精读**（后端 20 文件/段）：
- 安全红线：`core/ov_crypto.py`（C4 全文）、`core/sensitive_keys.py`（C3 全文 21 键）、`core/exceptions.py`、`plugin/module_ov_openviking/errors.py`（DEC-051 全文）、`core/router_class.py:60-172`、`core/middlewares.py:195-252`（DEC-041）、`module_ov_openviking/client.py:30-105`、`module_ov_credential/service.py`。
- 权限域：`core/ov_identity.py` 全文（PF-6 单点）、`module_ov_browse/service.py:80-199`（三级代看+代看审计+413）、`module_ov_tenant/service.py`。
- C1/C2：`tests/ov_rbac/test_m9_endpoint_matrix.py:1-125`、`frontend/contract/openapi.json`（脚本解析对账）、`common/response.py:1-80`。
- M19：`scripts/migrate_legacy_sqlite_to_pg.py`（三段）、`scripts/legacy-migration-map.md:1-100`。
- 测试卫生：`tests/test_ov_support_smoke.py` 全文、`tests/ov_rbac/test_m9_seeds.py:120-174`、全 tests/ grep。

**deploy/ 五件全文精读**；前端抽样（login/index.vue、utils/http/index.ts、module_ov/** grep、useSettingsHandlers.ts、utils/form/index.ts）；差异面 git 核验（modules/ 与 upstream 逐文件 diff、upstream/docs 零改动、contract/ 冻结史、根 Dockerfile/README 现状）。

**分层策略说明**：15.7MB 评审 diff 未逐行阅读——以仓库实态（HEAD 终态）+ 定向 git 范围命令替代逐 diff 阅读，实态比对 upstream 是更权威的核验口径。

**未覆盖面（如实，采信任务评审+门禁终态）**：M12–M15 前端 12 页逐页细节、M16 七包 conftest 逐夹具等价性、M17 审计表 220 块逐块映射、M15b 生成器实现、ov_audit/ov_overview controller 逐行——采信任务评审（Approved/ADDRESSED）+ 门禁数字（pytest 1280/103、PG 413、前端 490、contract-check 42、compose config、nginx -t）。

## 2. 台账遗留分诊表（核心输出）

### (a) 必须合并前修：**空**

判据：全部 10 个 Important 级发现均已在修复轮闭环并定向复审 ADDRESSED；安全红线在实态抽样核验零破绽；无下游依赖敞口；门禁终态干净。

### (b) 可合并后留观（24 条，记录在案不阻塞）

| 来源 | 遗留项 | 一行分诊理由 |
| --- | --- | --- |
| M3b concern 4 | `request.state.ctx` 全仓无设置点 → `sys_operation_log.username` 恒 "unknown"（router_class.py:140） | 上游 FA 固有非回归；OV 域审计不受影响；处方=get_current_user 补 ctx 设置 |
| M3b minor 1 | exceptions.py:256 `data=exc.body` 无 PROD 收口 | 异常路径罕见；处方=PROD 下置 None 对齐收口模式 |
| M4 minor | client.py:59-69 legacy fallback 死代码+bare ImportError | 正常路径 FA settings 必然可导入；处方=删 fallback |
| M3a minor 2 | password_util.py:77 空哈希 ERROR（M19 哨兵方案已消解主场景） | 降 warning 即可 |
| M3a minor 1 | AST 护栏不密封（漏 3 种形态） | 纵深防御非唯一防线；增强项 |
| M16 Minor-6 | test_ov_support_smoke.py:153 恒真断言 | 测试卫生；处方=改判断或删除 |
| M16 Minor-7 + M19/M3 偶发 | settings_conventions 顶层偶发 + operation_log_timing 并发偶发 | 非测试缺陷豁免；单跑全过 |
| M2 minor | __init__.py StaticFiles 无 SPA fallback | hash router 下 moot |
| M2 minor | 裁剪残留死代码（_find_apscheduler_model 等） | 无害死代码；避免触碰冻结区 |
| M2 minor | test_m2_skeleton.py:212 三键断言空洞 | 测试卫生 |
| M2 re-review minors | verbatim 恢复文件重复用例/未用 import | **建议不 dedupe，接受现状**（复原纪律） |
| M4 minor ×5 | client.py 停机 RuntimeError/stream 覆盖/timeout=0 语义/E402/并发断言 | 注释/断言级；M16 已闭环停机路径 |
| M4 minor | OV_PASSWORD_MIN_LENGTH 前端 8 vs 后端 FA 6 | OV 域内部自洽=现网 parity；统一时让 OV schema 读配置 |
| M12 minor | dead aiAssistant handler | 收益小于风险 |
| M12 minor | vite d.ts 行尾噪声 | 流程注意项非代码缺陷 |
| M12 minor | DEC-044 菜单 views 保留不可达 | 删除有组件注册冲突风险，留观 |
| M1 ×4 | contract-mapping 文档精度 | 对账表已冻结使用且 42×49 正确 |
| M13a/M13c/M14b/M14c ×20 | UI parity 微差/测试增强 | M17 终局审计（220 块缺口 0）兜底；逐条留观不立项 |
| M9/M5/M7/M15b/M17/M10 各批 | 报告笔误记账/键序 0 差异/边界备注/守卫建议/瞬态 2-skip/流式中断备忘 | 记账/信息级，无代码动作 |
| **根 Dockerfile+根 README 失实** | stage1 `npm ci` 必败（package-lock.json 不存在）；README 仍写 React SPA+SQLite | 新部署路径完备（deploy/）；**建议合并后第一批小修**（标废弃+指向 deploy/README.md） |
| M2 → M20 | SQLite 默认路径相对 cwd / dev SERVER_HOST=0.0.0.0 | deploy 形态固定 PG+回环；README 补一句 |

### (c) 范围外独立任务（8 条）

iconify 2612KB 首屏治理、highlight.js 80KB 按需加载、字典/配置缓存 TTL（R6，约 1 人日另批）、LDAP 认证迁移（D6，未来 module_ov_ldap 独立插件）、FA 多租户基座/UniApp/AI 代码生成/工作流引擎（计划明文范围外）、OV 真机抓包契约再对齐（独立批次）、登录日志 SQLite 不落库（R13，上游固有）、docs/ 子模块 tag 补打（跨仓库，留用户）。

## 3. Strengths（10 条，摘要）

1. C4 加密分立（ov_crypto.py 单职责+按值缓存+SHA-256 逐字节一致+零回落注释+validation.py 双重拦截）
2. C3 脱敏单点化（sensitive_keys.py 21 键覆盖双路径+NoResponseBodyOperationLogRoute 绑定+client 日志摘要实证）
3. DEC-051 全链精确（401→502+ov_status 全环境保留+日志不记 OV 消息+注册时序正确+M20 真机命中）
4. 硬约束实证（modules/ 对 upstream 唯一差异=DEC-058 ② 一行；upstream/docs 零改动；contract/ M18 后冻结）
5. PF-6 单点隔离+三级代看+代看审计条件精确
6. M19 搬迁工程化（TRUNCATE 前快照/单事务/映射文档先行/--verify 零明文）
7. M20 deploy 自洽（回环绑定/noeviction 显式/双 healthcheck 避开 /healthz/占位纪律/预算计数更正）
8. 测试卫生零违规（无 filterwarnings/xfail；skip 全部 RUN_INTEGRATION 门控或守卫条件型）
9. 契约三方一致实证（矩阵 42+快照解析逐前缀吻合+M20 真机对栈闭环）
10. browse 红线三件套（viking:// 双落点/extra=forbid/真流式+413）

## 4. Issues

### Critical：0　### Important：0

### Minor（8 条，均附处方）

1. **根 Dockerfile 失效+根 README 失实**（Dockerfile:6-9 `npm ci` 必败；README:5-14 仍写 React SPA+SQLite）——处方：Dockerfile 头部废弃标注、README 架构节改写指向 deploy/README.md，20 分钟小提交。
2. **client.py:59-69** legacy fallback 死代码+bare ImportError——处方：删 try/except 直接导入 FA settings。
3. **exceptions.py:256** `data=exc.body` 无 PROD 收口——处方：PROD 下置 None（一行）。
4. **router_class.py:140** `request.state.ctx` 全仓无设置点、操作日志 username 恒 unknown——处方：get_current_user 依赖内设置 ctx（上游兼容形态）。
5. **test_ov_support_smoke.py:153** 恒真断言——处方：改按模块源码/__dict__ 引用判断或删除并 docstring 说明。
6. **密码长度两域口径**（前端 8 vs FA settings 6，OV schema 同 8）——OV 域自洽=现网 parity；处方：OV schema 与前端读同一配置源或记档差异。
7. **useSettingsHandlers.ts:113** dead aiAssistant handler——随手清理或接受。
8. **password_util.py:77** 空哈希 ERROR 级日志——处方：降 warning。

## 5. Declined to judge

10 个任务级 Important 修复轮重演（有 ADDRESSED 记录）、M16 conftest 逐夹具等价、M17 220 块逐块、M15b 生成器幂等、门禁数字复跑、前端 12 页运行时冒烟（OV 只读预算已用尽）、FA 上游固有行为清单、部署容量参数——各附一句理由。

## 6. Recommendations

1. 合并后第一批小提交（半个工作日）：Issues 1-5 打包清理，6-8 随后或记档。
2. 独立任务立项：iconify 首屏、字典 TTL（R6）、highlight.js 按需。
3. 真实部署按 deploy/README.md §5.1 + M19 §6：TLS、真库搬迁（username 错开）、LDAP 恢复路径、搬迁后重启对账。
4. 台账回写：分诊 (b)/(c) 组回写 dashboard 风险观察项；R4 转真实部署观察。
5. 留观触发器：sys_operation_log.username 运维反馈即触发处方 4；settings_conventions 偶发 PG 复现即升级。

## 7. Assessment

**Ready to merge? — Yes**

无 Critical、无 Important；安全红线在实态抽样核验零破绽；硬约束透镜全部实证成立；42 操作三方一致且 M20 真机对栈全绿。遗留全部 Minor 无下游依赖——(a) 空、(b) 24 条留观、(c) 8 条范围外，合并后按 Recommendations 第一条一轮清理提交即可收口。
