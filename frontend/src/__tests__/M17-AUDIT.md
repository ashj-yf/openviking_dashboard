# M17 终局映射审计表（现网 23 spec → FA 侧测试）

- 任务：M17 前端测试终局对照审计与缺口补齐
- 审计基点：集成分支 `390498a`
- 现网源：`git show pre-fa-migration:frontend/src/...`（24 个 spec，剔除 `pages/ldap/LdapConfigPage.test.tsx` 后 23 个）
- 判定标准：FA 用例与现网用例**行为等价**（同一用户操作 → 同一可见行为/状态；React→Vue 技术栈差异下的等价交互断言即可，不要求实现逐字同）。合并判定（现网 N 条 → FA 1 条）需给等价性论证。
- 状态四类：`已覆盖` / `缺口（补齐提交 sha）` / `跳过（理由）` / `不适用（理由）`。
- 口径差异 = FA 行为与现网不同但已记录在案（DEC/评审裁定或后端契约差异），在状态列以「已覆盖（口径差异）」标注并汇入报告 §5。

## 0. 总账

| 计数口径 | 现网块（it/test 块） | 现网运行时用例（it.each 展开） |
| --- | --- | --- |
| 现网 23 spec 全部用例 | 220 | 232 |
| 已覆盖（含 6 条本任务补齐的缺口：4 条测试缺口 + 2 条行为缺口，控制器裁定备选 A） | 211 | 223 |
| 跳过（D6 无 LDAP / R-2） | 7 | 7 |
| 不适用 | 2 | 2 |
| 行为缺口 | 0 | 0 |
| （清单外）LdapConfigPage.test.tsx | 5 | 5 → 全部跳过（R-2：D6 裁决不迁 LDAP） |

- 测试缺口补齐 4 条（提交 `5a40a9d`）：现网 LoginPage「账密错误」、AppLayout「普通账号包含修改密码入口」、client.test「存在/无 token 时 Authorization 头」2 条。
- 行为缺口补齐 2 条（控制器裁定备选 A「按现网行为补齐」，提交见 §25/§26）：AppLayout「超管账号不提供修改密码入口」（FaUserMenu 按 `ovMe.is_env_admin` 门控）、ChangePasswordPage「超管账号仅显示 .env 提示，不提供表单」（改密页 is_env_admin 分支，文案逐字现网）。
- 补齐后 FA 侧 48 文件 / 489 用例全绿（审计基线 483 + 补齐轮 6）。

## 1. src/api/browse-fs.test.ts（7 例 → ov-browse-api.spec.ts）

| # | 现网用例 | FA 对应（ov-browse-api.spec.ts） | 状态 |
| --- | --- | --- | --- |
| 1 | fsTree 透传 uri / level_limit / as_user_id | fsTree 透传 uri / level_limit / as_user_id | 已覆盖 |
| 2 | fsLs / fsStat / fsAttrs 透传 uri 与 as_user_id | 同名 | 已覆盖 |
| 3 | contentRead 透传 uri / offset / limit / raw | 同名（raw 仅 true 时发 "true"） | 已覆盖 |
| 4 | contentRead 默认不发 raw / offset / limit | 同名 | 已覆盖 |
| 5 | sessions 四端点透传 as_user_id | sessions 四端点透传 as_user_id，路径参数经 encodeURIComponent（M14b 拆两条 + 转义加固） | 已覆盖 |
| 6 | contentDownload 走原生 fetch：token 仅在 Authorization 头、不进 URL | 走原生 fetch：token 仅在 Authorization Bearer 头、绝不进 URL；返回 Blob（vi.stubGlobal fetch 替 MSW）＋「无代看时 query 只有 uri；未登录时不带 Authorization 头」 | 已覆盖 |
| 7 | contentDownload 错误解析 {detail} 文案（409 无 key） | M15a.4a 错误解析 FA 信封 msg（msg 即现网 detail 文案）＋ msg 缺失消费 data.ov_status ＋ 均缺失回退 HTTP 码/网络异常文案 | 已覆盖（口径差异：错误体形状由现网 {detail, ov_status} 改为 FA 信封，文案口径不变） |

## 2. src/api/browse.test.ts（9 例 → ov-browse-api.spec.ts）

| # | 现网用例 | FA 对应 | 状态 |
| --- | --- | --- | --- |
| 1 | skills() 请求 /api/v1/browse/skills 且不携带 as_user_id | skills() 请求 /ov_browse/skills 且不携带 as_user_id（null/undefined 不发） | 已覆盖（路径前缀 /ov_browse，FA 契约） |
| 2 | skills({as_user_id, node_limit}) 拼装 query；null 显式省略 | 同名 | 已覆盖 |
| 3 | skillDetail 命中 /skills/{name} 并透传 include_* 与 as_user_id | 同名 ＋ skillDetail 布尔 false/undefined 省略不发；name 经 encodeURIComponent | 已覆盖 |
| 4 | searchFind POST /search/find：query 进 body、as_user_id 进 query | 同名（路径 /ov_browse/search/find） | 已覆盖 |
| 5 | searchFind 不带 as_user_id 时 query 无该参数 | 同名 | 已覆盖 |
| 6 | searchGrep/searchGlob POST 对应端点，pattern+uri 进 body | 同名 ＋ searchGrep as_user_id 走 query 不进 body ＋ searchFind 白名单外字段不发 body | 已覆盖（简报红线 #3 从严：运行时白名单剥离，现网仅类型层约束） |
| 7 | OV 错误 {detail, ov_status} 403：ApiError.message 取 detail 文案 | 403 错误原样 reject（不吞错、不改写文案；页面展示 msg 原文） | 已覆盖（架构等价：文案映射从 api client 层移至 FA 冻结拦截器/页面 extract*，「文案到达用户」意图由 skills/search 视图错误用例锁定） |
| 8 | 409 OV_KEY_MISSING 文案原样透出 | 409 OV_KEY_MISSING 错误原样 reject（「联系管理员重签」文案原样透出） | 已覆盖（同上） |
| 9 | skills() 响应 OV 透传数组：未知字段原样保留 | 同名（经 ResponseSchema[Any] 信封 data 透传） | 已覆盖 |

## 3. src/api/client.test.ts（13 例 → 分域映射）

| # | 现网用例 | FA 对应 | 状态 |
| --- | --- | --- | --- |
| 1 | 存在 token 时附带 Authorization: Bearer 头 | http-error-message「存在 token 时请求自动携带 Authorization: Bearer 头」（真实拦截器 adapter）＋ ov-browse-api 下载路径 Bearer 头断言 | 已覆盖（缺口补齐提交 `5a40a9d`） |
| 2 | 无 token 时不发送 Authorization 头 | http-error-message「无 token 时不发送 Authorization 头」（真实拦截器 adapter）＋ ov-browse-api「未登录时不带 Authorization 头」 | 已覆盖（缺口补齐提交 `5a40a9d`） |
| 3 | 200 响应解析为 JSON | 合并判定：全部 ov-*-api spec 的「原样返回 ResponseSchema 信封」用例（ov-tenant-api / ov-user-api / ov-credential-api / ov-audit-api / ov-overview-api / ov-browse-api 共 10+ 例）断言 200 信封 data 解包透传 | 已覆盖（合并：现网 1 条 → FA 10+ 条信封断言） |
| 4 | 204 响应返回 null | 不适用：FA 后端契约下删除端点返回 HTTP 200 + 信封（M13a：remove() 「HTTP 200（原 204）」），FA 无 204 端点；axios 对 204 的原生态行为属上游框架 | 不适用 |
| 5 | query 对象中 undefined/null/空串不进 URL，其余正确编码 | 合并判定：ov-browse-api buildQuery（null/undefined 键不发）＋ ov-tenant-api「不带 q 时无查询参数」＋ ov-user-api「空参数省略口径」2 例 ＋ ov-audit-api「省略时以 undefined 传递（不随请求序列化）」 | 已覆盖（合并：现网 1 条 → FA 5+ 条分域断言） |
| 6 | test_request_accepts_explicit_token_override | 不适用：FA 请求层无显式 token override 参数，token 统一由 userStore/Auth 供给；「token 来源唯一」意图由 ov-browse-api（token 取 useUserStore）与 http-error-message（Auth.getAccessToken 替身）锁定 | 不适用 |
| 7 | 401 时清除 token、派发 authExpired 事件并抛含 detail 的 ApiError | 已覆盖（架构等价）：http-error-message「401 静默续期」4 例——刷新令牌重放、刷新失败 redirectToLogin、重放后第二个 401 会话失效、无配置/logout 不耗额度；FA 不广播 authExpired 事件而是静默续期一次后 redirectToLogin（DEC-051） | 已覆盖（口径差异：事件广播改为静默续期 + 跳登录，用户终态一致——会话过期后回到登录页） |
| 8 | test_401_on_ldap_bind_path_does_not_broadcast_expired | 跳过：D6 裁决不迁 LDAP，FA 无 LDAP bind 路径 | 跳过（D6） |
| 9 | detail 为字符串时（400/403/404/409）以其为错误文案 | 已覆盖（架构等价）：http-error-message「优先使用后端 msg」系列 6+ 例（500/404/409/4500/403/msg 兜底链）；FA 信封 `msg` 字段承接现网 `detail`，后端 RET.code→HTTP status 收敛后单一事实来源 | 已覆盖 |
| 10 | detail 为对象时（502 半成品）取 message 文案并保留整个 payload | 合并判定：http-error-message code≠0 展示 msg 系列 ＋ ov-overview-view「extractOverviewErrorMessage 四类出口（HttpError/Error/信封形状/其他值）」＋ ov-user-list-view 502 半成品页面分支（warning 提示、关弹窗、列表待签发行）；FA 后端契约下错误体为 FA 信封，{detail:{message}} 形状由页面 extract*Message 容错链承接 | 已覆盖（合并 + 形状迁移说明） |
| 11 | 422 校验错误把 loc 末段映射为 fields 字典 | 已覆盖：http-error-message「HTTP 422 的 HttpError 携带完整信封（data 可达字段级错误）」＋「挂载的 data 让 extractTenantApiError 形状 1 分支直接生效」＋ ov-tenant-list-view 422 挂载 3 例（loc 末段挂表单项 / data 空降级 / HTTP 级降级）。M15a.4② 已把信封 data 挂上 HttpError.data（M13a 关切 1 的修复），字段挂载在真实 HTTP 422 下可达 | 已覆盖 |
| 12 | 网络中断抛出统一兜底文案 | 已覆盖：http-error-message「网络错误（无 response）给出网络提示」断言文案「网络异常，请稍后重试」（现网 client NETWORK_MESSAGE 逐字，M17 定向小修轮对齐拦截器该分支）＋「OV 域网络错误静默，页面捕获 Error 自展示」＋ extractOverviewErrorMessage「其他值」出口 | 已覆盖（兜底文案已对齐现网逐字，提交 sha 见报告定向小修轮；余下通道差异记录保留：OV 域静默由页面就地展示，FA 系统域全局提示） |
| 13 | 请求 /healthz 且不带 Authorization，即使 401 也不清 token | 已覆盖：ov-health-endpoint 4 例（根路径 /healthz 不拼 /api/v1、公开端点不携带 Authorization 且 token 不进 URL、AbortSignal 透传非 2xx 抛错、**401 也不清 token**——401 后 token 与 localStorage 落盘原样、无会话失效副作用，M17 定向小修轮补的直接用例，对位现网显式断言形态）；原生 fetch 不经拦截器使 401 不触碰 token 为结构保证，401 用例将其落为可观察断言 | 已覆盖 |

## 4. src/auth/permissions-guard.test.tsx（4 例 → ov-page-gate-guard.spec.ts）

| # | 现网用例 | FA 对应 | 状态 |
| --- | --- | --- | --- |
| 1 | 普通用户访问仅 admin 区域被送到 /403 | user 直接 URL 访问 /tenants/5 重定向 /403（覆盖动态参数形态） | 已覆盖 |
| 2 | team_admin 访问仅 admin 区域被拒绝 | team_admin 访问仅 admin 区域（/tenants）被 403 | 已覆盖 |
| 3 | team_admin 可进入 admin\|team_admin 共享区域 | it.each(["/overview", "/audit-logs"]) team_admin 可进入共享区域 | 已覆盖 |
| 4 | 平台 admin 无 OV 身份，凭证区域对其关闭 | 已记录口径差异：FA 平台管理员（is_superuser）可进入 /credentials（M9 设计 is_superuser 直通，菜单与端点同样放行；对齐现网须后端收口） | 已覆盖（口径差异，M15a 记录在案） |

## 5. src/auth/permissions.test.ts（3 个 it.each 块 = 12 行 → role-home-perm-matrix.spec.ts）

| # | 现网用例 | FA 对应 | 状态 |
| --- | --- | --- | --- |
| 1 | it.each ×4：can("audit:view") admin/team_admin/user/undefined | it.each(PAGE_PERM_MATRIX)：checkPerm("ov:audit:query") × team_admin/user/anonymous 三格与现网一致 ＋ admin 格（除 credentials 外与现网一致） | 已覆盖（权限点改映射：audit:view → ov:audit:query，M9 种子 prems 逐字拷贝自 ov_rbac.py） |
| 2 | it.each ×4：can("overview:view") 同四角色 | checkPerm("ov:overview:summary") 同矩阵 | 已覆盖（overview:view → ov:overview:summary） |
| 3 | it.each ×4：can("browse:view") 同四角色 | checkPerm("ov:browse:view") 同矩阵（三角色全可见，未登录不可见） | 已覆盖 |
| — | （矩阵扩展） | 六个页面权限点 × 三角色全矩阵 ＋ admin × credentials:view 口径差异锁定 ＋「M9 种子不含 ldap 权限点（D6）」 ＋ 角色 prems 集合对账 | 已覆盖（加固，非现网缺口） |

## 6. src/auth/token-store.test.ts（3 例 → user-store-ov-me.spec.ts 合并覆盖）

| # | 现网用例 | FA 对应 | 状态 |
| --- | --- | --- | --- |
| 1 | 未登录时 getToken 返回 null | 合并判定：user-store-ov-me「M15a.4 login() 在 /ov_user/me 非 401/403 失败时回滚已存 token」断言 `accessToken === ""` 且 `localStorage.getItem("accessToken") === null`（未登录/登出态 token 空，空串与 null 同为「无 token」语义） | 已覆盖（合并：FA token 生命周期由 FA 框架持久化插件管理，未登录态断言并入 resetAllState 用例） |
| 2 | setToken 写入后 getToken 返回同值 | 合并判定：同 spec「login() 在 /ov_user/me 401/403 失败时保留 token」断言 `accessToken === "at"`（登录响应 access_token 落 store，写入→可读等价断言） | 已覆盖（合并） |
| 3 | clearToken 清除登录态 | 合并判定：「回滚已存 token」用例断言 resetAllState 后 accessToken 空 + localStorage 键清除（clearToken 语义等价） | 已覆盖（合并） |

等价性论证：现网 token-store 是自研 React 层的 token CRUD 模块；FA 侧 token 生命周期收窄为「login 写入 / 登出与回滚清除」两条路径，FA 框架（冻结区）持有持久化实现，三条 CRUD 用例的意图（写入可读、清除干净、未登录为空）在上述两条 FA 用例中全部有断言落点。

## 7. src/components/HealthDot.test.tsx（3 例 → ov-health-dot.spec.ts）

| # | 现网用例 | FA 对应 | 状态 |
| --- | --- | --- | --- |
| 1 | db 与 OpenViking 均正常时显示绿色与版本 | 同名（用例名带「现网用例 1」；role=img aria-label 同口径） | 已覆盖 |
| 2 | OpenViking 不通但 db 正常时显示黄色降级提示 | 「OpenViking 不通但 db 正常时显示金色降级提示」（#faad14 取色断言） | 已覆盖（黄→金色同色系，断言含具体色值与现网一致） |
| 3 | 探针网络失败时显示红色且不白屏 | 同名（用例名带「现网用例 3」） | 已覆盖 |
| — | （行为补全） | db 假→红「本地数据库异常」、version null→「未知」、30s 轮询、失败不立即重试、三态取色、ov-health-endpoint 3 例（C1 修复：根路径直连） | 已覆盖（加固） |

## 8. src/layouts/AppLayout.test.tsx（2 例）

| # | 现网用例 | FA 对应 | 状态 |
| --- | --- | --- | --- |
| 1 | 普通账号包含修改密码入口 | ov-user-menu.spec.ts「普通账号的用户菜单包含修改密码入口，点击跳转 /change-password」（挂载 FaUserMenu 断言入口渲染 + 点击导航；断言体核实：ElPopover 内联桩展开菜单项，点击后 router 落 /change-password） | 已覆盖（缺口补齐提交 `5a40a9d`） |
| 2 | 超管账号不提供修改密码入口（密码仅可经 .env 轮换） | ov-user-menu.spec「超管账号（is_env_admin=true）不提供修改密码入口，仅保留退出登录」（双向断言：入口隐藏 + 注销仍在，对齐现网 buildUserMenu(true)）；实现经 M17 补齐轮落地——`FaUserMenu.vue` 按 `ovMe.is_env_admin` v-if 门控（01 AUTH-3 口径） | 已覆盖（行为缺口补齐，控制器裁定备选 A，提交 sha 见 §25） |

## 9. src/pages/ChangePasswordPage.test.tsx（8 例 → change-password-view + must-change-password-guard）

| # | 现网用例 | FA 对应 | 状态 |
| --- | --- | --- | --- |
| 1 | must_change_password 的用户访问任意页被重定向到改密页 | must-change-password-guard「must_change_password=true 拦截业务路由，放行 /change-password 与 /login」＋「带 token 启动时先加载 /ov_user/me；must_change_password=true 则业务路由重定向至 /change-password」 | 已覆盖 |
| 2 | 无需改密的用户不被拦截 | must-change-password-guard「must_change_password=false 时放行任意路由」＋「must_change_password=false：正常放行业务路由」 | 已覆盖 |
| 3 | 改密成功后门禁解除并跳转角色落地页 | change-password-view「合法提交…清除门禁并回登录页」。**口径差异**：FA 后端改密成功吊销该用户全部在线会话（DEC M6 口径，复用 FA 下线服务），当前 token 已失效，回登录页重新认证是唯一自洽落点；现网未吊销会话故直达角色落地页（homePathFor）。用户可见差异：改密成功后多一次登录 | 已覆盖（口径差异：后端会话吊销契约差异，DEC 记录在案） |
| 4 | 改密页提供注销并切换账号出口 | change-password-view「点击退出登录清理会话并回登录页（不携带 redirect）」＋「退出接口失败时仍回登录页」 | 已覆盖 |
| 5 | 旧密码错误时停留在改密页并显示后端文案 | change-password-view「改密接口失败时保留强制改密状态且不跳转」。提示通道差异：/ov_user/change-password 在 OV 静默豁免清单（M15a.4③），后端 msg 经全局 toast 展示（文案同为后端原文）；现网为页面内展示 | 已覆盖（口径差异：提示通道页面内 → 全局 toast，文案一致） |
| 6 | 超管账号进入改密页仅显示 .env 提示，不提供表单 | change-password-view「超管账号（is_env_admin=true）仅显示 .env 提示，不渲染改密表单」（断言：标题「修改密码」、提示文案逐字现网、无表单字段/提交/退出出口）；实现经 M17 补齐轮落地——改密页 `is_env_admin` 分支（仅 ElAlert 提示，文案 `changePassword.envAdminHint` 逐字现网） | 已覆盖（行为缺口补齐，控制器裁定备选 A，提交 sha 见 §25） |
| 7 | test_change_password_page_shows_ldap_hint_for_ldap_user | 跳过：D6 不迁 LDAP，FA 无 auth_source=ldap 形态 | 跳过（D6） |
| 8 | test_change_password_form_still_renders_for_local_user | change-password-view「非强制改密态（must_change_password=false）不渲染告警」（FA 无 LDAP 形态，非强制态即本地用户形态） | 已覆盖（合并判定） |

## 10. src/pages/LoginPage.test.tsx（8 例 → login-view + role-home-perm-matrix + ov-page-gate-guard）

| # | 现网用例 | FA 对应 | 状态 |
| --- | --- | --- | --- |
| 1 | admin 登录成功后存储 token 并跳转 /tenants | 合并判定：role-home-perm-matrix「resolveRoleHomePath role=admin → /tenants」＋ ov-page-gate-guard「已登录访问 /login 弹回角色首页（admin → /tenants…）」＋ user-store-ov-me「login() …门禁标记随之生效」（token 写入断言见 §6-t2） | 已覆盖（合并：现网登录跳角色落地 → FA 角色首页解析 + 守卫弹回，同一终态） |
| 2 | team_admin 登录后跳转 /users | 同上（role=team_admin → /users 两处断言） | 已覆盖（合并） |
| 3 | 普通用户登录后跳转 /credentials | 同上（role=user → /credentials 两处断言） | 已覆盖（合并） |
| 4 | 账密错误时展示统一文案、保留用户名且不写入 token | login-view「账密错误时展示统一错误提示、保留用户名且不写入 token（现网 LoginPage 对应用例）」（断言体核实：真实 userStore.login 在 AuthAPI 即被 HttpError 拒绝——无视图兜底通知/无 [object Object]、用户名在表单重挂后保留、token 未落 store 与 localStorage、不置登录态与门禁；统一提示通道由 http-error-message「FA 系统域错误行为不变（仍弹全局 toast）」钉住） | 已覆盖（缺口补齐提交 `5a40a9d`） |
| 5 | test_login_must_bind_shows_bind_modal | 跳过：D6 不迁 LDAP，FA 无绑定弹窗 | 跳过（D6） |
| 6 | test_bind_success_shows_relogin_message_and_stays_on_login | 跳过（D6） | 跳过（D6） |
| 7 | test_bind_failure_shows_inline_error_no_logout | 跳过（D6） | 跳过（D6） |
| 8 | test_normal_login_unaffected | login-view「展示 OpenViking Dashboard 标题…不含 LDAP 及演示账号入口」（html 不匹配 /ldap/i 的护栏断言）＋ must_change_password 重定向用例（正常登录主流程） | 已覆盖（合并判定：正常登录不受影响在 FA 为唯一形态） |

## 11. src/pages/audit/AuditListPage.test.tsx（9 例 → ov-audit-view.spec.ts 9 例 1:1）

| # | 现网用例 | FA 对应 | 状态 |
| --- | --- | --- | --- |
| 1 | admin 渲染审计行：操作人、动作、UTC 时间与目标拼接，空目标显示 — | 同名（「—」出现次数断言等价 antd 单匹配） | 已覆盖 |
| 2 | 详情抽屉展示基础字段与 detail JSON；null 显示无详情 | 同名（antd Drawer → ElDrawer） | 已覆盖 |
| 3 | 选择动作域并输入操作人后查询：携带 action/actor 且回到第 1 页 | 同名（先翻第 2 页再提交，跨多页过滤真实区分重置——M13c 修订 814e6c9；URL 断言 → listLogs 入参断言，参数位置由 ov-audit-api 钉住） | 已覆盖 |
| 4 | 时间范围提交后请求携带 start/end（ISO UTC） | 同名（ElDatePicker model + toISOString；TZ 钉定不再需要，M13c 说明） | 已覆盖 |
| 5 | 受控分页：切第 2 页携带 page=2 并渲染第二页数据 | 同名（ElPagination pager item） | 已覆盖 |
| 6 | team_admin 可见本地列表但没有 OV 审计 Tab | 同名（角色门控 → 权限点门控 ov:audit:query/ov:audit:ov，简报硬约束；标签文案仍按角色） | 已覆盖 |
| 7 | admin 可见 OV 审计 Tab：原始 JSON + 查看完整 JSON | 同名（补「两个标签页都有」） | 已覆盖 |
| 8 | OV 透传失败时展示错误原文并提供重试 | 同名（补「重试再次发起请求」） | 已覆盖 |
| 9 | 本地列表查询失败页面内 Alert 展示错误原文 | 同名（补重试断言；全局 toast 消重由 M15a.4③ OV 域静默完成） | 已覆盖 |

## 12. src/pages/browse/ResourcesPage.test.tsx（20 例 → ov-browse-resources-view.spec.ts 20 例 1:1）

| # | 现网用例 | FA 对应 | 状态 |
| --- | --- | --- | --- |
| 1 | 树初始化：fsTree 根路径 level_limit=2，右侧列出根下条目 | 同名（MSW URL 断言 → fsTree/fsLs 调用参数断言） | 已覆盖 |
| 2 | ?uri= query 初始化：定位指定目录并 fsLs | 同名 | 已覆盖 |
| 3 | 节点展开懒加载：点击目录触发 fsLs 子目录 | 同名（断言渲染结果而非仅请求） | 已覆盖 |
| 4 | 预览：点击预览调 contentRead 并展示内容 | 同名 | 已覆盖 |
| 5 | 413 大内容错误展示 | 同名（MSW 413 → contentRead 替身 reject HttpError(413)，文案由拦截器并入 HttpError.message——注入层等价替换） | 已覆盖 |
| 6 | 下载走原生 fetch：token 不进 URL，触发浏览器下载 | 同名（Bearer 形态由 ov-browse-api 锁定，页面层断言调用参数 + Blob→a[download] 触发链；现网 6 条断言全部有对应物，M14c §5.2 核对） | 已覆盖 |
| 7 | 下载错误解析 {detail} 文案 | 同名（contentDownload reject 同文案 Error——{detail} 解析在 M14b 完成） | 已覆盖 |
| 8 | 下载错误仅 {ov_status}：OV 状态兜底文案 | 同名 | 已覆盖 |
| 9 | OV 错误降级：fs 请求失败呈错并可重试 | 同名（tree-error/ls-error 两错误位 + 重试重发） | 已覆盖 |
| 10 | 空态：目录无条目显示空提示 | 同名（ElTable empty-text「暂无条目」） | 已覆盖 |
| 11 | 二进制文件不给预览按钮、仅提供下载 | 同名 | 已覆盖 |
| 12 | viking://user/ 前缀与 viking://user 精确值均隐藏 | 同名（shouldHideUri 纯函数 4 个 true 值逐值断言，一字未改） | 已覆盖 |
| 13 | 其余全局空间保留（相似前缀不误伤） | 同名（9 个 false 值含 users/username/null/undefined） | 已覆盖 |
| 14 | 默认根探测 viking://，过滤 user/ 子树后渲染根节点 | 同名 | 已覆盖 |
| 15 | ?uri= 命中个人空间前缀显示 Tag 且不拦截 | 同名（fsLs 仍发出） | 已覆盖 |
| 16 | 非个人空间 uri 不显示个人空间 Tag | 同名 | 已覆盖 |
| 17 | 深链进入 viking://user/default：树与列表不过滤 | 同名（F1 口径） | 已覆盖 |
| 18 | 真机形状节点：isDir/rel_path/modTime 容错渲染 | 同名（时间列锁定具体 UTC 值，同意图更强） | 已覆盖 |
| 19 | 扁平数组 tree + has_more：组装嵌套树并提示截断 | 同名（补 {nodes,has_more:true} 包装的 tree-truncated 断言——R19 加强） | 已覆盖 |
| 20 | 同页 query 变化：地址栏 uri 更新后重新 fsLs | 同名（F2 口径，路由 currentRoute 真实断言） | 已覆盖 |

## 13. src/pages/browse/SearchPage.test.tsx（17 例 → ov-browse-search-view.spec.ts 17 例 1:1）

17 条全部同名移植（M14b §2.4 逐条对照，路径 /search/* → /ov_browse/search/*）：语义 find 提交、三模式切换与 uri 默认值、viking:// 前缀内联校验、glob/grep 提交与行号片段渲染、结果跳转参数锁定、as_user_id 注入、真机分组响应与个人空间标注、find/grep 高级参数与非法输入拦截、代看视角自动重发、检索失败 Alert、个人空间标注 4 例（前缀/精确值/全局不标/users 不误标）、字段容错。**状态：全部已覆盖**（断言形态差异：MSW → vi.mock 模块替身，DEC-056 口径；跳转断言经 memory router currentRoute 真实化）。

## 14. src/pages/browse/SessionsPage.test.tsx（11 例 → ov-browse-sessions-view.spec.ts 11 例 1:1）

11 条全部同名移植（M14c §3.2 逐条对照）：列表行渲染、行点击三请求 + 时间线按序、tool-results/context 折叠区（EP ElCollapse 嵌套 + v-if 惰性渲染保持「收起态不存在」语义）、代看注入 as_user_id、context/tool-results 失败 Alert（不误显「无工具结果」）、真机形状三例（session_id 优先、parts[].text 组装、{tool_results} 解包）、OV 错误降级重试。**状态：全部已覆盖**。

## 15. src/pages/browse/SkillsPage.test.tsx（12 例 → ov-browse-skills-view.spec.ts 12 例 1:1）

12 条全部同名移植（M14b §2.3 逐条对照）：user/admin 视角列表与代看条、详情 Drawer 调 skillDetail(include_content&include_source)、代看视角入 key 重查与切回本人、详情失败 Drawer 内降级、列表失败 Alert + 重试恢复、真机 {skills} 包装解包、空列表空态、pre 纯文本预渲染、缺 name 条目按钮禁用不发请求。**状态：全部已覆盖**。

## 16. src/pages/browse/components/AsUserBar.test.tsx（5 例 → ov-browse-as-user-bar.spec.ts 8 例）

| # | 现网用例 | FA 对应 | 状态 |
| --- | --- | --- | --- |
| 1 | user 角色不渲染 | user 角色不渲染，且不拉用户列表（+OVUserAPI.list enabled 断言） | 已覆盖 |
| 2 | admin 渲染代看条与用户选择器；未选择时无代看 Alert | admin 渲染代看条与用户选择器；拉取用户列表填充选项；未选择时无代看 Alert | 已覆盖 |
| 3 | team_admin 同样渲染选择器 | team_admin 同样渲染选择器（选项全量用户列表，越权由后端 403 兜底） | 已覆盖 |
| 4 | 选中用户后 onChange(7)；受控回填展示代看警示 | 选中用户后 change(7) 回传 id；受控回填 value=7 后展示代看警示（antd Select 交互 → EP 可见 popper 选项点击） | 已覆盖 |
| 5 | 清空选择回传 null（退出代看） | 同名（rc-select 清除图标 → EP .el-select__clear） | 已覆盖 |
| — | （简报口径补全） | 选项 label 规则与缺 username 过滤、空态「暂无可代看用户」、列表请求失败不崩 | 已覆盖（加固；缺 username 过滤为简报明文，与现网空标签行为有一处已记录微差） |

## 17. src/pages/credentials/CredentialsPage.test.tsx（11 例 → ov-credential-view.spec.ts）

| # | 现网用例 | FA 对应 | 状态 |
| --- | --- | --- | --- |
| 1 | 默认展示打码视图：端点/账户/OV ID/提示位可见，明文不出现 | 1. 同名（+HTML 断言；明文不出现含渲染文本与 localStorage） | 已覆盖 |
| 2 | 点显示调用 reveal 取明文并展示；隐藏不再发请求 | 2. 同名（antd 可访问名 → 可见文案定位） | 已覆盖 |
| 3 | 复制 Key 走 copy 端点并把明文写入剪贴板 | 3. 同名（navigator.clipboard 桩 → useClipboard 模块桩，jsdom 无 ClipboardItem；「已复制」一并断言） | 已覆盖 |
| 4 | 剪贴板失败时给出错误提示且不假装成功 | 4. 同名（文案逐字相同） | 已覆盖 |
| 5 | 自助重签：强提示后 regenerate，新明文展示且旧 key 失效告警 | 5. 同名（断言体核实：强提示逐字、空 seed 入参、新明文替换旧明文、getView 二次调用） | 已覆盖 |
| 6 | 自助重签取消后重开不残留 seed，请求以空 seed 提交 | 6. 同名（destroy-on-close + 取消清空双保险） | 已覆盖 |
| 7 | 未留存 key 时显示联系管理员空态 | 7. 同名（+「复制完整配置」disabled 断言） | 已覆盖 |
| 8 | ovcli 指引含两种配置方式、验证命令与常见错误 | 8. 同名（+配置模板 JSON 原文与端点插值断言） | 已覆盖 |
| 9 | 复制完整配置写入含端点与明文 key 的 JSON，且只调 copy 端点 | 9. 同名（+不调 reveal 断言） | 已覆盖 |
| 10 | 复制完整配置遇业务错误展示 detail 原文 | 10. 同名（ApiError.message → HttpError.message，信封 msg 优先） | 已覆盖 |
| 11 | 密钥泄漏扫描：列表页与未揭示的凭证页不含明文 key | 11. 凭证页段 → ov-credential-view「11. 密钥泄漏扫描…也不落 localStorage」；/users 列表页段 → ov-user-actions「用户列表页任何位置都不含明文 key（+明文注入替身行加固）」（M13b 控制器移交项） | 已覆盖（合并拆分：现网 1 条 → FA 2 条分页扫描） |
| — | （现网行为无旧用例） | 12. 凭证视图加载失败时显示警告告警 | 已覆盖（加固） |

## 18. src/pages/overview/OverviewPage.test.tsx（11 块 = 14 运行时例 → ov-overview-view.spec.ts 17 例）

| # | 现网用例 | FA 对应 | 状态 |
| --- | --- | --- | --- |
| 1 | admin 四张 KPI 卡数值正确，健康卡「已连接」且字段齐备，observer 七卡全绿 | 同名（数值/组件中文名/原始 key/7×「正常」/30s 文案/刷新按钮 + summary/observer 各一次请求） | 已覆盖 |
| 2 | observer 卡点击打开 JSON 抽屉展示该组件原始 JSON | 同名（简报指定行为变更：调 observerOne(component) 取 #34 信封内层 data；请求参数/抽屉标题/FaJsonPretty value 等价断言） | 已覆盖 |
| 3 | OV 摘要卡「原始 JSON」按钮打开抽屉展示 ov_summary | 同名（JSON.stringify → FaJsonPretty，value prop + 文本 token 等价断言） | 已覆盖 |
| 4 | observer 单组件异常：红 Tag + Tooltip 错误信息 | 同名（真实悬停在 jsdom 不稳定 → 接线断言 ElTooltip content = 错误原文，M14a 关切 1 记录） | 已覆盖 |
| 5 | OV 分节降级（ov_error 非空）：KPI 照常、「OV 未连接」、健康字段 —、不白屏 | 同名（Tag/错误原文/KPI 数值/3 个「—」/「OV 摘要暂不可用」/无「原始 JSON」按钮） | 已覆盖 |
| 6 | summary 502：错误 Alert + 重试，observer 查询独立 | 同名（+重试后恢复断言） | 已覆盖 |
| 7 | team_admin 三卡、无 OV 摘要与 observer 区、不发 observer 请求 | 同名（URL 断言 → mock 调用次数断言，意图相同） | 已覆盖 |
| 8 | 自动刷新：30s 轮询使双查询各发第二次请求 | 同名（假时钟推进 31_000 字面量 + OVERVIEW_REFRESH_INTERVAL_MS 值断言） | 已覆盖 |
| 9 | it.each ×4：admin 快捷入口 SPA 跳转 | 同名 it.each ×4（LocationProbe → router.currentRoute 真实断言） | 已覆盖 |
| 10 | observer 七卡与 OV 摘要卡各带「查看资源」入口 | 同名（8 个入口；+observerOne 未调用/无可见抽屉断言） | 已覆盖 |
| 11 | team_admin 可见四个快捷入口，无 observer/OV 摘要入口 | 同名 | 已覆盖 |
| — | （加固） | 单组件 error 分支、summary v-loading 分支、extractOverviewErrorMessage 四类出口 | 已覆盖（加固，评审轮 1 补齐） |

## 19. src/pages/tenants/TenantDetailPage.test.tsx（7 例 → ov-tenant-detail-view.spec.ts 8 例）

| # | 现网用例 | FA 对应 | 状态 |
| --- | --- | --- | --- |
| 1 | 渲染本地字段与三个 OV 信息区 | 同名（+时间 fmtDateTime、worktab 标题、meta.title 覆写断言） | 已覆盖 |
| 2 | 查看原始 JSON 抽屉展示后端对象原文 | 同名（夹具同现网） | 已覆盖 |
| 3 | OV 部分失败 200 降级：横幅 + null 区占位 | 同名（+失败区块无查看 JSON 入口） | 已覆盖 |
| 4 | 团队不存在时显示 404 结果 | 同名（error.status → HttpError.code===404） | 已覆盖 |
| 5 | 编辑显示名与备注提交 PATCH，成功后页面刷新 | 同名（PATCH 载荷断言） | 已覆盖 |
| 6 | 备注留空时不发送该字段（null 语义为不变） | 同名（夹具改非空备注使「留空」真实发生） | 已覆盖 |
| 7 | 提供跳转到本团队用户列表的入口 | 同名（href=/users?tenant_id=1） | 已覆盖 |
| — | （护栏） | 显示名为空时标签页标题回退为本地数字 ID，不落 OV account_id（M13a D1 硬约束护栏） | 已覆盖（加固） |

## 20. src/pages/tenants/TenantListPage.test.tsx（13 例 → ov-tenant-list-view.spec.ts 18 例）

| # | 现网用例 | FA 对应 | 状态 |
| --- | --- | --- | --- |
| 1 | 渲染团队列：ID、显示名、初始管理员、用户数与创建时间 | 同名（+账户 ID 为详情链接、空显示名 —） | 已覆盖 |
| 2 | 无团队时显示空态 | 同名（empty-text「暂无数据」） | 已覆盖 |
| 3 | 列表查询失败展示后端错误原文并可重试 | 同名（错误原文经 HttpError.message） | 已覆盖 |
| 4 | 搜索框 300ms 防抖发 q，不为每字符发请求 | 同名（假定时器真实推进；断言体核实：初始真实时钟 settle 后切 fake timers） | 已覆盖 |
| 5 | 创建 Modal 字段齐全，seed 在折叠的高级选项中 | 同名（isVisible 断言，attachTo 挂载约定） | 已覆盖 |
| 6 | account_id 非法字符前端拦截且不发请求 | 同名（ID_PATTERN 同现网） | 已覆盖 |
| 7 | 管理员初始密码不足 8 位时前端拦截 | 拆两条：长度不足不发请求 ＋ 单一字符类别不满足强度（简报 #7 指定复用 checkOvPasswordStrength，文案随 util） | 已覆盖（合并拆分：现网 1 条 → FA 2 条覆盖两个强度分支） |
| 8 | 创建成功：关闭 Modal、刷新列表并提示线下交付 | 同名（+载荷恰四必填字段） | 已覆盖 |
| 9 | key_provisioned=false 提示去凭证页重签 | 同名 | 已覆盖 |
| 10 | 409 冲突显示后端文案且 Modal 不关闭 | 同名（+不弹全局 toast） | 已覆盖 |
| 11 | 422 字段错误挂到对应表单项 | 422 按 loc 最后一个字段名挂表单项 ＋ 422 信封 data 空降级 ＋ HTTP 级降级（M15a.4② 后真实 HTTP 422 可达） | 已覆盖（1 → 3，两条降级为加固） |
| 12 | 删除二次确认：勾选后才允许确认，发送 {confirm:true} | 删除二次确认（组件层）＋ ov-tenant-api DELETE 携带 {confirm:true}（请求体断言移至接口层，两层合计意图不变） | 已覆盖（拆分） |
| 13 | 同步后弹窗展示计数与差异用户 | 同名（展示规则照现网 SyncReportModal） | 已覆盖 |
| — | （简报硬约束加固） | 无按钮级权限点隐藏对应按钮 ＋ 持有点时展示 | 已覆盖（加固） |

## 21. src/pages/users/UserActions.test.tsx（17 例 → ov-user-actions.spec.ts 17 例）

| # | 现网用例 | FA 对应 | 状态 |
| --- | --- | --- | --- |
| 1 | admin 切换角色发送 PATCH role 并刷新行 | 同名（刷新行 → emit("refresh") 断言，对齐 invalidateQueries 意图） | 已覆盖 |
| 2 | 末位团队管理员降级 409 给出后端文案 | 同名（+失败后刷新行） | 已覆盖 |
| 3 | 重置密码可勾选联动重签并展开 seed，请求体完整 | 同名（请求体 toEqual 三键） | 已覆盖 |
| 4 | 重置失败转成功后关闭弹窗，重开不残留错误横幅 | 同名 | 已覆盖 |
| 5 | 停用需二次确认发送 disable；启用直接 enable | 同名（Switch+Popconfirm → ElPopconfirm(#reference)+ElSwitch） | 已覆盖 |
| 6 | 自己的行不出现角色选择、启停开关与销户按钮 | 同名 | 已覆盖 |
| 7 | team_admin 对团队管理员目标的所有控件禁用 | 同名（三枚禁用按钮逐一断言） | 已覆盖 |
| 8 | 重签密钥强提示旧 key 立即失效，成功后刷新 | 同名 | 已覆盖 |
| 9 | 待签发行主按钮为补发密钥，走同一端点 | 同名 | 已覆盖 |
| 10 | 初始管理员销户 409 提示且行保留 | 同名（行保留 → 弹窗未关闭 + 无成功提示） | 已覆盖 |
| 11 | 校准后弹窗展示一致性与 OV 侧存在状态 | 同名 | 已覆盖 |
| 12 | test_reset_password_hidden_for_ldap_source_row | 跳过：D6 无 LDAP 来源行（本地未开通行显示重置入口为现网代码路径本然行为，M13b 关切 3 记录） | 跳过（D6） |
| 13 | test_reset_password_visible_for_local_row | 本地来源行显示重置密码入口 | 已覆盖 |
| 14 | test_provision_action_shown_for_unprovisioned_jit_admin_only | 「开通账号」只对未开通行出现且仅平台管理员可见（D6：本地两段式未开通行同构；现网「重置密码 absent」LDAP 子断言不移植） | 已覆盖 |
| 15 | test_team_admin_no_provision_button_for_local_unprovisioned_row | team_admin 视角同样没有「开通账号」按钮 | 已覆盖 |
| 16 | test_no_provision_button_for_env_admin_row | .env 超管行不在开通语义内 | 已覆盖 |
| 17 | test_provision_modal_submits_and_closes | 开通弹窗提交后关闭并刷新（tenant_id/role/ov_user_id 三键） | 已覆盖 |
| — | （M13b 移交项） | 用户列表页任何位置都不含明文 key（+明文注入替身行加固） | 已覆盖（CredentialsPage 用例 11 的 /users 段） |

## 22. src/pages/users/UserListPage.test.tsx（22 例 → ov-user-list-view.spec.ts 21 例）

| # | 现网用例 | FA 对应 | 状态 |
| --- | --- | --- | --- |
| 1 | 渲染用户名、OV 角色、密钥托管状态、账号状态与最近登录 | 同名（时间断言 UTC 具体值） | 已覆盖 |
| 2 | admin 可见团队列；team_admin 视角不显示 | 同名 | 已覆盖 |
| 3 | 按团队与关键字筛选，携带 tenant_id 与 keyword | 同名（+URL query tenant_id=1 断言） | 已覆盖 |
| 4 | 从团队详情跳入按 URL tenant_id 预置筛选 | 同名（首次查询即含） | 已覆盖 |
| 5 | 待签发用户显示待签发标记且无已托管 | 同名 | 已覆盖 |
| 6 | 列表查询失败展示后端错误原文并可重试 | 同名 | 已覆盖 |
| 7 | team_admin 开通模态锁定团队与角色 | 同名（团队名直读 ovMe.account_id，评审改裁 D1；+未发起 OVTenantAPI.list() 护栏） | 已覆盖 |
| 8 | admin 开通模态含团队选择与角色单选 | 同名（isVisible 语义） | 已覆盖 |
| 9 | OV 用户 ID 默认跟随登录名 | 同名 | 已覆盖 |
| 10 | 手动修改过 OV 用户 ID 后不再被覆盖 | 同名 | 已覆盖 |
| 11 | 开通成功：完整 body、提示线下交付、列表出现新用户 | 同名（请求体恰五键） | 已覆盖 |
| 12 | 不选团队提交时角色强制普通用户且不发 tenant_id | 同名（tenant_id 缺席断言 + 角色组禁用） | 已覆盖 |
| 13 | 无团队创建成功文案含未开通提示 | 同名 | 已覆盖 |
| 14 | team_admin 提交时不发送 tenant_id 与 role | 同名 | 已覆盖 |
| 15 | 签发失败 502：半成品提示、关闭模态、列表待签发行 | 同名（warning 8s；vi.waitFor 关闭断言） | 已覆盖 |
| 16 | 409 用户名冲突显示后端文案且模态不关闭 | 同名 | 已覆盖 |
| 17 | 403 越权以消息提示且不假装成功 | 同名 | 已覆盖 |
| 18 | test_create_button_hidden_when_ldap_enabled | 跳过：依赖 me.ldap_enabled，OVMeOut 无该字段，D6 首期无 LDAP | 跳过（D6） |
| 19 | test_create_button_visible_local_mode | 本地模式下开通入口可见（admin 与 team_admin 一致） | 已覆盖 |
| 20 | 未开通 JIT 行以 Tag 标识且不显示启用/停用 | 未开通行以「未开通」标签标识且不显示启用/停用（D6：LDAP 来源行改本地两段式未开通行；渲染判据 tenant_id==null && !is_env_admin） | 已覆盖 |
| 21 | 本地未开通行显示未开通标签与开通按钮 | 同名 | 已覆盖 |
| 22 | env 超管行不标未开通且无开通按钮 | 同名 | 已覆盖 |

## 23. src/router/AppRoutes.test.tsx（5 例 → ov-page-gate-guard + http-error-message + must-change-password-guard）

| # | 现网用例 | FA 对应 | 状态 |
| --- | --- | --- | --- |
| 1 | 未登录访问受保护页面跳转登录页 | ov-page-gate-guard「未登录访问受保护页面跳转登录页」（守卫 !Auth.isLoggedIn → /login） | 已覆盖 |
| 2 | 会话中收到 401 过期事件后跳转登录页并提示 | 合并判定：http-error-message 401 静默续期 4 例（重放上限/redirectToLogin("令牌已过期")）＋ must-change-password-guard「/ov_user/me 加载失败（401/403）回登录页」it.each | 已覆盖（合并 + 架构等价：事件广播 → 静默续期后跳登录） |
| 3 | user 访问 /overview 重定向 /403 | ov-page-gate-guard 同名用例（用例名注明现网对应用例） | 已覆盖 |
| 4 | user 访问 /audit-logs 重定向 /403 | ov-page-gate-guard 同名用例 | 已覆盖 |
| 5 | team_admin 可进入 /overview 与 /audit-logs | ov-page-gate-guard it.each(["/overview","/audit-logs"]) 共享区域 | 已覆盖 |
| — | （现网 catch-all `*` → NotFoundPage） | ov-page-gate-guard「未知路径渲染 catch-all 404，不误入 403」＋ ov-error-pages 404 动态路径 | 已覆盖 |

## 24. （清单外）src/pages/ldap/LdapConfigPage.test.tsx（5 例）

**全部跳过（R-2：D6 裁决不迁 LDAP 页）**。配套：role-home-perm-matrix「M9 种子不含 ldap 权限点（D6 首期无 LDAP 页，现网 ldap:manage 不迁）」已把 D6 决策落为护栏断言。

## 25. 缺口与补齐台账

| 类别 | 项 | 处置 |
| --- | --- | --- |
| 测试缺口（已补齐） | LoginPage 账密错误路径（§10-4） | login-view.spec +1 例（提交 `5a40a9d`） |
| 测试缺口（已补齐） | AppLayout 普通账号修改密码入口（§8-1） | 新增 ov-user-menu.spec.ts 1 例（提交 `5a40a9d`） |
| 测试缺口（已补齐） | client.test Authorization 头两条（§3-1/2） | http-error-message.spec +2 例（提交 `5a40a9d`） |
| 行为缺口（已补齐，控制器裁定备选 A） | AppLayout 超管不提供修改密码入口——FaUserMenu 按 `ovMe.is_env_admin` v-if 门控（§8-2） | 实现 + ov-user-menu.spec 超管用例（补齐轮提交 `ff27f58`） |
| 行为缺口（已补齐，控制器裁定备选 A） | ChangePasswordPage 超管仅 .env 提示无表单——改密页 `is_env_admin` 分支 + `changePassword.envAdminHint` 分域文案（zh 逐字现网）（§9-6） | 实现 + change-password-view.spec 超管用例（补齐轮提交 `ff27f58`） |
| 口径差异（记录在案） | 改密成功落点：FA 回登录页（DEC M6 会话吊销契约）vs 现网角色落地页（§9-3） | 测试锁定 FA 行为，报告说明 |
| 口径差异（记录在案） | 401 处理：FA 静默续期 + redirectToLogin vs 现网清 token + authExpired 事件（§3-7/§23-2） | 测试锁定 FA 行为 |
| 口径差异（记录在案） | admin × credentials:view（§4-4，M15a 记录） | 测试锁定 FA 行为 |
| 口径差异（记录在案） | 422 字段挂载经 M15a.4② 信封 data 挂载后真实 HTTP 422 可达（§3-11，M13a 关切 1 闭环） | 无遗留 |
| 跳过（D6） | LDAP 相关 7 条：client 1（bind 401）、ChangePassword 1（LDAP hint）、LoginPage 3（bind modal）、UserActions 1（LDAP 行隐藏）、UserList 1（ldap_enabled） | 审计表逐条标注 |
| 跳过（R-2） | LdapConfigPage 5 条（清单外） | 本表 §24 |
| 不适用 | client token override、204→null（§3-4/6） | 理由见对应行 |

## 26. 终局核对记录（M17.3）

- 审计初稿提交：`3fb7e6b`（2026-12-13）；测试缺口补齐提交：`5a40a9d`；审计终稿 + 报告提交：`3edb0ff`；行为缺口补齐（控制器裁定备选 A）：`ff27f58`。
- 四件套（`5a40a9d` 上全绿）：
  - `pnpm install --frozen-lockfile`：Lockfile is up to date（exit 0）
  - `pnpm run type-check`：vue-tsc --noEmit 无输出（exit 0）
  - `pnpm test`：**Test Files 48 passed (48) / Tests 487 passed (487)**（M15a 后基线 47 文件 483 用例，本任务 +1 文件 +4 用例）
  - `pnpm run build`：✓ built in 1m 1s（exit 0）
- 四件套复跑（行为缺口补齐后，48 文件 489 用例全绿）：见报告「补齐轮」节原样输出。
- 定向小修轮（评审 Approved 后，M1/M2/M3）：拦截器网络兜底文案对齐现网逐字（§3-12）、§9-8 合并判定收紧 1 行断言（表单渲染直接断言）、§3-13 补 401 不清 token 直接用例——48 文件 490 用例全绿，见报告「定向小修轮」节。
