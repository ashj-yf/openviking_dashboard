# M20 评审报告：部署改造与真机验收（收官件）

评审员：sonnet（任务级评审，独立取证）· 输入：brief / report / review-6008e09..f631ae2.diff（5 提交 59516B）

## 裁决：**Needs fixes**

需修内容为**文档级更正**（报告与 README 的 OV 请求预算计数），部署资产本体（compose/Dockerfile/nginx.conf/.env 模板）与验收结论（6 步全过、DEC-051 命中、C1/C4/D4 红线达成）均成立，无需改代码。

**输入文件位置偏差说明**：控制器指定路径的 `task-M20-report.md` 评审时不存在（报告已提交至实现者 worktree `f631ae2`，控制器目录未同步；diff 生成于 10:06）。评审按自主执行裁定改从实现者 worktree 只读读取，并以 `git hash-object` = `f631ae2` 中 blob（74707c4b8707e82715e39c03c1691def1f8845fe）验证评审对象同一性。三输入实质齐备、diff 与提交数（5）相符，未触发 BLOCKED。

## 核验点表（10 项）

| # | 核验点 | 判定 | 证据（一行） |
|---|---|---|---|
| 1 | 改动面 | **PASS** | `git diff --name-only 6008e09..f631ae2` 恰 6 文件 = deploy/ 5 + 报告；红线目录零改动；5 提交数符；worktree `git status` 干净 |
| 2 | 交付五项齐备 | **PASS**（带 M-3 偏差） | compose/backend.Dockerfile/nginx.conf/.env 模板/README 全部在 diff；模板缺 `DEMO_ENABLE`/`ROOT_PATH` 键（compose 硬编码承接，见 M-3） |
| 3 | nginx 逐行审 | **PASS** | `location = /healthz` 精确匹配直通不进前缀改写；`location ^~ /api/v1` proxy_pass 无 URI 不 strip，`^~` 正确防正则抢占；SPA fallback；`location = /openapi.json` 放行独立判断=接受（162 paths 全量文档性暴露，生产建议加关闭注记→M-6）；docs/redoc 不放行一致性成立；静态缓存 immutable + entry no-cache + `gzip_static` 与 vite 配置匹配（vite.config:7/:164/:248 证实 compression 插件产 .gz） |
| 4 | compose 逐项审 | **PASS**（带 M-1/M-2） | 4 服务 + pg_data/redis_data 卷 + 前端只读挂载 + bridge 内网；`${VAR:?}` 硬校验 9 键必填；端口 18080/55434 仅绑 127.0.0.1 避让 80/8000/55433/6379；`DEMO_ENABLE: "false"` 显式落 backend env ✓；D4：`REDIS_DB_NAME: "1"` + 代码层 `REDIS_KEY_PREFIX="ov_dash:"`（setting.py:138）双隔离证实；healthcheck 独立判断=接受；驱逐策略与拆分配置口见 M-1/M-2 |
| 5 | backend.Dockerfile | **PASS** | `uv export --frozen --no-dev --no-emit-project`（uv.lock 809 处 tuna 源与 `UV_DEFAULT_INDEX` 一致）；非 root appuser 10001 + 预建可写目录；`uvicorn "app:create_app" --factory` 8001；镜像无密钥：`.dockerignore` 含 `.env`/`**/.env`，COPY 范围限定 backend/，无密钥 ENV |
| 6 | .env 模板逐键 | **⚠️** | 全 change-me 占位 ✓；C4 双键分立且注释明示「不是 JWT 的 SECRET_KEY，两者同名异义」✓ 无 DATA_ENCRYPTION_KEY 混入 ✓；FIRST_ADMIN_*/OPENVIKING_*/PG/Redis ✓ 无真实值 ✓；`ROOT_PATH=/api/v1` 键不在模板（compose 硬编码且形态更安全，见 M-3） |
| 7 | 验收证据可信性 | **⚠️** | 六步输出齐全，B 段 24 表对账 PASS、dry-run/搬迁/--verify 全 PASS、502 信封 `data.ov_status=401` 精确命中 DEC-051、清栈证据齐全；但 OV 请求计数不自洽：声称 3 个，按代码路径实为 5 个（见 I-1），仍 ≤5 预算但恰卡上限 |
| 8 | 关切判断 | 见裁定表 | 报告 §6 实为 8 条，全部独立取证后裁定，无驳回 |
| 9 | 报告契约完整性 | **PASS** | §0–§7 齐备；§5 待办含 TLS 终结 + M19 §6 真库 + LDAP 恢复 + username 错开四项全 |
| 10 | compose config 干跑 | **PASS** | `docker compose -f docker-compose.yml --env-file .env.production.example config --quiet` → exit 0，编排语法与 `${VAR:?}` 变量引用闭环 |

## 发现

### Critical

无。

### Important

**I-1：OV 请求预算计数错误——声称 3 个，实际 5 个**
- 位置：`task-M20-report.md:301`（§2.5「对现网 OV 全程仅 3 个只读 GET（步 2 healthz 探针 2 + 本步 1）」）；`deploy/README.md:101`（验收记录「全程对现网 OV 仅 3 个只读请求（≤5 预算：healthz 探针 2 + observer 队列 1）」）
- 问题：漏计验收步 4 contract-check 自带的 healthz smoke。`frontend/scripts/contract-check.mjs:164` 无条件执行 `fetch(`${base}/healthz`)`（三道断言之一）；而 `backend/app/plugin/module_ov_overview/health.py:84-114` 的 `_probe_openviking` 每次 /healthz 调用 = `OVSystemAPI(client).health()`（`GET /api/v1/debug/health`，真实 HTTP）+ 版本探测 `GET /health` = **2 个 OV 外部请求**；`client.py:296-308` 的 `root_client()` 对非空 key 无本地格式短路。
- 正确计数：步 2 = 2、步 4 contract-check healthz smoke = 2、步 5 = 1，**合计 5**。
- 失败场景：计数声明失真导致后续对现网请求预算管理失准；实际已恰卡 ≤5 上限，任何复跑即突破预算。
- 处方：更正报告 §2.5 与 README 计数为 5 并列明细（步2=2、步4=2、步5=1），注明 contract-check 的 healthz smoke 计入预算；此为文档更正，不影响验收结论与部署资产。

### Minor

- **M-1**：`deploy/docker-compose.yml:56` redis command 仅 `--requirepass`，未显式 `--maxmemory-policy noeviction`——「禁 allkeys-*」红线靠默认值隐式满足。处方：显式加参数。
- **M-2**：`deploy/docker-compose.yml:91` `REDIS_HOST: redis` 硬编码 service 名——D4「保留拆分独立实例的配置口」弱满足。处方：改 `${REDIS_HOST:-redis}` 留口。
- **M-3**：`deploy/.env.production.example` 无 `ROOT_PATH`/`DEMO_ENABLE` 键。实质判定：compose 硬编码是更安全形态；唯 ROOT_PATH 在模板零留痕。处方：模板补一行注释「ROOT_PATH/DEMO_ENABLE 已在 docker-compose.yml 定死，勿在 env 文件设置」。
- **M-4**：`deploy/nginx.conf` `location = /healthz` 与 `location = /openapi.json` 未设 `proxy_http_version 1.1`（`^~ /api/v1` 有设）——不一致，无功能影响。处方：补齐一致。
- **M-5**：构建上下文含 `upstream/` 全目录（根 `.dockerignore` 仅排其 node_modules/.venv）——仅构建传输体积，无安全影响。处方：可选注记说明。
- **M-6**：`deploy/README.md` 未写生产运维注记——`/openapi.json` 免鉴权放行使 162 paths 全量暴露。处方：README 注明「生产可按需在 nginx 关闭该 location，contract-check 需要时临时打开」。

## ⚠️ Cannot verify 清单

1. 真机 6 步验收输出为报告转述，未复跑全栈（compose config 干跑 + 代码路径静态取证覆盖语法与语义层；全栈复跑消耗现网 OV 请求预算，I-1 显示已卡 5 上限不宜再耗）。
2. 镜像内不含明文密钥：静态取证充分，未实跑 docker build 验证。
3. 现网 OV 实际请求发生数：按代码路径推导 5 个，无服务端日志/抓包证据（root_client 无本地短路 + 步 5 OV 活响应使推导可信度高）。
4. 简报「禁止 dispatch 子 agent」过程约束：产物不可验证。

## 关切裁定（报告 §6 全部 8 条，评审独立取证）

| # | 关切 | 裁定 | 理由 |
|---|---|---|---|
| 1 | 「五容器」计数 vs §2 枚举 | **接受** | 简报标题「5 容器」与枚举第 5 项「卷」矛盾核实属实，按枚举 4 服务 + 2 卷落地正确 |
| 2 | 冒烟路径 `/ov_overview/queue` 漂移 | **接受** | 契约快照核实无此路径，仅 `/ov_overview/observer` 与 `/ov_overview/observer/{component}`，实拉裁定符合 M18 先例，DEC-051 断言不受影响 |
| 3 | contract-check 适配落点在 nginx | **接受** | 脚本形态核实，放行 `location = /openapi.json` 是零改动唯一最小落点；tradeoff 合理但建议补生产关闭注记（→ M-6） |
| 4 | healthcheck 与 /healthz 解耦 | **接受** | health.py 证实每次 healthz 对 OV 2 个请求，10s 心跳打现网不可接受；DB/Redis 独立 healthcheck 覆盖；但同一知识漏用于预算计数（I-1 同源） |
| 5 | 前端为 pnpm | **接受** | 无 package-lock.json、有 pnpm-lock.yaml 核实，README 指令与锁文件一致 |
| 6 | DEMO_ENABLE 环境变量实为文档意图 | **接受** | setting.py `extra="ignore"` + middlewares.py SysParamKey.DEMO_ENABLE Redis 系统参数缺省 False 证实；compose 显式注入保留字面语义合理 |
| 7 | backend 镜像 333MB | **接受** | 简报未设体积约束；依赖层已按锁文件缓存 |
| 8 | B 段自举 DROP/CREATE | **接受** | 脚本自述行为，时序与 DEC-042a 一致；真实部署警示已留 |

## 结论

部署资产质量高：C1、C4 双键分立、D4 双隔离、DEMO_ENABLE 显式、DEC-051 精确命中、明文纪律、contract-check 零改动、改动面红线全部达成。唯一需修项为 **I-1 文档计数更正**，修复后可转 Approved；M-1/M-2/M-3/M-6 建议随收官一并小改，不阻塞。
