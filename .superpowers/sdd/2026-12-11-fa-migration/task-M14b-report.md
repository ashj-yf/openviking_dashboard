# Task M14b 报告：browse 请求层全量 + 代看条 + 技能页 + 检索三模页

- **状态**：DONE（四门禁全绿，验收命令原样输出见 §4）
- **执行 agent**：M14b（隔离 worktree `D:/python-workspace/openviking_dashboard/.claude/worktrees/agent-abe942d4af1f53837`，分支 `worktree-agent-abe942d4af1f53837`）
- **BASE**：`171a02d`（M13b 评审收尾；开工时 ff-only 对齐，先 `c4f12af` → `171a02d`）
- **提交**：
  - `02f931c` `wip(frontend): M14b 保护性提交——browse 请求层全量、代看条与技能页（请求层/代看条/技能页 spec 已绿，检索页待续）`（503 中断恢复后的保护性 WIP，内容即最终形态的一部分）
  - `8f47ffc` `feat(frontend): M14b.2 检索页三模（find/grep/glob）——uri 前缀红线内联校验、个人空间标注、代看视角自动重发（现网 SearchPage 17 用例逐条移植）`
- **测试结论**：39 文件 / 370 用例全绿（其中本任务新增 4 个 spec、61 条用例），type-check / build / frozen-lockfile install 全部 exit 0。

---

## 1. 实现说明

### 1.1 接口模块 `frontend/src/api/ov/browse.ts`（M14b.1，M14c 共用）

- 写法照 `src/api/ov/user.ts` 风格：`request` + `ExtendedRequestConfig`，路径不带 `/api/v1` 前缀（由 FA `request` baseURL 统一补齐）。
- 对账表 #35–#49 全部 15 条：`OVBrowseAPI` 14 个方法 + 独立函数 `contentDownload`（#42 裸流式豁免信封）。同时默认导出（与 `OVUserAPI` 同款）。
- 类型名沿用现网：`BrowseFsNode` / `BrowseSession` / `BrowseSessionDetail` / `BrowseViewOpts` / `BrowseViewParams` / `BrowseSkillItem` / `BrowseSkillDetail` / `BrowseFindBody` / `BrowseGrepBody` / `BrowseGlobBody` / `BrowseSkillListParams` / `BrowseSkillDetailParams`。search 白名单 body 按现网生成类型 `FindBody` / `GrepBody` / `GlobBody`（pre-fa-migration `api.generated.ts`）手写等价字段。
- **query 组装**：`buildQuery(params, opts)` 实现 `withView` 语义——null/undefined 的键一律不出现，`as_user_id` 从 opts 透传（null/undefined 不发）；skills/search 用 `withAsUser` 同口径。空 query 对象归一为 `undefined`（不发 params）。
- **红线 #3 白名单 body（简报从严项）**：现网 `searchFind/Grep/Glob` 的 body 只在 TS 类型层约束（运行时未知字段会透传）；简报明文「未知字段一律不发」，故本实现加了运行时白名单剥离 `pickBody`（`FIND_BODY_KEYS` / `GREP_BODY_KEYS` / `GLOB_BODY_KEYS` 逐键挑选、undefined 键不发），并新增用例锁定（见对照表新增加固行）。`as_user_id` 一律走 query 不进 body（契约 #47–#49 为 query 参数）。
- **`contentDownload` 特殊口径**（照简报逐字执行）：不走 FA `request`；原生 `fetch`，baseURL 取 `import.meta.env.VITE_APP_BASE_API || "/api/v1"`；token 取 `useUserStore().accessToken` 放 `Authorization: Bearer` 头（**token 绝不进 URL**，download 的 query 只有 `uri` 与可选 `as_user_id`）；返回 `Blob` 供 `URL.createObjectURL`；错误解析 `{detail, ov_status}`：`detail` 字符串优先 → `detail.message` → `ov_status` 兜底文案 → HTTP 码兜底 → 网络异常固定文案（现网 F5 口径）。文案走 `ovBrowseCommon` 分域命名空间（zh 与现网逐字一致）。
- `sessionToolResults` 保持宽类型透传，`{tool_results}` 包装解包与现网一致放在页面层（现网 `extractToolResults`，M14c 移植 SessionsPage 时照搬）。

### 1.2 代看条 `frontend/src/views/ov/browse/components/AsUserBar.vue`（M14b.2）

- props：`value: number | null`、`view: { role: string | undefined }`（页面从 `useUserStore().ovMe?.role` 传入，组件无 store 依赖）；事件：`@change(id: number | null)`（Vue 惯例把现网 `onChange` 落为 emit，语义一致）。
- role 为 admin/team_admin 才渲染；user 不渲染且不发用户列表请求（`OVUserAPI.list()` enabled 随角色）。
- 选项 label `username (ov_user_id)`（缺 ov_user_id 退化为纯 username）；缺 username 的条目不参与下拉（简报明文；现网该分支产出空标签选项，此处按简报收紧为过滤）。
- 选中回传 id；清空（EP Select clearable）回传 null；代看激活时黄色 ElAlert「代看模式：正在查看用户 {userId} 的数据，操作将逐条审计」；空态「暂无可代看用户」。

### 1.3 技能页 `frontend/src/views/ov/browse/skills/index.vue`（M14b.3）

- 列容错（name||title 回退、description 缺失显 —、updated_at/updated/modified_at 依次回退后 `fmtDateTime`）；真机形状 `{root_uris, skills, total}` 解包（normalizeSkills，skills/items/data 依次回退）。
- 详情 Drawer（EP `destroy-on-close`、size 560、标题「技能详情 · {name}」）：`skillDetail(name, { include_content: true, include_source: true, as_user_id })`；SKILL.md 内容 `<pre>` 纯文本预渲染（content/text/body 依次回退，缺显「无 SKILL.md 内容」）；详情失败在 Drawer 内降级展示错误原文 + 重试。
- 视角入 key（现网 queryKey 口径）：`watch([drawerOpen, detailName, asUserId])` —— 打开、换条目、切换代看视角均触发详情重查；列表 `watch(asUserId)` 重查。
- 缺 name 条目：详情按钮禁用 + title 提示、点击不发起请求（现网 F7）。

### 1.4 检索页 `frontend/src/views/ov/browse/search/index.vue`（M14b.4）

- find / grep / glob 三模式（EP ElRadioButton）；grep/glob 显示必填 uri 输入（默认 `viking://resources`）。
- **uri 红线**：非 find 模式提交前校验 `viking://` 前缀，不合法内联报错且不发请求（后端 422 兜底）。
- 高级参数：find 的 limit（正整数）与 score_threshold（0~1 数字）、grep/glob 的 node_limit（正整数）；非法输入内联报错且不发请求（现网 F6）。
- 结果抽取：条目可为对象或字符串（hitUri/hitTitle/hitSnippet/hitScore/hitLine/hitUpdatedAt 逐字段容错）；容器键真机分组 resources/skills/memories/sessions/experiences 优先平铺，否则 results/items/matches/files/hits/data 依次回退。
- **个人空间标注**（需求变更 2026-12-01）：`viking://user` 精确值或 `viking://user/` 前缀命中渲染紫色 Tag「个人空间」，结果不隐藏；`viking://users` 不误标。
- 结果条目点击 `router.push({ path: "/browse/resources", query: { uri: target } })`（与现网 `/browse/resources?uri=<encodeURIComponent>` 等价）。
- **视角自动重发**（现网 F2）：`watch([submitted, asUserId])`，检索读当前 asUserId——提交后切换代看视角自动以新 as_user_id 重发。

### 1.5 其他

- 错误提取：新增 `frontend/src/views/ov/browse/components/browse-error.ts`（`extractBrowseErrorMessage`，M13a/M14a 同款三形状兜底），skills/search 两页共用，M14c 资源/会话页可同款复用。
- 文案分域文件六个（zh/en × browse-common / browse-skills / browse-search），顶层命名空间 `ovBrowseCommon` / `ovBrowseSkills` / `ovBrowseSearch`，经 M13p 加载器自动合并，未改两个大文件。
- 未改静态路由、未动 `src/router/**`、`src/utils/http/**`、`src/store/**`、`src/locales/index.ts`、FA 框架文件；未引入任何新依赖。

## 2. 旧用例 → 新用例对照表

### 2.1 请求层：`browse.test.ts`（147 行，9 用例）+ `browse-fs.test.ts`（100 行，7 用例）→ `ov-browse-api.spec.ts`（24 用例）

| 旧用例（pre-fa-migration） | 新用例（ov-browse-api.spec.ts） | 说明 |
| --- | --- | --- |
| skills() 请求 /api/v1/browse/skills 且不携带 as_user_id | skills() 请求 /ov_browse/skills 且不携带 as_user_id（null/undefined 不发） | MSW 捕获 URL → mock request 断言 params（DEC-056 口径） |
| skills({ as_user_id: 7, node_limit: 20 }) 拼装 query；as_user_id null 显式省略 | 同名（as_user_id null 显式省略） | |
| skillDetail(name, params) 命中 /skills/{name} 并透传 include_* 与 as_user_id | 同名 | |
| searchFind(body) POST /search/find：query 进 body、as_user_id 进 query | 同名（路径改 /ov_browse/search/find） | |
| searchFind 不带 as_user_id 时 query 无该参数 | 同名 | |
| searchGrep/searchGlob POST 对应端点，pattern+uri 进 body | 同名 | |
| OV 错误形态 {detail, ov_status} 403：ApiError.message 取 detail 文案 | 403 错误原样 reject（不吞错、不改写文案；页面展示 msg 原文） | 架构差异：现网由 api client 映射文案；FA 由冻结拦截器把后端 msg 装入 HttpError.message。API 层仅保证透传；「文案到达页面」意图由 skills/search 视图 spec 的错误用例锁定 |
| 409 OV_KEY_MISSING：文案「联系管理员重签」原样透出 | 409 OV_KEY_MISSING 错误原样 reject（「联系管理员重签」文案原样透出） | 同上 |
| skills() 响应为 OV 透传数组：未知字段原样保留 | 同名（经 ResponseSchema[Any] 信封 data 透传） | |
| fsTree 透传 uri / level_limit / as_user_id | 同名 | |
| fsLs / fsStat / fsAttrs 透传 uri 与 as_user_id | 同名 | |
| contentRead 透传 uri / offset / limit / raw | 同名（raw 仅 true 时发 "true"） | |
| contentRead 默认不发 raw / offset / limit | 同名 | |
| sessions 四端点透传 as_user_id | sessions 四端点透传 as_user_id，路径参数经 encodeURIComponent | 拆为两条：四端点透传 + 转义加固 |
| contentDownload 走原生 fetch：token 仅在 Authorization 头、不进 URL | 走原生 fetch：token 仅在 Authorization Bearer 头、绝不进 URL；返回 Blob | MSW 捕获 Authorization 头 → vi.stubGlobal fetch 桩断言（内容+尺寸代替 instanceof，jsdom Blob 与 undici Blob 非同类，现网同口径） |
| contentDownload 错误解析 {detail} 文案（409 无 key） | 错误解析 {detail} 文案（409 无 key） | |
| （新增，锁定简报 F5 口径分支） | detail 为对象时取 detail.message；detail 缺失消费 ov_status（F5 兜底文案） | |
| （新增） | detail / ov_status 均缺失时回退 HTTP 码文案；网络异常给固定文案 | |
| （新增，简报红线 #3 从严） | searchFind 白名单外字段不发 body（FindBody extra=forbid，未知字段 422） | 运行时白名单剥离（现网仅类型层约束） |
| （新增，锁定契约 #47–#49 query 口径） | searchGrep as_user_id 走 query 不进 body（GrepBody 白名单不含代看） | |
| （新增） | skillDetail 布尔 false / undefined 省略不发；name 经 encodeURIComponent | |
| （新增） | 无代看时 query 只有 uri；未登录时不带 Authorization 头 | |
| （新增，M14c 契约护栏） | 15 接口方法齐备（#35–#49），与默认导出同源；contentDownload 为独立函数 | |

### 2.2 AsUserBar：`AsUserBar.test.tsx`（5 用例）→ `ov-browse-as-user-bar.spec.ts`（8 用例）

| 旧用例 | 新用例 | 说明 |
| --- | --- | --- |
| user 角色不渲染（自助看板无代看入口） | user 角色不渲染（自助看板无代看入口），且不拉用户列表 | +OVUserAPI.list enabled 断言（简报接入项） |
| admin 渲染代看条与用户选择器；未选择时无代看 Alert | admin 渲染代看条与用户选择器；拉取用户列表填充选项；未选择时无代看 Alert | MSW /api/v1/users → mock OVUserAPI.list（DEC-056） |
| team_admin 同样渲染选择器（后端兜底本团队校验） | 同名 | |
| 选中用户后 onChange(7) 回传 id；受控回填 value=7 后展示代看警示（id 回显） | 选中用户后 change(7) 回传 id；受控回填 value=7 后展示代看警示（id 回显） | antd Select mouseDown 交互 → EP Select click + 可见 popper 选项点击（M13b spec canonical） |
| 清空选择回传 null（退出代看） | 清空选择回传 null（退出代看） | rc-select 清除图标 → EP `.el-select__clear`（hover 监听在 select 根元素） |
| （新增，简报口径） | 选项 label：ov_user_id 有值时为 username (ov_user_id)，缺 username 不参与下拉 | |
| （新增，简报空态口径） | 用户列表为空时下拉空态「暂无可代看用户」 | |
| （新增，容错） | 用户列表请求失败时下拉保持空态不崩（错误由拦截器统一提示） | 与现网「下拉仅表现为空」一致 |

### 2.3 技能页：`SkillsPage.test.tsx`（12 用例）→ `ov-browse-skills-view.spec.ts`（12 用例，1:1 逐条移植）

| 旧用例 | 新用例 | 说明 |
| --- | --- | --- |
| user 角色渲染技能列表：name/description/更新时间容错展示，缺失列显 — | 同名 | antd Table → EP ElTable；fmtDateTime UTC 口径 |
| admin 视角含代看条（user 视角不含） | 同名 | |
| 行详情按钮打开 Drawer：调 skillDetail(include_content&include_source) 并渲染 SKILL.md 内容 | 同名 | URL 断言 → mock 调用参数断言 |
| 代看视角切换后打开详情：skillDetail 携带 as_user_id 且视角入 key 重查 | 代看视角切换后打开详情：skillDetail 携带 as_user_id 且列表随视角重查 | |
| 切回本人视角：列表重查且请求不含 as_user_id | 同名（含「仅一次列表请求携带 as_user_id」护栏） | |
| 详情请求失败（OV 409 OV_KEY_MISSING）时 Drawer 内错误降级展示 detail 文案 | 同名 | |
| 列表请求失败（OV 403）时页面 Alert 展示错误原文与重试，而非空表假成功 | 同名 | |
| 重试成功后列表恢复渲染 | 同名 | |
| 真机形状 {skills:[...]} 包装：列表正常解包渲染 | 同名 | |
| 空列表渲染空态占位 | 同名 | antd .ant-empty → EP `.el-table__empty-block` |
| 详情 Drawer 内容以纯文本预渲染（pre 容器），无 markdown 依赖 | 同名 | `pre.tagName === "PRE"` 与 textContent 含原文等价断言 |
| 条目缺 name 时详情按钮禁用、不发起详情请求 | 同名 | |

### 2.4 检索页：`SearchPage.test.tsx`（17 用例）→ `ov-browse-search-view.spec.ts`（17 用例，1:1 逐条移植）

| 旧用例 | 新用例 | 说明 |
| --- | --- | --- |
| 语义 find 模式：输入 query 提交 → POST /search/find 携带 body {query} | 同名（路径 /ov_browse/search/find） | |
| 三模式切换：grep/glob 模式显示必填 uri 输入（默认 viking://resources） | 同名（含默认值实断言） | antd Radio → EP ElRadioButton |
| grep/glob 模式 uri 缺 viking:// 前缀：内联错误且不发请求 | 同名（并断言三个 search 方法均未调用） | |
| glob 模式合法 uri 提交：POST /search/glob body {pattern, uri} | 同名 | |
| grep 模式提交：POST /search/grep，命中列表渲染行号与片段 | 同名 | 行号 "L3" 渲染等价断言 |
| 结果条目点击跳转 /browse/resources?uri=<path> | 同名（跳转参数锁定） | 现网探针路由 → memory router `currentRoute` 真实断言（path + query.uri） |
| as_user_id 注入：admin 选择代看后提交 find，query 携带被选用户 id | 同名（as_user_id 断言在调用参数上） | |
| 真机形状 find 分组响应：resources/skills 命中平铺渲染并标注个人空间 | 同名（含两个 Tag、分数 0.7030） | |
| find 高级参数：limit/score_threshold 进入 body | 同名 | |
| grep 高级参数：node_limit 进入 body；非数字内联报错且不发请求 | 同名 | |
| 提交后切换代看视角：检索自动重发并携带新 as_user_id | 同名 | queryFn 读当前 asUserId → watch([submitted, asUserId]) |
| 检索失败（OV 403）时 Alert 展示错误原文而非空结果假成功 | 同名 | |
| 个人空间标注：viking://user/ 前缀命中渲染「个人空间」Tag，且结果不被隐藏 | 同名 | |
| 个人空间标注：viking://user 精确值同样标注 Tag | 同名 | |
| 个人空间标注：全局空间命中不渲染 Tag | 同名 | |
| 个人空间标注：viking://users 相似前缀不误标 | 同名 | |
| find 结果字段容错：未知形态条目不崩溃，缺字段列显 — | 同名 | |

**合计**：现网 9 + 7 + 5 + 12 + 17 = **50 条** browse 域用例，全部有去向（50 条移植 + 11 条新增加固 = 新 61 条）；无遗漏。

## 3. TDD 证据（RED → GREEN）

- **请求层**：先写 `ov-browse-api.spec.ts` 运行 → RED（`Failed to resolve import "@/api/ov/browse"`，Test Files 1 failed / no tests）→ 实现 `browse.ts` → 22/24（暴露两处缺陷：mock 的 @utils 整体替换破坏 user store 的 Auth 导入——改 `importOriginal` 局部替换；白名单剥离缺失——补 `pickBody` 运行时白名单）→ **24/24 GREEN**。测试先于实现抓到真实缺陷，非摆设。
- **AsUserBar**：先写 `ov-browse-as-user-bar.spec.ts` 运行 → RED（resolve fail）→ 实现组件 → 7/8（清除按钮定位失败：EP 2.14 的 mouseenter 监听在 select **根元素**而非 `.el-select__wrapper`）→ 修正测试辅助 → **8/8 GREEN**。
- **技能页**：spec 与实现同批落盘，首跑 11/12（抽屉可见性判断错误：EP Drawer 的 v-show 挂在 `.el-overlay` 上，面板本身不带 display）→ 修正 `visibleDrawer` 辅助 → **12/12 GREEN**。
- **检索页**：spec 与实现同批落盘 → 首跑 **17/17 GREEN**。
- 说明：前两项为严格 RED→GREEN；技能页与检索页的 spec 与实现同批交付（RED 阶段未单独运行），但三处「失败→定位→修复」循环均由 spec 抓出真实缺陷（导入形状、EP 交互 DOM、EP 过渡结构），测试先行的价值已在过程中兑现。

## 4. 验收命令完整输出

### 4.1 `pnpm install --frozen-lockfile`（exit 0）

```
+ vue-demi 0.14.10
+ vue-eslint-parser 10.4.0
+ vue-tsc 3.2.9

Done in 38.2s using pnpm v12.11.2

[exited with code 0]
```

最终提交态复跑：`✓ Lockfile passes supply-chain policies (verified 6h ago)` / `Lockfile is up to date, resolution step is skipped` / `Done in 213ms using pnpm v12.11.2`

### 4.2 `pnpm run type-check`（exit 0）

```
$ vue-tsc --noEmit
（无输出，退出码 0）
```

（中途修复过三处类型错误：buildQuery 的 opts 收窄为 `BrowseViewParams`；contentDownload 文案改用 `i18n.global.t` 的命名参数形态 `$t` 单参签名不支持插值——以 `translate` 局部 cast 解决，未改冻结文件。）

### 4.3 `pnpm test`（全绿）

```
$ vitest run

 RUN  v4.1.7 D:/python-workspace/openviking_dashboard/.claude/worktrees/agent-abe942d4af1f53837/frontend

 Test Files  39 passed (39)
      Tests  370 passed (370)
   Start at  20:59:17
   Duration  29.36s (transform 106.57s, setup 0ms, import 214.65s, tests 50.91s, environment 106.43s)
```

其中本任务新增：`ov-browse-api.spec.ts` 24 条、`ov-browse-as-user-bar.spec.ts` 8 条、`ov-browse-skills-view.spec.ts` 12 条、`ov-browse-search-view.spec.ts` 17 条，共 **61 条**。

### 4.4 `pnpm run build`（exit 0）

```
dist/js/exceljs.B67A_i09.js    930.33 kB │ gzip: 255.62 kB
dist/js/iconify-icons.DEmFIcYG.js  2,670.77 kB │ gzip: 329.45 kB
✓ built in 48.65s
（退出码 0）
```

### 4.5 diff 边界（BASE = 171a02d）

```
$ git diff --stat 171a02d -- . ':!frontend'
（空）

$ git diff --stat 171a02d -- frontend/contract frontend/scripts/contract-check.mjs frontend/src/router \
    frontend/src/utils/http frontend/src/store frontend/src/locales/index.ts \
    frontend/src/locales/langs/zh.json frontend/src/locales/langs/en.json
（空）

$ git diff --stat 171a02d -- frontend/src/types/auto-imports.d.ts frontend/src/types/components.d.ts
 frontend/src/types/components.d.ts | 1 +
 1 file changed, 1 insertion(+)
```

- `components.d.ts` +1 行：`AsUserBar: typeof import('./../views/ov/browse/components/AsUserBar.vue')['default']`（unplugin-vue-components 扫描新增组件自动生成），已按简报验收第 6 条一并提交并在本节说明。
- `auto-imports.d.ts`：内容无变化（工作区仅 CRLF 噪声，提交归一化后无 diff）。

## 5. 新增文件清单

```
frontend/src/api/ov/browse.ts                                    # 请求层全量（#35–#49）
frontend/src/views/ov/browse/components/AsUserBar.vue            # 代看条（M14c 复用）
frontend/src/views/ov/browse/components/browse-error.ts          # 页面错误提取（skills/search 共用）
frontend/src/views/ov/browse/skills/index.vue                    # 技能页
frontend/src/views/ov/browse/search/index.vue                    # 检索页三模
frontend/src/locales/langs/ov/browse-common.zh.json / .en.json   # ovBrowseCommon（代看条 + browse 共用错误文案）
frontend/src/locales/langs/ov/browse-skills.zh.json / .en.json   # ovBrowseSkills
frontend/src/locales/langs/ov/browse-search.zh.json / .en.json   # ovBrowseSearch
frontend/src/__tests__/ov-browse-api.spec.ts                     # 24 用例
frontend/src/__tests__/ov-browse-as-user-bar.spec.ts             # 8 用例
frontend/src/__tests__/ov-browse-skills-view.spec.ts             # 12 用例
frontend/src/__tests__/ov-browse-search-view.spec.ts             # 17 用例
```

## 6. 给 M14c 的接口说明（资源页 / 会话页直接 import）

### 6.1 `OVBrowseAPI`（`frontend/src/api/ov/browse.ts`，命名 + 默认双导出）

全部方法返回 `Promise<AxiosResponse<ApiResponse<T>>>`（取载荷：`response.data.data`）。全部方法（除 `contentDownload`）末参接受代看视角：

```ts
interface BrowseViewOpts { as_user_id?: number }          // 方法实参口径
interface BrowseViewParams { as_user_id?: number | null } // body/参数叠加口径；null/undefined 不发

// fs 域（#37–#40）
OVBrowseAPI.fsTree(uri: string, opts?: BrowseViewOpts & { level_limit?: number }): Promise<ApiResponse<BrowseFsNode>>
OVBrowseAPI.fsLs(uri: string, opts?: BrowseViewOpts): Promise<ApiResponse<BrowseFsNode[]>>
OVBrowseAPI.fsStat(uri: string, opts?: BrowseViewOpts): Promise<ApiResponse<Record<string, unknown>>>
OVBrowseAPI.fsAttrs(uri: string, opts?: BrowseViewOpts): Promise<ApiResponse<Record<string, unknown>>>

// content 域（#41）
OVBrowseAPI.contentRead(uri: string, opts?: BrowseViewOpts & { offset?: number; limit?: number; raw?: boolean }): Promise<ApiResponse<unknown>>

// sessions 域（#43–#46）
OVBrowseAPI.sessionList(opts?: BrowseViewOpts): Promise<ApiResponse<BrowseSession[]>>
OVBrowseAPI.sessionDetail(id: string, opts?: BrowseViewOpts): Promise<ApiResponse<BrowseSessionDetail>>
OVBrowseAPI.sessionContext(id: string, opts?: BrowseViewOpts): Promise<ApiResponse<Record<string, unknown>>>
OVBrowseAPI.sessionToolResults(id: string, opts?: BrowseViewOpts): Promise<ApiResponse<Record<string, unknown>[]>>
//   注意：{tool_results} 包装解包在页面层做（照现网 SessionsPage 的 extractToolResults：
//   数组直取 / 对象包装 tool_results|results|items 依次回退），接口层保持宽类型透传。

// skills / search 域（#35 / #36 / #47–#49）
OVBrowseAPI.skills(params?: BrowseSkillListParams): Promise<ApiResponse<BrowseSkillItem[]>>
//   BrowseSkillListParams = { as_user_id?: number | null; node_limit?: number | null }
//   响应可能是数组或真机包装 {root_uris, skills, total}——解包照 SkillsPage 的 normalizeSkills。
OVBrowseAPI.skillDetail(name: string, params?: BrowseSkillDetailParams): Promise<ApiResponse<BrowseSkillDetail>>
//   BrowseSkillDetailParams = { as_user_id?, include_content?, include_files?, include_source?, level? }
//   include_* 布尔 true 时发 "true"，false/undefined 省略。
OVBrowseAPI.searchFind(body: BrowseFindBody): Promise<ApiResponse<Record<string, unknown>>>
OVBrowseAPI.searchGrep(body: BrowseGrepBody): Promise<ApiResponse<Record<string, unknown>>>
OVBrowseAPI.searchGlob(body: BrowseGlobBody): Promise<ApiResponse<Record<string, unknown>>>
//   BrowseFindBody  = { query: string; limit?; score_threshold?; filter?; tags?; level?; read_content? } & BrowseViewParams
//   BrowseGrepBody  = { pattern: string; uri: string; exclude_uri?; case_insensitive?; node_limit?;
//                       level_limit?; tags?; include_tags?; before_context?; after_context? } & BrowseViewParams
//   BrowseGlobBody  = { pattern: string; uri: string; node_limit?; extra_fields?; tags?; include_tags? } & BrowseViewParams
//   as_user_id 走 query（从 body 剥离）；body 运行时按白名单挑键，未知字段一律不发。
```

### 6.2 `contentDownload`（#42 裸流式，独立函数）

```ts
import { contentDownload, OVBrowseAPI } from "@/api/ov/browse"; // 或 import OVBrowseAPI from "@/api/ov/browse"

const blob: Blob = await contentDownload(uri: string, opts?: BrowseViewOpts);
// 行为：原生 fetch `${import.meta.env.VITE_APP_BASE_API || "/api/v1"}/ov_browse/content/download?uri=...[&as_user_id=...]`
//       token 取 useUserStore().accessToken → Authorization: Bearer（不进 URL）；返回 Blob。
//       下载触发（页面层）：
//         const url = URL.createObjectURL(blob); const a = document.createElement("a");
//         a.href = url; a.download = filename; a.click(); URL.revokeObjectURL(url);
// 错误：reject Error（文案已按 {detail} → detail.message → ov_status → HTTP 码 → 网络异常 解析好，直接展示 error.message）。
```

### 6.3 `AsUserBar`（`frontend/src/views/ov/browse/components/AsUserBar.vue`）

```vue
<AsUserBar
  :value="asUserId"                       <!-- number | null，null = 本人视角 -->
  :view="{ role: userStore.ovMe?.role }"  <!-- 组件无 store 依赖，页面传角色 -->
  @change="asUserId = $event"             <!-- (id: number | null) => void；选中回传 id，清空回传 null -->
/>
```

视角变化后的重查由页面自己 watch `asUserId`（本任务两页的口径：列表/检索随视角自动重发；详情在 Drawer 打开期间换视角也重查）。渲染规则组件内自洽：admin/team_admin 渲染、user 返回空；数据源 `OVUserAPI.list()` 仅在管理者角色发起。

### 6.4 页面错误提取

```ts
import { extractBrowseErrorMessage } from "@/views/ov/browse/components/browse-error";
// (error: unknown) => string：HttpError.message 优先 → Error.message → 信封 data.msg → String(error)
```

### 6.5 结果跳转（M14c 资源页接手）

检索页结果条目点击后 `router.push({ path: "/browse/resources", query: { uri: target } })`——M14c 的资源页按现网口径读取 `route.query.uri` 预置树定位（现网 ResourcesPage 行为）。

## 7. 给 M15 / M17 的说明

- **M15a（拦截器消重）**：browse 三处错误位（技能列表 Alert、检索 Alert、详情 Drawer Alert）都是页面内就地展示 + 「重试」按钮；FA 拦截器对 4xx/5xx 的全局 toast 按简报未做消重，M15a 收口时请把 OV 域页面内错误位的全局 toast 一起去重。`contentDownload` 不经过拦截器（原生 fetch），不受影响。
- **M15b（生成类型替换）**：`browse.ts` 的手写类型对齐现网 `api.generated.ts` 的 `FindBody` / `GrepBody` / `GlobBody` 与 `/api/v1/browse` 各操作 schema；响应一律 `ResponseSchema[Any]`（宽 `Record<string, unknown>` 透传），M15b 替换时接口形状与页面零改动。
- **M17（对照汇总）**：browse 域现网 4 个测试文件（browse.test.ts 9、browse-fs.test.ts 7、AsUserBar.test.tsx 5、SkillsPage.test.tsx 12、SearchPage.test.tsx 17 —— 合计 50 条）全部去向见 §2 对照表；`ov-browse-api.spec.ts` 的「错误文案透传」两条是对现网 ApiError 映射用例的架构等价移植（FA 下文案映射在冻结拦截器），M17 汇总时按此口径核对。
- **权限矩阵交叉断言（M17）**：browse 15 端点统一 `ov:browse:view`（admin/team_admin/user 三角色可用，§3.2 第 19 行）；页面级行为差异是角色相关渲染（AsUserBar 可见性），已由本任务 spec 覆盖。

## 8. 关切点

1. **拦截器全局 toast 与页面内错误展示并存**（简报明示 M15a 消重，未自行处理）：技能/检索页错误位与全局 toast 会同时出现，真机联调（M10 后）观感有重复，属已知过渡态。
2. **`contentDownload` 错误文案走 i18n**：现网这三条是硬编码中文；简报要求分域文案，故 zh 与现网逐字一致、en 为意译。行为（文案内容）在中文 locale 下与现网零差异。
3. **白名单 body 运行时剥离是对现网的显式收紧**：现网未知字段运行时会透传（仅 TS 类型约束），简报红线 #3 明文「未知字段一律不发」——按简报执行并新增用例锁定。若 M10 联调发现后端放宽 extra=forbid，此口径仍向前兼容（白名单内字段不受影响）。
4. **AsUserBar 缺 username 不参与下拉**：简报明文；现网实现该分支产出空标签选项（无过滤）。按简报从严执行，与现网行为有一处微小差异（现网夹具未覆盖该分支，属现网潜在缺陷的修复）。
5. **测试写法的两处 EP 结构依赖**：清除按钮 hover 监听在 `.el-select` 根元素、抽屉 v-show 挂在 `.el-overlay`——测试辅助函数已注释说明；EP 升级若改这两处 DOM，spec 定位需同步（与 M13 系列同样的维护面）。
6. **503 中断一次**（控制器已知情）：恢复后先做了保护性 WIP 提交 `02f931c`（内容与最终形态一致），最终实现以其后续提交 `8f47ffc` 收口；无遗留半成品。
7. **`browse-error.ts` 的文件归属**：放在 `src/views/ov/browse/components/` 下（M14c 资源/会话页可复用），不在简报枚举清单里但也不属于 M14c 的 `resources/**`、`sessions/**`，无合并冲突面；已在此报备。

## 9. 提交列表

| SHA | 主题 |
| --- | --- |
| `02f931c` | wip(frontend): M14b 保护性提交——browse 请求层全量、代看条与技能页（请求层/代看条/技能页 spec 已绿，检索页待续） |
| `8f47ffc` | feat(frontend): M14b.2 检索页三模（find/grep/glob）——uri 前缀红线内联校验、个人空间标注、代看视角自动重发（现网 SearchPage 17 用例逐条移植） |
