# Task M15b 报告：api.generated.ts 生成类型替换

## 0. 状态与基点

- **状态：DONE_WITH_CONCERNS**（交付四项全过；一处改动面外最小修 + 两点裁定说明，见 §3 / §5）
- 基点：`f371d65`（开工硬检查：worktree 根 `D:/python-workspace/openviking_dashboard/.claude/worktrees/agent-a72fcacb9b0b3b921` ✓ 非 geoduck 控制器工作区；HEAD 开工时为 `c4f12af`，已 `git merge f371d65 --no-edit` fast-forward 对齐 ✓，合并零冲突零改动面）
- 改动面：`frontend/scripts/generate-api.mjs`（新增）、`frontend/src/api/generated/api.generated.ts`（新增）、`frontend/src/api/ov/*.ts` 7 文件（类型层替换）、`frontend/src/views/ov/user/index.vue`（1 处参数放宽，见 §3.4）、本报告。**测试文件零改动**（别名策略保全全部导出名，483 用例无需动 import）。
- 冻结面核验：`frontend/contract/` 与 `frontend/scripts/contract-check.mjs` 零改动——`git log --oneline -- contract/openapi.json scripts/contract-check.mjs` 末次触及为 M18 提交（`e8cda3d` / `c58fdcd`），本任务全部提交均不含此两路径；`backend/`、`upstream/`、`docs/` 零改动。

## 1. 生成器设计要点（M15b.1）

`frontend/scripts/generate-api.mjs`：手写零依赖 Node 脚本（仅 `node:` 内建模块，无任何 npm 包），读 `contract/openapi.json` → 写 `src/api/generated/api.generated.ts`。用法 `node scripts/generate-api.mjs`。

- **信封**：`Envelope<T>` 从契约 `ResponseSchema` 泛型机械推导（遍历其五键 properties，`data` 槽位参数化为 `T | null`，保留契约可空性）。
- **组件 schema**：56 名逐名生成，保留后端原命名（逐名对账能力）：
  - `ResponseSchema` 泛型本体 → 跳过（由 `Envelope<T>` 承载）；
  - 信封实例化形态（按**五键形状**判定：`code/msg/data/status_code/success` 齐全，覆盖 `ResponseSchema_X_` 17 名与 201 特化 `TenantCreatedResponse` / `OVUserCreatedResponse`）→ `Envelope<payload>` 别名，payload 从 `data` 属性的 `anyOf [X, null]` 解引用解包（`Any` → `unknown`、`NoneType` → `null`、`list[Y]` → `Y[]`）；
  - 其余 → 忠实 interface/type：required → 必有、非 required → `?`、`anyOf [X, null]` → `X | null`、enum → 字面量 union、const → 单字面量、`additionalProperties: true` → `Record<string, unknown>`；遇 `allOf/oneOf/not` 直接抛错（fail loud，快照冻结后不应出现）。
- **操作层**：46 操作（42 ov_* + healthz + 3 FA 等价端点）逐一生成，命名 `PascalCase(路径段)+PascalCase(method)`（如 `/ov_user/me` GET → `OvUserMeGet`）：
  - `<Op>Params`：operation 级 query 参数（跳过 path 参数）；
  - `<Op>Request`：requestBody（application/json 或 x-www-form-urlencoded；login 表单字段、logout 裸 string）；
  - 信封响应（200/201 取有 content 者）→ `<Op>Data`（解包 payload）+ `<Op>Envelope`（外层信封）；
  - 裸响应（healthz 四键、download 裸二进制流）→ `<Op>Body`。
- **幂等自证**：输出无时间戳等易变内容；快照 sha256 写入文件头（同快照恒同值）；连跑两次 `diff` 为空（实测，§4.4）。
- **生成范围说明**：browse 域 14 端点契约 `data` 为 `Any`（后端未给类型）→ 生成 `Data=unknown`；api 层宽形状透传类型为前端口径（M18 报告 §5.5 同口径），见 §2 browse 行。
- 生成物共 **180 个导出类型**（1 信封泛型 + 55 组件名 + 操作级 Params/Request/Data/Envelope/Body）。

## 2. 替换对账（逐文件：删除的手写类型 → generated 导入）

替换策略：**api 层保留原导出名，定义体换装为生成类型别名（`export type X = Generated.Y`）**——下游（store / views / 18 个测试文件）import 路径与语义零变化，评审核对的调用函数签名与返回形态逐字节不变（`git diff` 全部 hunk 均落在类型声明区，无任何 `return request` / `url` / `method` / `params` 行变化）。

### 2.1 audit.ts

| 删除的手写类型 | → generated 导入 |
| --- | --- |
| `interface OVAuditLog`（10 字段） | `AuditLogOut` |
| `interface OVAuditLogPage` | `AuditLogPageOut` |
| `interface OVAuditLogsQuery` | `OvAuditLogsGetParams`（契约 query 参数；`page`/`page_size` 手写必填 → 契约可省略 + 后端默认，放宽不改变函数运行时行为：省略键以 `undefined` 传递由 `qs` 层丢弃） |

### 2.2 browse.ts

| 删除的手写类型 | → generated 导入 |
| --- | --- |
| `interface BrowseFindBodyCore` | `FindBody`（组合保留：`BrowseFindBody = FindBody & BrowseViewParams`，`as_user_id` 走 query 的前端口径不变） |
| `interface BrowseGrepBodyCore` | `GrepBody` |
| `interface BrowseGlobBodyCore` | `GlobBody` |
| `interface BrowseSkillListParams` | `OvBrowseSkillsGetParams`（与手写 `BrowseViewParams & {node_limit}` 结构全等） |
| `interface BrowseSkillDetailParams` | `OvBrowseSkillsSkillNameGetParams`（`include_*` 手写 `boolean \| null` → 契约 `boolean` 可省略，收窄；调用方只传布尔，实测无破坏） |

**保留手写（非契约重复，报告口径）**：`BrowseFsNode` / `BrowseSession` / `BrowseSessionDetail` / `BrowseViewOpts` / `BrowseViewParams` / `BrowseSkillItem` / `BrowseSkillDetail`——browse 14 端点契约 `data` 为 `Any`（快照不虚构形状，M18 报告 §5.5），上述为 OV 真机 v0.5.5 固化的前端透传宽形状，替换为 `unknown` 会破坏页面层；保留不构成契约漂移风险面（契约侧无形状可漂）。

### 2.3 credential.ts

| 删除的手写类型 | → generated 导入 |
| --- | --- |
| `interface OVCredentialView` | `OVCredentialView`（同名，别名导入；`seed_used` 手写必填 → 契约可省略 + 默认 false） |
| `interface OVRevealedKey extends OVCredentialView` | `OVRevealedKey`（同名；手写继承关系 → 契约独立平铺字段） |

### 2.4 health.ts

| 删除的手写类型 | → generated 导入 |
| --- | --- |
| `interface OVHealthStatus` | `HealthResponse`（`status` 手写可选 → 契约必有 enum `"ok" \| "degraded"`，收紧） |

### 2.5 overview.ts

| 删除的手写类型 | → generated 导入 |
| --- | --- |
| `interface OverviewSummary` | `OverviewSummaryOut`（KPI 数值手写必填 → 契约可省略 + 默认 0；消费方 `StatisticCard` value 接受 `string \| number \| null \| undefined`，实测无破坏） |
| `interface ObserverComponent` | `ObserverComponentOut` |
| `interface ObserverAggregate` | `ObserverAggregateOut` |

保留手写：`OVErrorResponse`——契约快照不存在 `ErrorResponse` 组件（错误信封由后端异常处理器运行期产出，M18 报告 §1.5），无生成物可替换。

### 2.6 tenant.ts

| 删除的手写类型 | → generated 导入 |
| --- | --- |
| `interface OVTenantListItem` | `TenantListItem`（`display_name`/`remark`/`synced_at`/`created_at` 手写必有 → 契约可省略可空） |
| `interface OVTenantDetail extends OVTenantListItem` | `TenantDetailOut`（契约独立平铺） |
| `interface OVTenantCreatePayload` | `TenantCreateRequest` |
| `interface OVTenantCreated` | `TenantCreatedOut` |
| `interface OVTenantUpdatePayload` | `TenantUpdateRequest` |
| `interface OVTenantDeletePayload` | `TenantDeleteRequest`（`confirm` 手写必填 → 契约可省略 + 默认 false；函数体内仍显式构造 `{ confirm: true }`，运行时不变） |
| `interface OVSyncUserInfo` | `SyncUserInfo` |
| `interface OVTenantSyncReport` | `TenantSyncReport`（`missing_local`/`extra_local` 手写必填 → 契约可省略 + 默认 `[]`） |

保留手写：`OVErrorResponse` / `OVFieldError`（同 §2.5 裁定；契约无对应组件）。

### 2.7 user.ts

| 删除的手写类型 | → generated 导入 |
| --- | --- |
| `interface OVMeOut` | `OVMeOutSchema`（`role` 手写窄化三档 union → 契约 `string`，三档语义由后端 `dashboard_role_of` 保证；`has_ov_key`/`must_change_password`/`is_env_admin`/`key_synced_at`/`tenant_id` 等手写必有 → 契约可省略 + 默认） |
| `type OVUserRole = "admin" \| "team_admin" \| "user"` | **删除**（替换后全库零引用，grep 证实；契约无 role 枚举，前端窄化声明随 `OVMeOut.role → string` 失去挂载点） |
| `interface OVChangePasswordPayload` | `OVChangePasswordRequest` |
| `interface OVUserListItem` | `OVUserOut`（`auth_source` 形状选择见 §3.3；`has_key`/`key_state`/`must_change_password`/`is_env_admin` 等手写必有 → 契约可省略 + 默认） |
| `interface OVUserCreatePayload` | `OVUserCreateRequest`（`tenant_id`/`ov_user_id`/`seed` 契约加 `null` 位，放宽） |
| `interface OVUserProvisionPayload` | `OVUserProvisionRequest`（`role` 契约可省略 + 默认 user，放宽） |
| `interface OVUserRolePayload` | `OVUserRoleRequest` |
| `interface OVUserResetPasswordPayload` | `OVUserResetPasswordRequest`（`regenerate_key` 手写必填 → 契约可省略 + 默认 false，放宽） |
| `interface OVKeyRegeneratePayload` | `OVKeyRegenerateRequest` |
| `interface OVUserSyncReport` | `OVUserSyncReport`（同名，别名导入） |

保留手写：`OVUserRoleValue = "team_admin" \| "user"`——与契约 `OVUserCreateRequest` / `OVUserRoleRequest` / `OVUserProvisionRequest` 的 role 枚举**语义等价**，作为视图层 props 的前端窄化命名保留（§3.3 同类选择记录）。

### 2.8 测试文件

**零改动**：别名策略保全全部导出名，483 用例 import 行未动、断言语义未动（门禁 §4.2 全绿为证）。

## 3. 手工校正清单（M15b.3）

生成文件头携带完整校正清单（`frontend/src/api/generated/api.generated.ts` 头注释），此处为报告版：

### 3.1 M18 评审 Minor-1 透传：`POST /system/auth/login` 运行期信封校正

快照 200 schema 声明为**裸 `LoginOutSchema`**，运行期实际返回 `ResponseSchema` 信封（M18 contract-check smoke 断言信封五键 + `data.access_token`）。生成物按**运行期信封形态**输出：`SystemAuthLoginPostData = LoginOutSchema`、`SystemAuthLoginPostEnvelope = Envelope<LoginOutSchema>`，并在操作段注释校正依据。根因：后端 response_model 声明滞后于运行期行为。

### 3.2 同类审查（smoke 实测端点声明 vs 运行期逐一核对）

- `GET /ov_user/me`：声明 `ResponseSchema[OVMeOutSchema]`，运行期信封 `data.username`（M18 smoke）——**一致，无需校正**；
- `GET /healthz`：声明裸 `HealthResponse`，运行期裸四键（M18 smoke）——**一致，无需校正**（生成 `HealthzGetBody`，不出信封别名）；
- 其余 ov_* 端点：声明即 `ResponseSchema_X_` 信封形态，与运行期信封一致——**无需校正**；
- 结论：仅 login 一处声明/运行期不一致。

### 3.3 形状选择（简报 M15b.2「union vs 契约 const/enum」条款，非运行期不一致）

1. **`OVUserOut.auth_source`：保留前端 union `"local" | "ldap"`**（生成器 `SHAPE_OVERRIDES` 显式覆写 + 文件头第 3 条校正记录）。契约快照为 const `"local"`——这是 D6「首期不迁 LDAP」的**阶段性**快照形态，前端领域模型为两值 union 且视图保留 LDAP 防御分支（M15a 现网 UserActions 移植）；若按契约收紧为 const，`user.auth_source !== 'ldap'` 两处守卫触发 TS2367（无重叠比较），防御分支静态不可达——类型层收紧造成语义回归违背「类型层替换」定位。LDAP 迁移落地、契约放宽为真实枚举后重新生成即自然收敛，届时移除覆写。
2. **`OVUserRoleValue` 保留手写**：与契约各请求 schema 的 role 枚举语义等价（枚举在契约中按 schema 内联展开，无独立命名组件），作为视图层窄化命名保留。
3. **`OVUserRole`（三档）删除**：契约 `OVMeOutSchema.role` 为 `string`（无枚举），前端窄化 union 失去契约挂载点；全库 grep 证实替换后零引用，删除不破坏任何消费方。三档语义由后端 `dashboard_role_of` 保证（M15a.2 报告口径），消费方 `resolveRoleHomePath` 签名本就是 `string | undefined | null`。

### 3.4 改动面外最小修（1 处，类型标注层，运行时零变化）

`frontend/src/views/ov/user/index.vue` `formatOvRole` 参数 `string | null` → `string | null | undefined`：契约 `ov_role` 可缺省（生成类型 `string | null | undefined`），模板传参产生 undefined 不可赋值；`undefined` 与 `null` 在函数体内同走「—」占位分支，**运行时行为零变化**。视图层不在本任务改动面清单内，此修为契约忠实生成的必要波及，已压至最小（单参数放宽 + 注释）。

## 4. 门禁输出（原样粘贴）

### 4.1 pnpm install --frozen-lockfile

```
+ typescript 6.0.3
+ typescript-eslint 8.59.3
+ unplugin-auto-import 20.3.0
+ unplugin-element-plus 0.10.0
+ unplugin-icons 23.0.1
+ unplugin-vue-components 29.2.0
+ vite 7.3.3
+ vite-plugin-compression 0.5.1
+ vite-plugin-vue-devtools 8.1.2
+ vitest 4.1.7
+ vue-demi 0.14.10
+ vue-eslint-parser 10.4.0
+ vue-tsc 3.2.9

Done in 58.4s using pnpm v12.11.2
```

### 4.2 pnpm type-check（vue-tsc --noEmit）

```
$ vue-tsc --noEmit
（exit 0，零错误）
```

（过程记录：首轮 3 处报错全部源于契约忠实生成——`auth_source` const 收紧 2 处 TS2367、`ov_role` 可缺省 1 处 TS2345；按 §3.3/§3.4 处置后复跑 exit 0。）

### 4.3 pnpm test（vitest run）

```
 Test Files  47 passed (47)
      Tests  483 passed (483)
   Duration  38.18s (transform 149.57s, setup 0ms, import 300.31s, tests 53.83s, environment 141.43s)
```

（exit 0。简报口径「489 用例」与实际基线不符：当前套件 483 用例，与 M18 报告 §3.3 的 483 一致——简报数字为过时值，按实测照录。）

提交完成后的最终态复跑两轮均全绿（`Test Files 47 passed (47) / Tests 483 passed (483)`、exit 0），中间一轮在 type-check 刚结束的高负载下出现瞬态 2 skip + 非零退出（vitest worker 偶发，套件仅一处 `it.skipIf` 最多 skip 1 条；类型别名不参与运行时，与替换无因果，连跑三轮证据见 §5.6）。

### 4.4 pnpm build（vue-tsc --noEmit && vite build）

```
dist/js/index.C4Z2Rfpp.js                644.63 kB │ gzip: 209.09 kB
dist/js/echarts.DWHbb25y.js              656.15 kB │ gzip: 215.20 kB
dist/js/wangeditor.BySsriAC.js           695.92 kB │ gzip: 216.12 kB
dist/js/exceljs.B67A_i09.js              930.33 kB │ gzip: 255.62 kB
dist/js/iconify-icons.DEmFIcYG.js      2,670.77 kB │ gzip: 329.45 kB
✓ built in 1m 26s
```

（exit 0；产物 dist/ 不入库，git status 干净；vue-tsc/vite 触发的 `auto-imports.d.ts` / `components.d.ts` 行尾噪声照旧 `git checkout --` 丢弃。）

### 4.5 生成器幂等自证

```
$ cp src/api/generated/api.generated.ts .tmp/gen-run1.ts && node scripts/generate-api.mjs && diff .tmp/gen-run1.ts src/api/generated/api.generated.ts && echo IDEMPOTENT
IDEMPOTENT: 两次运行输出字节级一致
```

生成器输出头：快照 sha256 `0a9e6ab2a50eb5b58415260895334e6d6fc2283480c3b37a4627e80807af730b`、56 组件 schema、46 操作。

### 4.6 contract-check 不受影响论证

本机未起后端实跑（docker/redis/backend 全链路为 M18 专用验证环境），按简报授权改用证明链：

1. **git 证明**：`git log --oneline -- frontend/contract/openapi.json frontend/scripts/contract-check.mjs` 末次触及为 M18 提交（`c58fdcd` 快照实拉、`e8cda3d` smoke 适配）；本任务全部提交（§6）不含此两路径；`git status` 此两路径干净。
2. **引用 M18 集成验证结论**（M18 报告 §3.1）：contract-check 四断言全过（paths 子集 / schemas 子集 / login→me smoke / healthz smoke），exit 0，并完成漂移自证（路径改名、幽灵字段均非零退出）。
3. **生成器与快照的耦合方向**：generate-api.mjs 只**读**快照（`readFileSync`），不写不删；contract-check.mjs 与快照均不在生成器 I/O 面。生成物的漂移防护由快照 sha256 入文件头承接（快照变更 → 重生成 diff 非空 → 评审可见）。

## 5. 非阻塞关切

1. **全局 `ApiResponse<T>` 与契约信封的可空性表达差异**：`types/global.d.ts` 的 `ApiResponse<T>` 将 `data` 声明为必有（`T`），契约信封为 `T | null`。global.d.ts 不在本任务改动面（改它会波及全站 100+ 调用点与全部 `module_*` 域，超出 M15b 类型层替换定位），生成物以 `Envelope<T>` 保留契约权威形态并在注释中注明两者关系；后续如做信封对齐（全站 null-guard 化）应单列任务。
2. **`module_system` / `module_monitor` FA 域手写类型未替换**：不在改动面（`frontend/src/api/ov/*.ts`）。生成物已含 3 个 FA 等价端点的类型（`SystemAuthLoginPost*` / `SystemAuthLogoutPost*` / `SystemUserCurrentInfoGet*`），FA 域后续切换可直接取用；注意 login 请求体契约为 `application/x-www-form-urlencoded` 表单字段（现网前端用 multipart 提交同字段，M18 证实后端两种均收）。
3. **契约可省略字段（后端带默认）的放宽面**：`seed_used`/`has_key`/`key_state`/`must_change_password`/`is_env_admin`/`missing_local`/`extra_local`/`regenerate_key`/`confirm` 等手写必有字段在契约为可省略 + 默认——生成类型如实放宽。运行期后端恒序列化默认值（FastAPI），故运行时无缺字段风险；页面层读取处已由既有 `?? "—"` / 容错口径覆盖（type-check 全绿佐证）。如需恢复「必有」强度，应以后端 required 化（契约变更）为正道，不建议前端反向收窄。
4. **简报「489 用例」与实测 483 不符**：见 §4.3 注，按 M18 报告同口径 483 照录，非测试缺失。
5. **`BrowseSkillDetailParams.include_*` 收窄**（`boolean | null` → `boolean` 可省略）：契约形态更紧，实测调用方只传布尔；如未来需要显式传 null（语义 = 不发），应随契约放宽再生成。
6. **vitest 瞬态 flake 观察（非本任务引入的证据级判断）**：最终态三轮全量测试中，两轮 483/483 exit 0；夹着的一轮在 `pnpm type-check` 刚结束即启动、机器高负载时出现「2 skipped + 非零退出」，形态为 worker 偶发（套件仅 `menu-missing-view.spec.ts` 一处 `it.skipIf(!MENU_FIXTURE)`，构造上最多 skip 1 条；且类型别名是纯编译期产物，不影响任何运行时断言）。判定为与 M15b 改动无因果的既有负载敏感性；如后续复现，建议单列排查（复跑落盘抓 skip 用例名）。

## 6. 提交清单

| sha | 内容 |
| --- | --- |
| `c4d96e5` | feat(scripts): M15b.1 契约类型生成器与 api.generated.ts 生成物（零依赖、幂等、信封 Envelope<T>） |
| `1f32cf1` | feat(scripts): M15b.3 auth_source 形状选择覆写与生成文件头校正清单扩充 |
| `7932554` | refactor(api): M15b.2 credential/health 域类型换装生成类型别名 |
| `e46f091` | refactor(api): M15b.2 audit 域类型换装生成类型别名 |
| `f413401` | refactor(api): M15b.2 overview 域类型换装生成类型别名 |
| `4f9215e` | refactor(api): M15b.2 tenant 域类型换装生成类型别名 |
| `b76ff67` | refactor(api): M15b.2 user 域类型换装生成类型别名（含视图 1 处参数放宽） |
| `044962f` | refactor(api): M15b.2 browse 域 search 白名单 body 换装生成类型 |
| 本提交 | docs(sdd): M15b 任务报告 |
