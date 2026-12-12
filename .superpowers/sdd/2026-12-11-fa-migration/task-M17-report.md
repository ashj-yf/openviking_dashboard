# Task M17 报告：前端测试终局对照审计与缺口补齐

- 日期：2026-12-13
- 状态：**DONE_WITH_CONCERNS**（审计收敛、测试缺口补齐、四件套全绿；2 条行为缺口按纪律不动实现、报控制器裁定，见 §5）
- 工作树：`D:\python-workspace\openviking_dashboard\.claude\worktrees\agent-ae98c769f46eb23d0`（开工硬检查通过：非控制器工作区）
- 基点：接手时 HEAD `c4f12af`，按指令 `git merge 390498a --no-edit` fast-forward 对齐后开工
- 分支：`worktree-agent-ae98c769f46eb23d0`（未 push）
- 提交：
  - `3fb7e6b` `docs(frontend): M17.1 终局映射审计表初稿——现网 23 spec 220 块用例逐条映射（4 测试缺口待补、2 行为缺口待裁定）`
  - `5a40a9d` `test(frontend): M17.2 补齐终局审计缺口四例——登录账密错误保留用户名不落 token、顶栏用户菜单修改密码入口、请求层 Authorization 头两条（对应现网 LoginPage/AppLayout/client.test 对应用例）`
  - `3edb0ff` `docs(frontend): M17.3 终局核对收口——审计表终稿（缺口落 sha 5a40a9d、终局核对 487 全绿）与任务报告`
  - `ff27f58` 补齐轮（控制器裁定备选 A）：`fix(frontend): M17 补齐轮——超管账号禁改密 parity……`（见文末「补齐轮」节）

## 0. 状态与基点

见上。审计产物：`frontend/src/__tests__/M17-AUDIT.md`（23 个现网 spec 逐文件、220 个 it/test 块逐条映射表 + 清单外 LdapConfigPage 5 例的跳过记录 + 缺口台账 + 终局核对记录）。

## 1. 审计结论摘要

现网 24 spec 中剔除 LDAP 页（R-2）后 23 个 spec 全量枚举：**220 个 it/test 块（it.each 展开后 232 个运行时用例）**，逐条映射到 FA 侧 47 文件（审计时基线 483 用例）。

| 类别 | 块数 | 运行时用例 | 说明 |
| --- | --- | --- | --- |
| 已覆盖 | **211** | 223 | 含合并判定（现网 N 条 → FA 1 条，均给等价性论证）与 6 条本任务补齐的缺口（4 条测试缺口 + 2 条行为缺口，行为缺口经控制器裁定按备选 A 补齐，见文末「补齐轮」） |
| 跳过（D6/R-2） | 7 | 7 | client.test LDAP bind 401 ×1、ChangePasswordPage LDAP hint ×1、LoginPage bind modal ×3、UserActions LDAP 行隐藏 ×1、UserListPage ldap_enabled ×1 |
| 不适用 | 2 | 2 | client.test token override（FA 请求层无 override 参数）、204→null（FA 契约删除端点返回 200 信封，无 204 形态） |
| 行为缺口 | 0 | 0 | 原报 2 条，控制器裁定备选 A 后已在补齐轮补齐（审计表 §8-2/§9-6） |
| （清单外）LdapConfigPage | 5 | 5 | 全部跳过（R-2：D6 裁决不迁 LDAP 页） |

口径差异记录在案（FA 行为已由测试锁定、非缺口）：改密成功落点（FA 回登录页，DEC M6 改密吊销全部会话契约 vs 现网跳角色落地页）、401 处理（FA 静默续期 + redirectToLogin vs 现网清 token + authExpired 事件）、admin × credentials:view（M15a 已记录）、422 字段挂载（M15a.4② 已闭环 M13a 关切 1）。

映射底账：M13a/M13b/M13c/M14a/M14b/M14c/M15a 七份报告对照节（控制器工作区只读参考）+ M12 报告（无用例级对照表，ChangePassword/LoginPage 域为本任务独立核对）。审计方法：底账表 → 逐条打开 FA spec 读断言体确认（重点核实了 M12/M15a 域与七份报告标注「等价调整/合并/架构差异」的条目；页面域 1:1 移植条目经用例名全量比对 + 抽样断言体核实——审计防抖用例、审计「回到第 1 页」用例、凭证重签用例、Authorization 头与登录失败路径均已打开确认）。

## 2. 缺口清单与补齐提交映射

### 2.1 测试缺口（4 条，全部补齐，提交 `5a40a9d`）

| 现网用例 | FA 补齐用例 | 文件 |
| --- | --- | --- |
| LoginPage「账密错误时展示统一文案、保留用户名且不写入 token」 | 「账密错误时展示统一错误提示、保留用户名且不写入 token（现网 LoginPage 对应用例）」——真实 userStore.login 在 AuthAPI 即被 HttpError 拒绝：无视图兜底通知、用户名在表单重挂后保留、token 未落 store 与 localStorage、不置登录态与门禁 | `src/__tests__/login-view.spec.ts` |
| AppLayout「普通账号包含修改密码入口」 | 新文件 ov-user-menu.spec.ts：「普通账号的用户菜单包含修改密码入口，点击跳转 /change-password」——挂载 FaUserMenu（ElPopover 内联桩展开菜单项），断言入口渲染 + 点击导航 | `src/__tests__/ov-user-menu.spec.ts`（新增） |
| client.test「存在 token 时附带 Authorization: Bearer 头」 | http-error-message「存在 token 时请求自动携带 Authorization: Bearer 头」——真实拦截器 adapter 捕获请求头 | `src/__tests__/http-error-message.spec.ts` |
| client.test「无 token 时不发送 Authorization 头」 | http-error-message「无 token 时不发送 Authorization 头」 | 同上 |

### 2.2 行为缺口（2 条，控制器裁定备选 A，补齐轮已落地）

| 现网行为 | FA 补齐 | 位置 |
| --- | --- | --- |
| AppLayout「超管账号不提供修改密码入口（密码仅可经 .env 轮换）」 | FaUserMenu 按 `ovMe.is_env_admin` v-if 门控（判定源 /ov_user/me，与现网 me?.is_env_admin 同源）+ 超管形态用例 | `frontend/src/layouts/fa-header-bar/widgets/FaUserMenu.vue` |
| ChangePasswordPage「超管账号进入改密页仅显示 .env 提示，不提供表单」 | 改密页 `is_env_admin` 分支（仅 warning Alert，文案逐字现网 `changePassword.envAdminHint`）+ 超管形态用例 | `frontend/src/views/ov/change-password/index.vue` + `langs/ov/change-password.{zh,en}.json` |

详见文末「补齐轮」节（裁定理由、实现口径、门禁输出、逐文件改动面）。

## 3. 门禁输出（补齐提交 `5a40a9d` 上原样）

```
$ cd frontend && pnpm install --frozen-lockfile
✓ Lockfile passes supply-chain policies (verified 16h ago)
Lockfile is up to date, resolution step is skipped
Done in 222ms using pnpm v12.11.2

$ cd frontend && pnpm run type-check
$ vue-tsc --noEmit
（无输出，exit 0）

$ cd frontend && pnpm test
$ vitest run

 Test Files  48 passed (48)
      Tests  487 passed (487)
   Start at  07:09:41
   Duration  34.45s (transform 111.53s, setup 0ms, import 258.39s, tests 53.27s, environment 132.37s)

$ cd frontend && pnpm run build
✓ built in 1m 1s
（exit 0）
```

用例总数对比：M15a 后基线 47 文件 / 483 用例 → **48 文件 / 487 用例**（本任务 +1 文件 ov-user-menu.spec.ts、+4 用例）。TDD 证据：login-view 新用例首跑验证了真实行为（用户名在 formKey 重挂后保留、HttpError 不触发兜底通知——测试与实现均既有、断言咬合）；ov-user-menu 首跑暴露 memory router 未先 push 导致 isReady 挂起（测试基建修正，同 login-view 写法后转绿）。

零改动确认：`git status` 干净（d.ts 行尾噪声已 `git checkout --` 丢弃）；`frontend/contract/`、`frontend/scripts/contract-check.mjs`（M18 冻结）零改动；`backend/`、`upstream/`、`docs/` 零改动；改动面仅 `frontend/src/__tests__/` 3 文件（2 改 1 增）+ M17-AUDIT.md + 本报告。

## 4. 两项裁定确认

- **R-1 不引入 MSW（确认）**：审计全程未发现 vi.mock 模式下无法模拟的场景。现网 MSW 的三类用途均有等价物——请求捕获/注入 → 模块级 `vi.mock` 替身（DEC-056）；拦截器真实行为 → http-error-message 的自定义 axios adapter（请求真实穿过拦截器）；原生 fetch → `vi.stubGlobal`。契约层防护由 M18 contract-check 独立承担，两层足够。无需上报新场景。
- **R-2 LDAP 页用例剔除（确认）**：`LdapConfigPage.test.tsx` 5 例全部跳过（审计表 §24）；散落在其余 spec 的 7 条 LDAP 依赖用例亦逐条标注跳过（D6），其中 role-home-perm-matrix 已把「M9 种子不含 ldap 权限点」落为护栏断言。

## 5. 非阻塞关切/遗留

1. ~~两条行为缺口待控制器裁定~~ **已消除（补齐轮）**：控制器裁定按备选 A 补齐，见文末「补齐轮」节。
2. **改密成功落点差异（口径差异，已记录）**：FA 改密成功回登录页 vs 现网跳角色落地页。根因是 FA 后端改密成功吊销全部在线会话（DEC M6 口径，会话吊销后停留应用内必然 401 回登录）；若评审认为需对齐现网观感，需后端先改会话吊销语义，超出 M17 边界。
3. **合并判定的两处说明**：token-store 3 条 CRUD 用例并入 user-store-ov-me 的 login/resetAllState token 断言（FA token 生命周期收窄为登录写入/登出清除两路径，论证见审计表 §6）；client.test「200 解析为 JSON」并入全部 ov-*-api 信封断言。若评审要求独立断言可低成本补，未补以避免用例冗余。
4. **AsUserBar 缺 username 过滤**（M14b 已记录）：简报明文从严，与现网空标签行为有一处微小差异，非本任务引入。
5. **提示通道类口径差异**（改密失败、账密错误等）：FA 全局 toast（OV 静默豁免清单/FA 系统域）vs 现网页面内展示/antd message——文案均为后端原文，通道差异已逐条标注在审计表对应行。

## 补齐轮（控制器裁定备选 A：按现网行为补齐两条行为缺口）

- 裁定内容：现网行为是需求红线——① AppLayout 超管账号不提供修改密码入口；② ChangePasswordPage 超管仅显示 .env 提示不提供表单。FA `is_env_admin` 字段已存在（OVMeOut，M12 落盘），缺口是 UI 门控分支缺失，属 parity 缺口修复而非新功能。
- 开工自查：`git status` 干净，HEAD `3edb0ff` ✓。

### 缺口 ①：FaUserMenu 超管隐藏修改密码入口

- 实现：`frontend/src/layouts/fa-header-bar/widgets/FaUserMenu.vue`——新增 `isEnvAdmin` computed（`userStore.ovMe?.is_env_admin === true`，判定来源 /ov_user/me，与现网 me?.is_env_admin 同源），修改密码入口 `<li>` 加 `v-if="!isEnvAdmin"`（对齐现网 `buildUserMenu` 的 `if (!isEnvAdmin) unshift` 语义）；「退出登录」不受影响（现网超管菜单仅保留 logout）。守卫在进入 Layout 页面前已加载 ovMe（登录流程/首导航 /ov_user/me），渲染时判定即正确。
- 用例：`ov-user-menu.spec.ts` 补「超管账号（is_env_admin=true）不提供修改密码入口，仅保留退出登录」（双向断言：入口隐藏 + 注销仍在）；既有普通账号用例显式设 `is_env_admin=false`（双向另一侧）。

### 缺口 ②：改密页超管仅显示 .env 提示

- 实现：`frontend/src/views/ov/change-password/index.vue`——新增 `isEnvAdmin` computed；`isEnvAdmin` 时副标题与强制告警不渲染、ElForm（含提交与退出出口）不渲染，改为仅渲染 warning ElAlert（`data-testid="env-admin-hint"`）；标题固定「修改密码」（现网超管卡片标题口径）；对齐现网 `if (me?.is_env_admin) return Card(Title + Alert)` 分支。
- 文案：`frontend/src/locales/langs/ov/change-password.zh.json` 新增 `envAdminHint`，值逐字现网「超管账号密码仅可通过 .env 配置修改，修改后重启服务生效」；en 自译（M13p 约定）。各 +1 行，无既有 key 改动。
- 用例：`change-password-view.spec.ts` 补「超管账号（is_env_admin=true）仅显示 .env 提示，不渲染改密表单」（断言标题、提示逐字文案、无三个密码字段/提交/退出按钮、无强制告警）；helper 扩展 `isEnvAdmin` 参数；普通用户形态照常由既有 12 例回归覆盖（双向另一侧）。

### 补齐轮门禁输出（原样）

```
$ cd frontend && pnpm install --frozen-lockfile
✓ Lockfile passes supply-chain policies (verified 16h ago)
Lockfile is up to date, resolution step is skipped
Done in 152ms using pnpm v12.11.2

$ cd frontend && pnpm run type-check
$ vue-tsc --noEmit
（无输出，exit 0）

$ cd frontend && pnpm test
$ vitest run

 Test Files  48 passed (48)
      Tests  489 passed (489)
   Start at  07:17:26
   Duration  32.71s (transform 98.21s, setup 0ms, import 235.90s, tests 61.28s, environment 122.98s)

$ cd frontend && pnpm run build
✓ built in 48.48s
（exit 0）
```

用例总数：487 → **489**（补齐轮 +2：超管菜单形态、超管改密形态各 1；普通形态双向断言由既有用例显式化承载）。

### 补齐轮改动面（逐文件）

| 文件 | 类型 | 说明 |
| --- | --- | --- |
| `frontend/src/layouts/fa-header-bar/widgets/FaUserMenu.vue` | 修改（+5 行） | 缺口 ① 实现：isEnvAdmin computed + 入口 v-if 门控 |
| `frontend/src/views/ov/change-password/index.vue` | 修改（+18/−8 行） | 缺口 ② 实现：is_env_admin 分支（仅提示无表单）+ 标题口径 |
| `frontend/src/locales/langs/ov/change-password.zh.json` | 修改（+1 行） | `envAdminHint` 逐字现网文案 |
| `frontend/src/locales/langs/ov/change-password.en.json` | 修改（+1 行） | `envAdminHint` 英文自译 |
| `frontend/src/__tests__/ov-user-menu.spec.ts` | 修改（+31/−6 行） | 超管用例 + 普通用例显式 is_env_admin=false |
| `frontend/src/__tests__/change-password-view.spec.ts` | 修改（+33/−3 行） | helper 扩展 + 超管改密形态用例 |
| `frontend/src/__tests__/M17-AUDIT.md` | 修改 | §0/§8-2/§9-6/§25/§26 同步为已覆盖（补齐轮提交 sha） |
| `.superpowers/sdd/2026-12-11-fa-migration/task-M17-report.md` | 修改 | 本「补齐轮」节 |

冻结面复核：`frontend/contract/`、`frontend/scripts/contract-check.mjs` 零改动；`backend/`、`upstream/`、`docs/` 零改动。审计表两条对应行（§8-2/§9-6）与总账（§0：已覆盖 211 / 行为缺口 0）已同步。

## 定向小修轮（评审 Approved 后，M1/M2/M3）

评审：`task-M17-review.md`（0C/0I/4Minor，Approved）。控制器裁定做一轮定向小修后收账；M4（登录失败统一文案为分件组合等价）按评审建议维持现状记录备查。开工自查：`git status` 干净，HEAD `095a84a` ✓。

### M1 拦截器网络兜底文案对齐现网（红线项）

- 现网口径：`client.ts` `NETWORK_MESSAGE = "网络异常，请稍后重试"`。FA 拦截器 "Network Error" 分支原为框架既有文案「网络连接错误，请检查您的网络设置」。
- 实现：`frontend/src/utils/http/index.ts` 该分支改为现网逐字（+注明 M17 对齐来源注释）。grep 全量排查：该文案在 FA 侧共 3 处（拦截器实现 1 处 + http-error-message.spec 断言 2 处），一并更新；FA 系统页共用同一拦截器、现网无对应页面无 parity 诉求，统一现网文案。FA 下载路径（contentDownload）此前已逐字复刻现网文案，未动。
- 用例：`http-error-message.spec.ts` 两处断言更新为「网络异常，请稍后重试」（「网络错误给出网络提示」+「OV 域网络错误静默」）；审计表 §3-12 同步为「已对齐（提交 sha）」。

### M2 非强制态表单渲染直接断言（评审收紧 1 行）

- `change-password-view.spec.ts`「非强制改密态不渲染告警」用例补 4 行直接断言：三密码字段 + 提交按钮存在——现网「local 用户表单照常渲染」合并判定的断言落点补全（此前由 v-if 结构与强制态回归间接保证）。

### M3 healthRequest 401 不清 token 直接用例

- `ov-health-endpoint.spec.ts` 新增「即使 401 也不清 token、无任何会话失效副作用」：对位现网 client.test 断言形态（seed token → 401 → rejects → token 原样 → 无过期事件）。FA 等价不变式断言：请求仍不带 Authorization 头、`Auth.getAccessToken()` 与 localStorage 落盘键（`access_token`，utils/auth AUTH_KEYS）原样、仅以 Error 抛出走红点——「不派 authExpired」的 FA 对应物（原生 fetch 不经拦截器，无 401 续期/清 token/redirectToLogin 副作用可达）落为可观察断言。初稿断言 localStorage 键名笔误（`accessToken` → 实际 `access_token`）首跑 RED 后修正转绿。

### 定向小修轮门禁输出（原样）

```
$ cd frontend && pnpm install --frozen-lockfile
✓ Lockfile passes supply-chain policies (verified 16h ago)
Lockfile is up to date, resolution step is skipped
Done in 276ms using pnpm v12.11.2

$ cd frontend && pnpm run type-check
$ vue-tsc --noEmit
（无输出，exit 0）

$ cd frontend && pnpm test
$ vitest run

 Test Files  48 passed (48)
      Tests  490 passed (490)
   Start at  07:49:15
   Duration  50.09s (transform 267.65s, setup 0ms, import 430.03s, tests 80.94s, environment 146.62s)

$ cd frontend && pnpm run build
✓ built in 1m 21s
（exit 0）
```

用例总数：489 → **490**（M3 新增 1 例；M2 为既有用例加断言、M1 为断言更新，计数不变）。

**偶发记录**：首轮全量跑出现 1 次 `fa-table-error.spec.ts` 收集失败（其 2 例计为 skipped，单跑 2/2 通过、全量复跑 490/490 未复现）——并行压力下偶发形态，同 M15a route-invariants 偶发记录口径，与本轮三件改动无交集（该 spec 未被触碰）。

### 定向小修轮改动面（逐文件）

| 文件 | 类型 | 说明 |
| --- | --- | --- |
| `frontend/src/utils/http/index.ts` | 修改（+2/−1 行） | M1：网络兜底文案改现网逐字 + 注释 |
| `frontend/src/__tests__/http-error-message.spec.ts` | 修改（2 处断言） | M1：两处文案断言更新 |
| `frontend/src/__tests__/change-password-view.spec.ts` | 修改（+6 行） | M2：非强制态表单渲染直接断言 |
| `frontend/src/__tests__/ov-health-endpoint.spec.ts` | 修改（+24 行） | M3：401 不清 token 直接用例 + Auth import |
| `frontend/src/__tests__/M17-AUDIT.md` | 修改 | §3-12「已对齐」、§3-13 补 401 用例行、§26 小修轮记录 |
| `.superpowers/sdd/2026-12-11-fa-migration/task-M17-report.md` | 修改 | 本「定向小修轮」节 |

冻结面复核：`frontend/contract/`、`frontend/scripts/contract-check.mjs`、`backend/`、`upstream/`、`docs/` 零改动；d.ts 行尾噪声已丢弃。
