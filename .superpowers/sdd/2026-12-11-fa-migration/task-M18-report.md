# Task M18 报告：契约快照与 contract-check 适配

## 0. 状态与基点

- **状态：DONE_WITH_CONCERNS**（交付三项全过；三处简报偏差按实拉裁定，见 §5）
- 基点：`390498a`（开工硬检查：worktree 根 `D:/python-workspace/openviking_dashboard/.claude/worktrees/agent-a8348307871625858` ✓；HEAD 非 `390498a` 时已 `git merge 390498a --no-edit` fast-forward 对齐 ✓，合并零冲突零改动面）
- 改动面：`frontend/contract/openapi.json`、`frontend/scripts/contract-check.mjs`、本报告——其余 frontend/、backend/、upstream/、docs/ 零改动（`git status` 仅此两文件 + 报告）

## 1. 快照变更摘要（M18.1）

生成方式：**实拉**——启动真实后端（§4 参数）后由一次性脚本从 `http://127.0.0.1:8000/openapi.json` 原样裁剪（路径项 verbatim 拷贝 + 所选 path 的 `$ref` 传递闭包），非手写；生成后自检快照内所有 `$ref` 均在快照 `components.schemas` 内可解析。

| 维度 | 旧快照（FA 基线时代） | 新快照（迁移完成时态） |
| --- | --- | --- |
| paths | 44（旧命名：`/api/v1/tenants`、`/api/v1/browse/*`、`/api/v1/auth/*`…） | 42（无前缀实拉形态：`/ov_*` 38 + `/healthz` + FA 等价 3） |
| ov_* 操作 | 0 | **42**（tenant 6 + user 12 + credential 4 + audit 2 + overview 3 + browse 15，与 `ENDPOINT_PERMISSION_MATRIX` 逐项一致） |
| schemas | 36（旧命名 MeOut/UserOut/LdapXxx…） | **56**（全部后端原样命名，含 `ResponseSchema` 泛型 + 17 个 `ResponseSchema_X_` 实例化形态） |
| 信封 | 无 | `ResponseSchema` 泛型五键 `{code, msg, data, status_code, success}` + 各端点实例化外层/内层 schema 均收编 |
| healthz | 200 无 schema 锁定 | `HealthResponse` 四键 `{status, db, openviking, version}`（根路径 `/healthz`，免鉴权，200 响应 `$ref HealthResponse`） |
| 行数 | 4631 | 7233 |

要点说明：

1. **路径前缀变更**：迁移后端 `root_path=/api/v1`，OpenAPI 文档路径为无前缀形态（`/ov_user/me`、`/system/auth/login`）；带前缀请求运行期同样可达（smoke 实测两种形式均 200）。快照跟随实拉文档用无前缀形态——子集断言 1 按 `live.paths` 键名比对，必须与 live 键名一致。
2. **旧 44 paths 的处置**：旧快照业务路径（`/api/v1/tenants` 等）与 auth 路径在新后端已不存在，按「快照里不得出现后端不存在的路径」硬约束整体替换为实拉等价物：
   - `/api/v1/tenants|users|credentials|browse/*|overview/*|audit-logs(/ov)` → `/ov_*` 42 操作；
   - `/api/v1/auth/login|logout` → `/system/auth/login|logout`；
   - `/api/v1/auth/me` → `/system/user/current/info`（FA 等价）+ `/ov_user/me`（OV 域）；
   - `/api/v1/auth/change-password` → `/ov_user/change-password`（OV 域收编）；
   - `/api/v1/auth/ldap-config(/test)`、`/api/v1/auth/ldap/bind` → **无等价物**：D6 决策首期不迁 LDAP，FA 时代后端已无任何 LDAP 端点（全库检索证实），随迁移删除，不收编。
3. **FA 保留集**：`/system/auth/login`、`/system/auth/logout`、`/system/user/current/info` 三个 FA 等价端点入快照（smoke 目标 + 登录形态契约固化），FA 全量 system/monitor 端点不扩编（保持子集快照定位，M15b 若需再扩）。
4. **download 豁免信封**：`/ov_browse/content/download` 200 响应实拉为内联空 schema（`StreamResponse` 不走信封），按实拉原样收编，未套信封；413 为 `HTTPException` 运行期形态、OpenAPI 不记载，与简报一致不专项处理。
5. **`ErrorResponse` 说明**：live OpenAPI **不存在**名为 `ErrorResponse` 的组件（错误信封由异常处理器运行期产出）；信封五键以泛型 `ResponseSchema` 为权威形态收编（五键齐全，断言 2 对其做子集核对），实例化形态（`ResponseSchema_NoneType_` 等）覆盖各端点的成功/空载荷信封。
6. **`ResponseSchema_Any_`**：browse 域 `data` 无类型载荷（`anyOf [{}, null]`），实拉原样收编。

## 2. contract-check.mjs 适配说明（M18.2）

三道断言机制不动（子集核对：assertion 1 paths/methods ⊆ live；assertion 2 schema properties/required ⊆ live，`allOf`/`$ref` 解引用后比对）。仅改第 3 道 smoke 与文件头说明。

smoke 改写对照（旧形态 → FA 形态）：

| 旧（FA 基线时代） | 新（M18） |
| --- | --- |
| `POST {base}/api/v1/auth/login`，`Content-Type: application/json`，`JSON.stringify({username, password})` | `POST {base}/api/v1/system/auth/login`，`Content-Type: application/x-www-form-urlencoded`，`URLSearchParams({username, password})`（OpenAPI 文档形态；multipart form-data 运行期同样接受，前端现行用 multipart） |
| 断言顶层 `access_token` + `role` 字段（`typeof tokenBody.role === "string"`） | 断言信封五键齐全（`code/msg/data/status_code/success`，DEC-040）+ `success === true && code === 0` + `data.access_token` 非空字符串 |
| `GET {base}/api/v1/auth/me`（Bearer 顶层 token）断言顶层 `username` | `GET {base}/api/v1/ov_user/me`（Bearer 信封 `data.access_token`）断言信封 `data.username` 一致 |
| 无 | **healthz smoke 新增**：`GET {base}/healthz` 免鉴权，断言 200 + 四键存在 + `db`/`openviking` 严格布尔 + `version` 为 `string|null` + `status` ∈ `ok|degraded` |

`/me` 端点选择说明：简报写 `GET /api/v1/system/auth/me`，实拉证实该路径**不存在**；M3/M12 的 MeOut 即 `OVMeOutSchema`（M12 报告原文：`OVUserAPI.getMe() → GET /ov_user/me，返回 ResponseSchema[OVMeOut]`），故 smoke 取 `/ov_user/me` 断言信封 `data.username`——顺带让 smoke 实际走通一个 ov_* 端点（登录态 + Bearer + 信封全链）。

文件头补两行前置说明：后端须 `CAPTCHA_ENABLE=false` 启动（FA 登录默认强制滑块验证码，smoke 无法自动化过滑块；docs Referer 豁免仅限非生产且不可依赖）。脚本输出文案与失败行为（`fail()` + 非零退出 + 差异打印）保持现有风格。

信封子集语义确认（简报 M18.2 第 3 点）：信封外层（`ResponseSchema` 泛型 + 17 个实例化形态）与内层 payload schema（`OVMeOutSchema`、`TenantListItem` 等）都在快照 `components.schemas` 收编，断言 2 对每一名做「快照字段 ⊆ live 同名字段」比对——`ResponseSchema_X_.data` 经 `anyOf` 引用内层 schema，deref 仅展开 `allOf`/`$ref`（机制不动），外层五键与内层业务字段各自独立核对，语义不失真。

## 3. 门禁输出

### 3.1 contract-check 全过（原样粘贴）

```
✓ paths/methods：快照全部存在于真实后端
✓ schemas：字段与 required 约束均为真实后端的子集
✓ login → /me smoke 通过（FA form-data 登录，信封 data.access_token / data.username）
✓ healthz smoke 通过（status=degraded db=true openviking=false）
契约核对全部通过。
```

（exit=0；`status=degraded`/`openviking=false` 为未配置 `OPENVIKING_ROOT_KEY` 的合法运行态，M11 报告 §7 明确不属于容器故障；`db=true` 证明数据库探针实通。）

### 3.2 漂移自证（证明断言不是恒过）

简报建议「临时从快照删一个 ov_* 路径」——该方向**构造上不可能触发**「缺少路径」：断言 1/2 是单向子集核对（快照 ⊆ live），删快照元素只会缩小子集（实测确认：删 `/ov_tenant/` 后仍全过 exit=0）。门禁防护的真实漂移方向是「快照持有后端已无的路径/字段」，自证按此执行两个方向：

**漂移 A（路径改名，模拟后端端点移除/改名而快照未跟上）**：快照内 `/ov_tenant/` 改名 `/ov_tenant`（DEC-058 尾斜杠丢失即此类真实漂移）→

```
✗ 契约路径漂移：
  - 缺少路径 /ov_tenant
node:internal/modules/run_main:107
    triggerUncaughtException(
    ^

exit=1
```

**漂移 B（幽灵字段，模拟 M15b 重生成时形状走样）**：快照 `OVMeOutSchema` 增加字段 `ghost_field` →

```
✓ paths/methods：快照全部存在于真实后端
✗ 真实响应缺少快照字段：OVMeOutSchema.ghost_field
node:internal/modules/run_main:107
    triggerUncaughtException(
    ^

exit=1
```

两例均非零退出 + 差异打印后，快照从备份字节级恢复（sha256 比对一致），复跑全过（§3.1 即恢复后的复跑输出）。

### 3.3 vitest / type-check / build

- **`pnpm test`（vitest run）**：**Test Files 47 passed (47)，Tests 483 passed (483)**，Duration 100.86s，exit 0——全绿，快照/脚本不在 vitest 收集面（`frontend/src`、`frontend/tests` 全库检索无对 `contract/openapi.json` / `contract-check.mjs` 的引用，仅 `package.json` 的 `contract:check` npm script 指向脚本），无间接 import。
- **`pnpm type-check`（vue-tsc --noEmit）**：exit 0，零错误。
- **`pnpm build`（vue-tsc --noEmit && vite build）**：exit 0，`✓ built in 1m 26s`（产物 dist/ 不入库，git status 干净）。

另附权威对账（本任务自证）：`backend/app/plugin/ov_rbac.py::ENDPOINT_PERMISSION_MATRIX` 42 操作与快照 `/ov_*` 操作**双向逐项对账 NONE/NONE**（程序化集合比对，矩阵在快照无一缺失、快照无矩阵外操作）。

## 4. 后端启动参数实录（供 M19/M20 复用）

简报 §4 给的命令不可直接用：真实入口是 **`app:create_app` 工厂形态**（`backend/main.py` 的 Typer CLI 亦走 `uvicorn.run(app="app:create_app", factory=True)`），且 `backend/app/main.py` 不存在。实测可复用命令（Git Bash，在 `backend/` 下）：

```bash
# 依赖一：Redis（fail-fast 必需，无降级）。临时容器即可：
docker run -d --name m18-contract-redis -p 127.0.0.1:6379:6379 redis:7-alpine

# 依赖二：后端（SQLite 模式，库文件指到工作区外避免污染）
PYTHONIOENCODING=utf-8 \
DATABASE_NAME="C:/Users/Joker/AppData/Local/Temp/m18_contract.db" \
FIRST_ADMIN_USERNAME=cc_admin \
FIRST_ADMIN_PASSWORD='Cc#contract-2026' \
OV_CRYPTO_SECRET=m18-contract-verification-secret-0001 \
CAPTCHA_ENABLE=false \
uv run uvicorn "app:create_app" --factory --host 127.0.0.1 --port 8000
```

与简报 §4 的差异（全部实测踩坑后确认）：

1. **`uvicorn app.main:app` 不存在** → `uvicorn "app:create_app" --factory`（`backend/app/__init__.py::create_app`）。
2. **`OV_CRYPTO_SECRET` 必填**（启动校验 fail-fast：「OV_CRYPTO_SECRET 不能为空」；dev 任意非空值即可，仅生产禁示例值）——简报未列。
3. **`CAPTCHA_ENABLE=false` 必设**：FA 登录默认强制滑块验证码（`settings.CAPTCHA_ENABLE` 默认 True），contract-check smoke 无法自动化过滑块——简报未列。`.env` 未配置时该开关取代码默认 True，与 FIRST_ADMIN 种子无关。
4. **Redis 必需**：lifespan `redis_connect` fail-fast（`REDIS_HOST=localhost REDIS_PORT=6379 REDIS_DB_NAME=1` 默认即可）；本仓库无 redis compose 服务，临时 `docker run redis:7-alpine` 补位。
5. `DATABASE_NAME` 不指路径时默认在 CWD 落 `openviking_dashboard.db`；空库启动自动跑 Alembic 迁移 + FA 种子 + OV 三角色对账（M9 `sync_ov_rbac_on_startup`），无需额外 SQL。
6. 健康检查：`GET /healthz` 200 即就绪（未配 `OPENVIKING_ROOT_KEY` 时 `{"status":"degraded","db":true,"openviking":false,"version":null}` 为合法态）。

清理记录：验证完成后后端进程已停（PID 级 `Stop-Process`）、临时 redis 容器 `m18-contract-redis` 已 `docker rm -f`、临时 SQLite 库 `C:/Users/Joker/AppData/Local/Temp/m18_contract.db` 已删除——后端/Redis 均不留驻。

## 5. 非阻塞关切 / 遗留

1. **简报 §2 的 `/system/auth/me` 路径不存在**：已按简报自身授权（「精确字段名以你实拉 OpenAPI 与 M3/M12 的 MeOut 形状为准」）改用 `/ov_user/me`（M12 报告明文 `getMe → /ov_user/me`），smoke 断言信封 `data.username`。FA 侧等价端点 `/system/user/current/info` 已入快照可备 M15b 选用。
2. **简报漂移自证方向构造上不可触发**（见 §3.2）：「删快照路径」不违反子集断言；已按门禁真实防护方向（路径改名 + 幽灵字段）完成自证，两例均非零退出。
3. **简报 §4 启动命令与真实入口不符**（`app.main:app` 不存在）且缺 `OV_CRYPTO_SECRET`/`CAPTCHA_ENABLE=false` 两个必需参数——已在 §4 给出实测可用命令，M19/M20 直接复用。
4. **healthz `version` 断言为 `string|null`** 而简报 §2 写「version 字符串」：`HealthResponse.version: str | None`，未配 OV key 时实拉返回 null（M11 明确合法态）；按 schema 收紧会误伤合法运行态，故断言 `string|null`。
5. **`ResponseSchema_Any_` 收编**：browse 域 14 个端点响应 `data` 为无类型载荷（`anyOf [{}, null]`），断言 2 对其只能核对「信封五键存在」，无法锁定 payload 内字段（后端本身未给类型，快照不虚构）。M15b 重生成时 browse 域 API 层类型需按 `frontend/src/api/ov/browse.ts` 手写形状补。
6. **旧快照 LDAP 四端点无 FA 等价物**（D6 首期不迁）：已随迁移从快照消失，非遗漏。
7. **断言 2 对 `Body_login_...` 请求体 schema**：快照收编了登录请求体 schema（username/password 表单字段锁定），断言 2 天然覆盖。

## 6. 提交清单

| sha | 内容 |
| --- | --- |
| `f9c8381` | chore(contract): M18.1 契约快照实拉对齐迁移完成时态（ov_* 42 操作、FA 信封 schema、healthz 四键固化） |
| `f640d18` | feat(scripts): M18.2 contract-check smoke 适配 FA 登录形态并补 healthz 断言 |
| 本提交 | docs(sdd): M18 任务报告 |
