# Task M17 报告：前端测试终局对照审计与缺口补齐

- 日期：2026-12-13
- 状态：**DONE_WITH_CONCERNS**（审计收敛、测试缺口补齐、四件套全绿；2 条行为缺口按纪律不动实现、报控制器裁定，见 §5）
- 工作树：`D:\python-workspace\openviking_dashboard\.claude\worktrees\agent-ae98c769f46eb23d0`（开工硬检查通过：非控制器工作区）
- 基点：接手时 HEAD `c4f12af`，按指令 `git merge 390498a --no-edit` fast-forward 对齐后开工
- 分支：`worktree-agent-ae98c769f46eb23d0`（未 push）
- 提交：
  - `3fb7e6b` `docs(frontend): M17.1 终局映射审计表初稿——现网 23 spec 220 块用例逐条映射（4 测试缺口待补、2 行为缺口待裁定）`
  - `5a40a9d` `test(frontend): M17.2 补齐终局审计缺口四例——登录账密错误保留用户名不落 token、顶栏用户菜单修改密码入口、请求层 Authorization 头两条（对应现网 LoginPage/AppLayout/client.test 对应用例）`
  - 终稿提交：审计表终稿（缺口落 sha、终局核对记录）+ 本报告

## 0. 状态与基点

见上。审计产物：`frontend/src/__tests__/M17-AUDIT.md`（23 个现网 spec 逐文件、220 个 it/test 块逐条映射表 + 清单外 LdapConfigPage 5 例的跳过记录 + 缺口台账 + 终局核对记录）。

## 1. 审计结论摘要

现网 24 spec 中剔除 LDAP 页（R-2）后 23 个 spec 全量枚举：**220 个 it/test 块（it.each 展开后 232 个运行时用例）**，逐条映射到 FA 侧 47 文件（审计时基线 483 用例）。

| 类别 | 块数 | 运行时用例 | 说明 |
| --- | --- | --- | --- |
| 已覆盖 | **209** | 221 | 含合并判定（现网 N 条 → FA 1 条，均给等价性论证）与 4 条本任务补齐的测试缺口 |
| 跳过（D6/R-2） | 7 | 7 | client.test LDAP bind 401 ×1、ChangePasswordPage LDAP hint ×1、LoginPage bind modal ×3、UserActions LDAP 行隐藏 ×1、UserListPage ldap_enabled ×1 |
| 不适用 | 2 | 2 | client.test token override（FA 请求层无 override 参数）、204→null（FA 契约删除端点返回 200 信封，无 204 形态） |
| 行为缺口（报控制器裁定） | 2 | 2 | AppLayout 超管无修改密码入口、ChangePasswordPage 超管仅 .env 提示（见 §2/§5） |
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

### 2.2 行为缺口（2 条，按纪律不动实现，报控制器裁定）

| 现网行为 | FA 现状 | 位置 |
| --- | --- | --- |
| AppLayout「超管账号不提供修改密码入口（密码仅可经 .env 轮换）」 | `FaUserMenu.vue` 的修改密码入口无 `is_env_admin` 门控，超管可见可点（改密后端行为与现网一致的拒绝语义下，入口属多余 UI 通道） | `frontend/src/layouts/fa-header-bar/widgets/FaUserMenu.vue:59` |
| ChangePasswordPage「超管账号进入改密页仅显示 .env 提示，不提供表单」 | 改密页无 `is_env_admin` 分支，表单对超管照常渲染（数据可用：`OVMeOut.is_env_admin` 字段已在 M12 落盘） | `frontend/src/views/ov/change-password/index.vue` |

裁定备选供参考：A 按 01 AUTH-3 口径补两处 `is_env_admin` 分支（入口隐藏 + 页面 .env 提示卡），并补 2 条用例（审计表 §8-2/§9-6 转「已覆盖」）；B 维持现状、在审计表标「口径差异（已记录）」。属实现改动（M12 交付面的补漏），非本任务「测试缺口」范畴，故不自行实施。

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

1. **两条行为缺口待控制器裁定**（§2.2）：超管修改密码入口门控与改密页 .env 提示分支。FA 实现面无对应行为，按「不得自行加业务功能」纪律未动实现；备选 A/B 已给出。
2. **改密成功落点差异（口径差异，已记录）**：FA 改密成功回登录页 vs 现网跳角色落地页。根因是 FA 后端改密成功吊销全部在线会话（DEC M6 口径，会话吊销后停留应用内必然 401 回登录）；若评审认为需对齐现网观感，需后端先改会话吊销语义，超出 M17 边界。
3. **合并判定的两处说明**：token-store 3 条 CRUD 用例并入 user-store-ov-me 的 login/resetAllState token 断言（FA token 生命周期收窄为登录写入/登出清除两路径，论证见审计表 §6）；client.test「200 解析为 JSON」并入全部 ov-*-api 信封断言。若评审要求独立断言可低成本补，未补以避免用例冗余。
4. **AsUserBar 缺 username 过滤**（M14b 已记录）：简报明文从严，与现网空标签行为有一处微小差异，非本任务引入。
5. **提示通道类口径差异**（改密失败、账密错误等）：FA 全局 toast（OV 静默豁免清单/FA 系统域）vs 现网页面内展示/antd message——文案均为后端原文，通道差异已逐条标注在审计表对应行。
