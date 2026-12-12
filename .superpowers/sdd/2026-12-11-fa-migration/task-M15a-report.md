# 任务 M15a 报告：前端收口件（权限门禁 / 健康指示器 / 错误页 / 拦截器与登录收口 / 版本与首屏治理）

- 执行者：M15a 实现者（worktree `agent-a9d59bc151d912b9a`）
- 基线：76fbe17（开工硬检查通过：worktree 位于本 worktree，HEAD 经 `git merge 76fbe17 --no-edit` fast-forward 对齐）
- 状态：**DONE_WITH_CONCERNS**（全部交付项落盘，四门禁全绿；关切见第 9 节，均为非阻塞）

## 1. 提交清单（15 个）

| commit | 交付项 |
| --- | --- |
| bd7e5ac | M15a.5 missing-view 规则去重 + iframe/外链豁免；M15a.8 懒加载视图（glob eager:false） |
| 58abccd / f20802f | M15a.9 packageManager 钉死 pnpm@12.11.2 + lockfile 记录（pnpm 12 将钉死版本写入 packageManagerDependencies，frozen install 已验证） |
| 9c7685c | M15a.6 版本统一 0.1.0；标签标题口径对齐现网静态站点名 |
| c6a7094 | M15a.7 礼花效果移除（DEC-050 ①） |
| f7004bc | M15a.1 OvHealthDot 顶栏健康指示器 |
| 94cf470 / 8ec32e9 / 30e4033 | M15a.2 三档角色首页 + 无权限 403 门禁（后两个为 spec 类型修正） |
| fc0ca29 | M15a.3 错误页文案与行为对齐现网 |
| 00f384c | M15a.4 拦截器与登录收口（五件） |
| a9ad09e | M15a.4a contentDownload FA 信封适配（M10 评审转交） |
| c1c1c01 | M15a.8 首屏分包（echarts 出入口图 + EP 自然分包） |
| 8a58540 | M15a.10 i18n 收口审计 + OV_VIEW_PATHS 一致性用例 |
| f15bbee | components.d.ts 真实信号同步（OvHealthDot 注册、FaFireworksEffect/ElDivider 移除） |

## 2. 测试结论

四门禁全绿：`pnpm install --frozen-lockfile` ✓ → `pnpm type-check` ✓ → `pnpm test` **46 文件 / 480 用例全过** → `pnpm build` ✓（dist 12084 KB）。

用例数实测口径（评审 M1 更正，早前「422 既有 + 58 新增」的粗记不成立）：基线 76fbe17 实测 **401** 用例（400 过 + 1 个既有失败，即第 7 节 menu-missing-view 种子断言，与本次改动无关）→ HEAD **480** → **净增 79**。分解 = 新文件 60（ov-health-dot 7、ov-page-gate-guard 21、ov-error-pages 6、role-home-perm-matrix 20、route-loader-lazy-views 6）+ 既有文件扩展 19（http-error-message 31→44 = **+13**、menu-missing-view 7→10 = **+3**（重写 iframe 用例 + helper 单测）、user-store-ov-me 7→9 = **+2**、login-view 3→4 = **+1**、ov-browse-api 24→24 = **净增 0**（重写 3 条 contentDownload 信封断言，用例数不变））。

新增 spec 文件：`ov-health-dot.spec.ts`、`role-home-perm-matrix.spec.ts`、`ov-page-gate-guard.spec.ts`、`ov-error-pages.spec.ts`、`route-loader-lazy-views.spec.ts`（含 M15a.10 的 OV_VIEW_PATHS 用例）。

## 3. 交付项摘要

- **M15a.1**：`src/api/ov/health.ts`（原生 fetch 直取裸 JSON；公开端点不带 token，不动信封解包）+ `src/components/ov/OvHealthDot.vue`（30s 轮询、失败不立即重试、三态判定与文案逐字 parity、8px 圆点 + Tooltip + role=img/aria-label）+ fa-header-bar 左区首元素挂点（现网 AppLayout 顶栏最左的对应位）。
- **M15a.2**：`src/utils/role-home.ts`（homePathFor parity）；守卫 `/` 与已登录访问 `/login` 按角色重定向（login 分支改跳 `/` 以先加载 OV 身份）；menuStore 首页路径按角色解析（toHome / 侧栏首页 / 错误页「返回首页」）；无权限 403 门禁 `resolveNoPermissionRedirect`——已知 OV 页面（OV_VIEW_PATHS 全集含 `/tenants/:id` 参数形态）+ 当前菜单无此路由 → `/403`，首导航（handleDynamicRoutes）与已注册态（守卫后置门禁）双重生效；未知路径交 catch-all 404，不再回退首页；`validatePath` 旧回落机制移除。
- **M15a.3**：403/404 文案逐字对齐（标题/副文/按钮；404 副文动态路径）；FaException 增可选 `code`（大号异常码 + 标题行，对齐 antd Result 层级）与 `show-back`（403/404 只留「返回首页」）；401/500 不变；exceptionPage.403/404 文案重写（en 同步）。M12 裁决 d 保持：错误页不豁免改密门禁（用例锁定）。
- **M15a.4**：①401 单次重放上限（DEC-051，`replayedAfter401` 标记，直接重放与队列重放均占用额度，重放后的第二个 401 走 redirectToLogin）；②422 信封 data 挂载（最终分支 HttpError 补 `{ data }`，一行级）；③OV 域全局错误 toast 消重（`isOvSilentError` 按 URL 前缀分流，`/ov_*` 静默，豁免 `/ov_user/me` 与 `/ov_user/change-password`，FA 系统域不变）。**选择理由**：备选方案是请求级 opt-out（各 OV 接口调用点逐个声明静默标记）——该方案需逐接口改造调用面，且 `src/api/ov/` 既有模块签名与类型在本任务冻结不改，逐点改造面大、漏标一处即消重失效；URL 前缀分流单点收敛于拦截器一处，新增 OV 接口自动纳入静默域，豁免清单（me / change-password）显式可审计，故取之；④登录回车防重入（loading 标记提前到任何 await 之前同步置位，密码框回车双路径 submit 只提交一次）；⑤login() 失败回滚（loadOvMe 非 401/403 → resetAllState 回滚 token；401/403 保留由守卫 ovMeLoadFailed 承接）。
- **M15a.4a**：contentDownload 错误解析从 `{detail, ov_status}` 改 FA 信封（msg 即现网 detail 文案口径不变；ov_status 在 `data.ov_status`，DEC-040 兜底文案不变）。
- **M15a.5**：missing-view 规则去重为 `src/router/view-missing.ts` 的 `isViewMissingNode`（MenuProcessor 与 RouteTransformer 共用）；修正 iframe/外链节点不做视图存在性检查（admin 配置的过期 iframe 路径不再被静默丢弃）。
- **M15a.6**：VITE_VERSION / package.json version / 登录页兜底版本统一 0.1.0；useSiteConfig 与 setPageTitle 去掉「{页面} - {站点名}」拼接（现网 document.title 为静态站点名、无路由 setTitle 逻辑），站点名走 normalizeBrandName。
- **M15a.7**：删除 fa-fireworks-effect 目录 + 全局组件注册 + 快速入口礼花弹窗（及其唯一服务方 isDialog 死分支）；useCeremony 保留（顶栏节日滚动文案仍依赖；礼花连发路径自然失效无监听者）。
- **M15a.8**：见第 5 节。
- **M15a.9**：packageManager 钉死 pnpm@12.11.2（lockfile 记录随附，frozen install 验证通过）。
- **M15a.10**：审计全绿（0 缺 key / 0 孤儿 / 0 命名空间冲突）；OV_VIEW_PATHS 11 条 = M9 MENU_REGISTRY 9 页面行 + 静态改密页 + 静态租户详情隐藏页，视图文件全部存在（用例锁定）。

## 4. M15a.2「现网断言 → FA 对应用例」映射表

### HealthDot.test.tsx（3 条）→ `ov-health-dot.spec.ts`

| 现网断言 | FA 用例 |
| --- | --- |
| db 与 OpenViking 均正常时显示绿色与版本 | 「db 与 OpenViking 均正常时显示绿色与版本」（role=img aria-label 同口径） |
| OpenViking 不通但 db 正常时显示黄色降级提示 | 「OpenViking 不通但 db 正常时显示金色降级提示」 |
| 探针网络失败时显示红色且不白屏 | 「探针网络失败时显示红色且不白屏」 |
| （行为补全）db 假→红「本地数据库异常」、version null→「未知」、30s 轮询、失败不立即重试（retry:false）、三态取色 | 4 条补全用例 |

### permissions.test.ts（3 组 it.each）→ `role-home-perm-matrix.spec.ts`

| 现网断言 | FA 用例 |
| --- | --- |
| can("audit:view") × admin/team_admin/user/undefined | checkPerm("ov:audit:query") 同四格（M9 种子 prems 输入） |
| can("overview:view") × 四角色 | checkPerm("ov:overview:summary") 同四格 |
| can("browse:view") × 四角色 | checkPerm("ov:browse:view") 同四格 |
| （矩阵扩展） | 六个页面权限点 × 三角色 + 未登录全矩阵（tenants:manage→ov:tenant:query、users:manage→ov:user:query、credentials:view→ov:credential:view） |

### permissions-guard.test.tsx（4 条）→ `ov-page-gate-guard.spec.ts`

| 现网断言 | FA 用例 |
| --- | --- |
| 普通用户访问仅 admin 区域被送到 /403 | 「user 直接 URL 访问 /tenants/5 重定向 /403」（FA 门禁按菜单即权限，覆盖动态参数形态） |
| team_admin 访问仅 admin 区域被拒绝 | 「team_admin 访问仅 admin 区域（/tenants）被 403」 |
| team_admin 可进入 admin\|team_admin 共享区域 | 「team_admin 可进入共享区域 /overview、/audit-logs」 |
| 平台 admin 无 OV 身份，凭证区域对其关闭 | **口径差异**（见第 9 节关切 1）：FA 用例「已记录口径差异：FA 平台管理员（is_superuser）可进入 /credentials」记录 FA 实际行为 |

### AppRoutes.test.tsx（5 条）

| 现网断言 | FA 用例 |
| --- | --- |
| 未登录访问受保护页面跳转登录页 | 「未登录访问受保护页面跳转登录页」（守卫 `!Auth.isLoggedIn()` → /login） |
| 会话中收到 401 过期事件后跳转登录页并提示 | FA 体系：401 由拦截器 `redirectToLogin` 承接 → `http-error-message.spec`「401 单次重放上限」（断言 redirectToLogin("令牌已过期")）+ `must-change-password-guard.spec`（既有）「/ov_user/me 加载失败（401/403）回登录页」 |
| user 访问 /overview 重定向 /403 | 「user 访问 /overview 重定向 /403」 |
| user 访问 /audit-logs 重定向 /403 | 「user 访问 /audit-logs 重定向 /403」 |
| team_admin 可进入 /overview 与 /audit-logs | 「team_admin 可进入共享区域」it.each |
| （现网 catch-all `*` → NotFoundPage） | 「未知路径渲染 catch-all 404，不误入 403」 |

### 补充行为用例（现网测试之外的 M15a.2/M15a.3 行为）

- 三档角色访问 `/` 落各自首页（3 条）与已登录访问 /login 弹回角色首页（含 OV 身份未预加载路径）；401 加载失败放行 /login 不循环。
- must_change_password=true 时 /403、/404 重定向改密页（M12 裁决 d）。
- menuStore.setMenuList 后 homePath 按角色解析（3 条）——错误页「返回首页」与顶栏 toHome 的落点。
- 403/404 页文案逐字、动态路径、单按钮、返回首页落点（`ov-error-pages.spec.ts` 6 条）。

## 5. M15a.8 分包前后对比

实现方式（按实际引用关系，不新增依赖、功能行为不变）：①视图 glob `eager:false`（逐视图 chunk，菜单导航时拉取；`exists/hasViewComponent` 仅查表 key 不受影响）；②`plugins/index` 不再 re-export echarts（echarts 仅被懒加载视图内的图表组件引用）；③manualChunks 撤销 element-plus 整库单 chunk，交由 Rollup 自然分包。

| 指标 | 分包前（76fbe17 基线） | 分包后 |
| --- | --- | --- |
| dist/ 总体积（du，含 gz/br 预压缩产物） | 11655 KB | 12084 KB（+429KB） |
| 首屏 JS 静态链（entry + 其静态 import，不含 iconify） | **≈2200 KB** | **≈1250 KB**（-43%） |
| —— entry chunk | 454.67 KB | 632 KB（shell 实际引用的 EP 模块内联） |
| —— element-plus 整库 chunk | **911.8 KB（首屏加载）** | 无（自然分包：el-date-picker 92 / el-table-column 72 / el-select 等按需，其余随懒加载视图） |
| —— echarts chunk | **656.15 KB（首屏加载）** | 656 KB 仍在 dist，仅总览/图表页导航时加载 |
| —— route-loader chunk（全部视图单 chunk，登录后首导航加载） | 380 KB | 无（逐视图 chunk） |
| —— vue-vendor | 175.66 KB | 340 KB（共享模块归并） |
| —— iconify-icons（mount 前同步 await，未治理） | 2612 KB | 2612 KB |
| 首屏 JS 静态链（含 iconify） | ≈4810 KB | ≈3870 KB |

- 分包前首屏清单：index(454) + element-plus(912) + echarts(656) + vue-vendor(176) + 内联小依赖 + iconify(2612)。
- 分包后首屏清单：index(632) + vue-vendor(340) + highlight(80) + axios(44) + lodash-es(28) + dompurify(28) + dayjs(20) + async-validator(20) + @sxzz(20) + @floating-ui(20) + qs(16) + @ctrl(16) + mitt(12) + nprogress(12) + iconify(2612)。
- 总体积微增 +429KB：逐视图 chunk 对视图间共享代码的复制开销，换取首屏 -1MB 与按需加载。

## 6. M15a.10 审计明细

- 分域文案 22 个文件（11 域 × zh/en）：消费方 key 全部可解析；**0 孤儿 key**（17 个正则初筛命中全部核实为动态消费：`ovOverview.observerLabels.${component}`、overview constants 的 labelKey、I18nT keypath、browse.ts `translate()` 助手）；**0 命名空间冲突**（loader 强约束 + 既有 spec 双保险）。
- OV_VIEW_PATHS：11 条 = MENU_REGISTRY 页面行 9（/overview、/tenants、/users、/audit-logs、/credentials、/browse/skills、/browse/search、/browse/resources、/browse/sessions）+ 静态 `/change-password` + 静态隐藏 `/tenants/:id`；视图文件全部存在（新增用例锁定清单）。

## 7. 既有失败的就地修正（M15a.10 口径）

`menu-missing-view.spec.ts` 的上游种子用例在 HEAD 上**已经失败**：M9.0（5ab0717）把种子裁剪为「系统 6 页 + 在线用户」，但 M12 写下的断言仍期望 `/monitor/server`、`/monitor/cache` 保留（种子中已无此二行，断言必然失败，与前端代码无关）。本次把期望对齐 M9.0 种子现实（保留清单去掉 server/cache），并按 M15a.5 新规则处理 iframe 豁免相关断言。

## 8. 现网对照物逐条核对记录

- 文案逐字来源：403/404 副文与标题、HealthDot 三态标签、「返回首页」——全部取自简报抄录与 `git show pre-fa-migration:` 原文；`ovBrowseCommon.download*` 文案键沿用 M14b 落盘（口径不变，仅解析形态改信封）。
- 权限矩阵：prems 字符串取自 `backend/app/plugin/ov_rbac.py` 的 `OV_TEAM_ADMIN_ALLOWED` / `OV_USER_ALLOWED`（逐字拷贝进测试夹具并注明来源），非简报记忆转写；role 派生口径与 `dashboard_role_of` 一致。
- `/healthz` 形态：`{status, db, openviking, version}` 裸 JSON（`backend/app/plugin/module_ov_overview/health.py` 核对）。

## 9. 关切清单（非阻塞）

1. **admin × credentials:view 口径差异**：现网 `can("admin","credentials:view") = false`（平台 admin 无 OV 身份）；FA 由 M9 设计（is_superuser 直通，菜单与端点同样放行）为 true。测试以 FA 实际行为落格并在用例名与报告记录；若需对齐现网须后端收口（超出本任务边界）。
2. **iconify-icons 2612KB 仍在首屏 mount 前同步 await**（gzip 320KB）：剩余最大首屏项。治理需「用量子集 + 生成管线 + 防漂移测试」（涉及后端菜单图标集合的收集面），超出本任务「方式自选、不新增依赖」的稳妥边界，建议独立任务。
3. **highlight.js 80KB 在首屏静态链**：`v-highlight` 指令模块静态 import hljs；可改指令内动态 import（微小时序变化），本任务未动。
4. **menuStore 首页路径按角色解析的边界**：若种子对账失效导致某角色菜单缺其角色首页行，toHome/「返回首页」将落到该路径并触发无权限 403 门禁（而非旧 /home 壳页）；种子对账（sync_ov_rbac）保证行存在，风险低。
5. **OV 域网络错误静默后**页面收到普通 `Error`：各 OV 页面既有 `extract*Message` 均已处理非 HttpError 形状（M13a/M13c/M14 落盘），无行为缺口；已用例锁定 `/ov_user/me`、`/ov_user/change-password` 豁免（toast 是其唯一提示出口）。
6. **dist 总体积 +429KB**（逐视图 chunk 复制共享代码）；首屏收益 -~1MB，取舍记录在第 5 节。
7. **fast-enter 的 `isDialog` 类型字段保留**（分支已删、类型未清理）；`festival.ts` 文件头注释仍提及 art-fireworks-effect（纯注释陈旧）。（→ 修复轮 1 已清理，见第 10 节）
8. 登录回车防重入采用「loading 提前置位」方案：校验等待期间按钮短暂呈加载态（毫秒级），不影响任何功能路径（空表单校验失败等既有用例全绿）。

## 10. 修复轮 1（评审 Needs fixes：1 Critical + 4 Minor）

评审报告：`task-M15a-review.md`。三个独立提交：`91e1ba9`（C1）、`8751da8`（M3）、本报告更正提交。

### C1（Critical）：健康探活 URL 断链

- **根因**：后端 `/healthz` 只挂应用根路径（M11 红线 #5，白名单 `WHITE_API_LIST_PATH` 项为裸 `/healthz`，与系统端点刻意不对称），而 `getHealth` 走 axios 实例（baseURL = `/api/v1`）拼出 `/api/v1/healthz`，集成必 404；单测对接口模块整体 `vi.mock`，URL 从未被真实发出，掩盖了该错误。
- **修复三件**：①`src/api/ov/health.ts` 改原生 `fetch("/healthz")` 根路径直连（与现网 `fetch("/healthz")` 对齐），公开端点不带 Authorization 头，透传 AbortSignal；②`vite.config.ts` server.proxy 补 `/healthz` 条目（dev 环境代理到后端根路径）；③新增 `__tests__/ov-health-endpoint.spec.ts` 路径断言用例锁定根路径形态（URL 精确等于 `/healthz`、请求不带 token、AbortSignal 透传、404 抛错），防止回归。
- **TDD 证据**：先写断言用例确认 **RED**——`AssertionError: expected '/api/v1/healthz' to be '/healthz'`（3/3 失败）；修复后 **GREEN**——`Tests  10 passed (10)`（endpoint 3 + ov-health-dot 回归 7）。

### M3（Minor）：陈旧注释与类型残留

`festival.ts` 文件头注释（art-fireworks-effect 提及）与 `useCeremony.ts` 文件头「手动礼花快捷键」段落更新为 M15a.7 移除后的现行口径；`FastEnterBaseItem` 删除无消费方的 `isDialog?: boolean` 残留字段（评审关切 7，非阻塞转已修）。

### M1/M2（报告更正，不改代码）

§2 用例数字改为实测精确值：基线 401（400 过 + 1 既有失败）→ 480 = 净增 79（新文件 60 + 扩展 19；http-error-message 实为 **+13** 非 +16；ov-browse-api 净增 0）；§3 M15a.4③ 补 toast 消重的备选方案对比与选择理由。

### 修复轮门禁输出（2026-12-13 原样）

```
$ pnpm install --frozen-lockfile
✓ Lockfile passes supply-chain policies
Lockfile is up to date, resolution step is skipped
Done in 188ms using pnpm v12.11.2

$ pnpm type-check        （vue-tsc --noEmit，无输出即通过）

$ pnpm test
 Test Files  47 passed (47)
      Tests  483 passed (483)

$ pnpm build
✓ built in 58.05s
```

新增 `ov-health-endpoint.spec.ts`（3 用例），总数 480 → 483。备查：全量跑曾出现 1 次 route-invariants.spec 失败（5286ms，并行压力下超时形态），单独重跑 9/9 通过、全量复跑 483/483 全绿未复现，按偶发记录。
