# Task M14c 报告：资源浏览页（双栏树）+ 会话页（时间线）

- 状态：**DONE**（门禁四件套全绿）
- 基点：`c8fbd7b`（开工检查发现 worktree HEAD 在 `c4f12af`，按简报 `git merge c8fbd7b` 对齐——实际为 fast-forward，`c4f12af` 是 `c8fbd7b` 的祖先；无 rebase、无历史重写）
- 提交：
  - `6e263da` feat(frontend): M14c.1 资源浏览页（双栏树+预览+下载）——默认根 viking:// 过滤个人空间、?uri= 深链不拦截（现网 ResourcesPage 20 用例逐条移植）
  - `a27a29b` feat(frontend): M14c.2 会话页（列表+时间线详情）——context.parts 组装时间线、折叠区失败与空区分（现网 SessionsPage 11 用例逐条移植）
  - 本报告文件随后以 `docs(sdd)` 提交

---

## 1. 交付清单（新增文件，全部在 frontend/ 内）

| 文件 | 说明 |
| --- | --- |
| `frontend/src/views/ov/browse/resources/index.vue` | M14c.1 资源页（598 行）：左树（fsTree level_limit=2）+ 右列表（fsLs）+ 预览（ElDialog）+ 下载（contentDownload）；`shouldHideUri` 纯函数由非 setup 块导出供测试/复用 |
| `frontend/src/views/ov/browse/resources/TreeNav.vue` | 资源页私有递归树组件（现网 ResourcesPage.TreeNav 逐语义移植；SFC 文件名隐式自引用） |
| `frontend/src/views/ov/browse/sessions/index.vue` | M14c.2 会话页（504 行）：列表 + 详情 Drawer（时间线 + context / tool-results 折叠区） |
| `frontend/src/locales/langs/ov/browse-resources.zh.json` / `.en.json` | `ovBrowseResources` 命名空间；zh 与现网原文逐字一致（资源浏览/个人空间视角/跳转/目录/文件/预览/下载/暂无条目/节点过多，已截断（has_more）等） |
| `frontend/src/locales/langs/ov/browse-sessions.zh.json` / `.en.json` | `ovBrowseSessions` 命名空间；zh 与现网原文逐字一致（会话记录/上下文/工具结果/无工具结果/暂无会话/结果 #{index} 等） |
| `frontend/src/__tests__/ov-browse-resources-view.spec.ts` | 现网 ResourcesPage.test.tsx 20 条逐条移植 |
| `frontend/src/__tests__/ov-browse-sessions-view.spec.ts` | 现网 SessionsPage.test.tsx 11 条逐条移植 |

未改动：`src/api/ov/browse.ts`、`AsUserBar.vue`、`browse-error.ts`（只 import）；`src/router/routes.ts`、`src/locales/index.ts`、两个大文案文件、guards/MenuProcessor/route-loader/http/user.store（未触碰）。视图路径按 DEC-036 落在 `ov/browse/resources/index` 与 `ov/browse/sessions/index`（`OV_VIEW_PATHS` 常量 M12 已含，无需改）。

## 2. 行为口径要点（与现网逐条对齐的实现说明）

- **默认根与个人空间过滤**：`shouldHideUri`（viking://user 精确值或 viking://user/ 前缀）逐字移植；过滤只作用于「列出上级/根层」——`currentUri` 本身命中个人空间时树与列表不过滤（F1 口径，深链进入 `viking://user/default` 非空渲染）；`?uri=` 命中前缀时标题旁显「个人空间视角」Tag 且不拦截（fsLs 照发）。
- **`?uri=` 深链**：合法（`viking://` 前缀）直接定位并 fsLs 该目录；非法回退 `viking://` 全局根、路由 watcher 忽略非法值（现网 `searchParams.get` + `startsWith` 口径）；同页 query 变化（watch route.query.uri）同步地址与数据（F2 口径）。uri 前缀校验是页面唯一防线，navigate/jump 双重守卫。
- **树**：fsTree `level_limit=2`；`normalizeTreePayload` 容错（数组 / {nodes|tree|items|children|root|node} 包装 + has_more/hasMore）；`buildNestedTree` 按 uri 父路径组装扁平数组（真机 v0.5.5）；has_more 显示「节点过多，已截断（has_more）」。
- **真机形状容错**：`isDir`（isDir 布尔 → type 字符串 → children+扩展名启发）、`nodeLabel`（name → rel_path 尾段 → uri 尾段 → (未命名)）、`nodeUpdatedAt`（updated_at → modTime → modified_at）、`formatSize`（B/KB/MB/—）、`previewTextOf`（裸字符串 → content/text/data → JSON）逐段移植。
- **预览**：contentRead 后 ElDialog 展示纯文本 `<pre>`（markdown 不解析，无新依赖）；413 由 FA 冻结拦截器并入 HttpError.message（现网 {detail, ov_status} 信封的等价迁移）。
- **下载**：只用 M14b `contentDownload`（原生 fetch + Bearer，token 不进 URL）；页面只做 Blob → `URL.createObjectURL` → `a[download]` → click → `revokeObjectURL`；错误直接展示解析好的 `error.message`（{detail} → detail.message → ov_status 兜底链在 M14b 已完成）。
- **代看**：AsUserBar `value/@change` 受控；`as_user_id` 透传给 fsTree/fsLs/contentRead/contentDownload/sessionList/sessionDetail/sessionContext/sessionToolResults（`asUserId ?? undefined`，null 不发参）；视角变化 watch 自动重查列表与（Drawer 打开期间的）详情三件套。
- **会话时间线**：`detailMessages = detail.messages + context.messages`；`messageText` content → parts[].text join → JSON；role Tag user=蓝(primary)/assistant=绿(success)/其余默认；时间 fmtDateTime（UTC YYYY-MM-DD HH:mm，空值 —）。
- **折叠区**：context / tool-results 默认收起；失败呈独立 ElAlert 不误显「无工具结果」（F3 口径）；`extractToolResults`（数组直取 / {tool_results|results|items} 解包）、`toolResultLabel`（tool/name/id → 结果 #N）逐段移植。
- **uri 红线**：页面自身不构造非 `viking://` 请求（navigate/jump 守卫 + currentUri 只能从合法深链/树 key 进入）；`?uri=` 非法值按现网行为回退全局根不报错。
- **敏感纪律**：无 console / localStorage / URL 写入 OV 数据；下载 URL 只有 uri 与可选 as_user_id。

## 3. 现网 31 条用例逐条对照表

### 3.1 ResourcesPage.test.tsx（20 条 → `ov-browse-resources-view.spec.ts`）

| # | 现网用例名 | 新 spec 用例名 | 断言要点（现网 → 新） |
| --- | --- | --- | --- |
| 1 | 树初始化：fsTree 根路径 level_limit=2，右侧列出根下条目 | 同名（describe ResourcesPage） | 现网断言 MSW 捕获 fs/tree URL `uri=viking%3A%2F%2F`+`level_limit=2`+fs/ls 存在 → 新断言 `fsTree("viking://",{level_limit:2})`、`fsLs("viking://")`、readme.md 渲染 |
| 2 | ?uri= query 初始化：直接定位到指定目录并 fsLs 该目录 | 同名 | 现网断言 ls 请求 URL 含 docs → 新断言 `fsLs("viking://resources/docs")` 被调用 |
| 3 | 节点展开懒加载：点击树中目录触发 fsLs 子目录请求 | 同名 | 点击树内 docs 按钮 → guide.md 渲染 + `fsLs("viking://resources/docs")`（F6：断言渲染结果而非仅请求） |
| 4 | 预览：文本文件点击预览调 contentRead 并展示内容 | 同名 | 现网断言 content/read 请求 URL + `# hello` → 新断言 `contentRead("viking://resources/readme.md")` + 弹窗文本含 `# hello` |
| 5 | 413 大内容错误展示 | 413 大内容错误展示（后端 CONTENT_TOO_LARGE，文案由拦截器并入 HttpError.message） | 现网 `setBrowseReadError(413,{detail})` 经 MSW 413 → 新 `contentRead` 替身 reject `HttpError("内容超过单次读取上限（1MB）",413)`，断言弹窗展示同文案（文案解析移至 FA 冻结拦截器，注入层等价替换） |
| 6 | 下载走原生 fetch：token 不进 URL，触发浏览器下载 | 下载走 contentDownload：触发浏览器下载（token 不进 URL） | 现网断言 fetch URL/Authorization 头 → 新按简报口径 mock 模块级 `contentDownload`，断言调用参数 `(uri, {as_user_id})`（无 token 类键）+ createObjectURL/anchor.click/download="readme.md"/revokeObjectURL；Bearer 形态由 M14b 请求层测试锁定（DEC-056 职责切分） |
| 7 | 下载错误解析 {detail} 文案 | 同名 | 现网 `setBrowseDownloadError(409,{detail})` → 新 `contentDownload` reject `Error("该账号尚未托管 OpenViking key，请联系管理员重签")`（M14b 已完成 {detail} 解析），断言 download-error Alert 展示「联系管理员重签」 |
| 8 | 下载错误仅 {ov_status}：展示 OV 状态兜底文案 | 同名 | reject `Error("下载失败（OV 502）")` → Alert 展示兜底文案（现网 502+{ov_status:502}） |
| 9 | OV 错误降级：fs 请求失败呈错并可重试 | 同名 | fsTree/fsLs reject → 现网 getAllByText ≥1 → 新断言 tree-error 与 ls-error 两个错误位均呈错 + 重试按钮存在 + 重试重发 fsTree |
| 10 | 空态：目录无条目显示空提示 | 同名 | ls=[] → 「暂无条目」（ElTable empty-text） |
| 11 | 二进制文件不给预览按钮、仅提供下载 | 同名 | pic.png：无「预览」按钮、有「下载」按钮 |
| 12 | viking://user/ 前缀与 viking://user 精确值均隐藏（纯函数） | 同名（describe shouldHideUri 纯函数） | 4 个 true 值逐值断言，一字未改 |
| 13 | 其余全局空间保留（resources/memories/用户名相似前缀不误伤） | 同名 | 9 个 false 值（含 users/username/null/undefined）逐值断言 |
| 14 | 默认根探测 viking://（fsTree 全局根），过滤 user/ 子树后渲染根节点 | 同名（describe ResourcesPage 全局根与个人空间） | fsTree("viking://") + memories/sessions 渲染 + 树容器文本不含 "user" |
| 15 | ?uri= 命中 viking://user/ 前缀显示「个人空间视角」Tag 且不拦截 | 同名 | personal-space-tag 存在 + `fsLs("viking://user/default")` 仍发出 |
| 16 | 非个人空间 uri 不显示个人空间 Tag | 同名 | uri=viking://resources → 无 tag |
| 17 | 深链进入 viking://user/default：树与列表不过滤（非空渲染） | 同名 | tag 存在 + 树含 memories + profile.md 渲染（F1） |
| 18 | 真机形状节点：isDir/rel_path/modTime 容错渲染（目录可点击、时间列有值） | 同名 | rel_path 尾段展示 + 目录 Tag ≥1 + endpoints 为可点按钮 + 时间列 `2026-12-11 08:29`（现网断言非「—」，新 spec 按 fmtDateTime UTC 口径锁定具体值，同意图更强） |
| 19 | 扁平数组 tree + has_more：按 uri 父路径组装嵌套树并提示截断 | 同名 | endpoints 按钮位于 agent 的 li 内（closest("li").contains）+ 补 `{nodes,has_more:true}` 包装断言 tree-truncated「节点过多，已截断（has_more）」（现网夹具未断言提示，本条为用例名承诺的加强） |
| 20 | 同页 query 变化：地址栏 uri 更新后重新 fsLs 新目录 | 同名 | 地址输入 viking://resources/docs + Enter → 地址栏 query.uri 更新 + `fsLs("viking://resources/docs")`（F2） |

### 3.2 SessionsPage.test.tsx（11 条 → `ov-browse-sessions-view.spec.ts`）

| # | 现网用例名 | 新 spec 用例名 | 断言要点（现网 → 新） |
| --- | --- | --- | --- |
| 1 | 列表渲染会话行：名称/时间/状态 | 同名 | 默认会话/迁移会话/active 精确文本渲染 |
| 2 | 行点击进入详情：加载详情+context+tool-results，时间线按序渲染 | 同名 | 现网断言 /sessions/sess-1/context、/tool-results 请求 → 新断言 `sessionDetail/sessionContext/sessionToolResults("sess-1")` 三调用 + 时间线「你好」「你好，有什么可以帮你？」按序 + user/assistant role 标签 |
| 3 | tool-results 默认收起，点击展开 | 同名 | 收起态无「结果文本」；点外层「工具结果」→ 点内层「search」→ 内容出现（antd 两级 Collapse → EP ElCollapse 嵌套；折叠内容 v-if 惰性渲染以保持现网「收起态不存在」断言语义） |
| 4 | context 区折叠展示 | 同名 | 收起态无「上下文摘要」；展开后出现 |
| 5 | 代看视角切换经 AsUserBar 注入 as_user_id | 同名 | 现网断言 MSW URL 含 as_user_id=3 → 新断言 `sessionList({as_user_id:3})`（pickImpersonateUser("alice (alice)") 同款辅助） |
| 6 | context 请求失败：展开后显示错误 Alert 而非空 body | 同名 | 现网 `setBrowseContextError(500,{detail})` → 新 `sessionContext` reject `HttpError("context upstream error",500)`，展开见错误文案 |
| 7 | tool-results 请求失败：显示错误 Alert，不误显「无工具结果」 | 同名 | reject → 错误文案出现 + 全文不含「无工具结果」 |
| 8 | 真机形状会话行：session_id/uri 渲染、行点击按 session_id 打开详情 | 同名 | uri 尾段 sess-real-1 作标题 + `sessionDetail("sess-real-1")`（session_id 优先于 id） |
| 9 | 真机形状消息：详情无 messages 时时间线从 context.parts[].text 组装 | 同名 | detail 仅元数据（message_count:2）→ 真机问题/真机回答渲染 |
| 10 | 真机形状 tool-results：{tool_results:[...]} 包装解包渲染、非「无工具结果」 | 同名 | 解包后「结果 #1」「结果 #2」（tool_name 不在 tool/name/id 宽匹配内 → 序号兜底，与现网一致）+ 无「无工具结果」+ 展开「结果 #1」见「匹配 3 条」 |
| 11 | OV 错误降级：列表失败呈错 | 同名 | 渲染前注入 reject → 错误 Alert；点重试 → 错误保持 + `sessionList` ≥2 次（现网断言重试后错误再现） |

**覆盖结论**：现网两文件 31 条全部移植，无遗漏、无合并拆分；断言意图不变，注入层由 MSW → vi.mock 模块替身等价替换（DEC-052/DEC-056）。

## 4. 验收命令原样输出

```text
$ pnpm install --frozen-lockfile
Lockfile is up to date, resolution step is skipped
Dependencies are fixed by --frozen-lockfile
+ vue-demi 0.14.10
+ vue-eslint-parser 10.4.0
+ vue-tsc 3.2.9

Done in 40.2s using pnpm v12.11.2
```

```text
$ pnpm type-check
$ vue-tsc --noEmit
（exit 0，无输出）
```

```text
$ pnpm test
RUN  v4.1.7 D:/python-workspace/openviking_dashboard/.claude/worktrees/agent-a58a836781e089d81/frontend

 Test Files  41 passed (41)
      Tests  401 passed (401)
   Start at  21:46:19
   Duration  54.98s (transform 238.85s, setup 0ms, import 447.63s, tests 74.13s, environment 202.65s)

（既有 370 + 本任务 31 = 401 全绿；Resources 20 + Sessions 11）
```

```text
$ pnpm build
$ vue-tsc --noEmit && vite build
...
dist/js/element-plus.DXHqNzLv.js    911.80 kB │ gzip: 273.11 kB
dist/js/exceljs.B67A_i09.js         930.67 kB │ gzip: 255.20 kB
dist/js/iconify-icons.DEmFIcYG.js  2,670.77 kB │ gzip: 329.45 kB
✓ built in 1m 59s
（exit 0）
```

```text
$ git diff --stat c8fbd7b -- . ':!frontend'
（空）
$ git diff --stat c8fbd7b -- frontend/contract frontend/scripts/contract-check.mjs frontend/src/router frontend/src/utils/http frontend/src/store frontend/src/locales/index.ts frontend/src/locales/langs/zh.json frontend/src/locales/langs/en.json
（空）
```

生成的声明文件（`src/types/auto-imports.d.ts`、`components.d.ts`）：构建后 `git diff` 内容为空（仅 autocrlf=true 的换行幻影状态），**无变化、未提交**。

## 5. 非阻塞关切

1. **EP ElTable 的 `.hidden-columns` 度量副本**：EP 会把列模板在 `.hidden-columns` 里以空 `row` 渲染一份用于测宽，`wrapper.findAll("button")` 会先命中它——两个 spec 的 `findButtonMaybe` 已过滤并注释。EP 升级若改该 DOM 结构，按钮定位需同步（与 M13/M14b 同类维护面）。这也是调试期发现的唯一坑（预览/下载最初命中空壳 row 导致 `contentRead("")`）。
2. **下载三条用例的断言形态迁移**（简报口径）：`contentDownload` mock 到模块级函数后，token 走 Bearer 头不进 URL 的形态由 M14b `ov-browse-api.spec.ts` 锁定；M14c 侧断言调用参数 + Blob→a[download] 触发链。现网 6 条断言（URL 含 uri、URL 无 token、Authorization 头、createObjectURL、anchor.append、download 名）全部有对应物，无遗漏。
3. **错误注入层等价替换**：413 / 下载错误×2 / fs 列表错误 4 条现网用例经 MSW 注入 `{detail, ov_status}` HTTP 响应；FA 下 OV 错误文案解析在 FA 冻结拦截器（列表/读路径）与 contentDownload（下载路径）内完成，spec 以同文案的 `HttpError`/`Error` reject 注入——文案断言意图不变。
4. **折叠面板惰性渲染**：antd Collapse 非活动面板初始不渲染内容（forceRender=false）；EP ElCollapseItem 为 v-show 常驻。为保持「收起态断言不存在」的现网断言语义，折叠内容按 `openPanels` 用 v-if 惰性渲染（首次展开后保留，与 antd 行为一致）。等价实现而非行为变更。
5. **资源页树加载态微差**：现网 react-query 同 key 重试时保留旧树（isLoading=false）；移植统一为 treeLoading 期间隐藏树内容（含重试瞬间）。无测试面、无行为面（数据口径一致）。
6. **R19 加强断言**：用例名承诺「提示截断」但现网夹具（数组形态）未覆盖提示；移植补 `{nodes, has_more:true}` 包装的 tree-truncated 断言。同一意图加强，无行为变更。
7. **TreeNav 递归自引用**：用 SFC 文件名隐式自引用（Vue 官方支持，vue-tsc 通过）；若未来改名 `TreeNav.vue`，其模板内 `<TreeNav>` 标签需同步。
8. **503/网关中断**：本任务全程未中断，无保护性 WIP 提交。

## 6. 给 M15 / M17 的说明

- **M15a（拦截器消重）**：资源页错误位两处（`data-testid=tree-error` / `ls-error`，各自带重试按钮）+ 预览弹窗内错误 Alert + download-error 可关闭 Alert；会话页列表错误位（`sessions-load-error`）与详情/折叠区错误 Alert。与 M14b 同口径：页面内就地展示 + 重试，M15a 收口时请与全局 toast 一并去重。`contentDownload` 不经拦截器，不受影响。
- **M15b（生成类型替换）**：两页无手写请求类型——全部使用 M14b `browse.ts` 的宽类型（`BrowseFsNode` / `BrowseSession` / `BrowseSessionDetail`），接口形状替换时页面预期零改动。
- **可复用件**：`resources/index.vue` 非 setup 块导出的 `shouldHideUri` 纯函数；`resources/TreeNav.vue` 页面私有递归树。Search 页的 `isPersonalSpaceUri` 与 `shouldHideUri` 同源（M14b 注释已说明）；M15 收口时可统一到一处，但注意不要回改 M14b 文件。
- **M17 对照汇总**：browse 域现网测试至此全部落地——M14b 50 条 + 本任务 31 条 = 81 条（browse.test.ts 9、browse-fs.test.ts 7、AsUserBar.test.tsx 5、SkillsPage.test.tsx 12、SearchPage.test.tsx 17、ResourcesPage.test.tsx 20、SessionsPage.test.tsx 11）。本报告 §3 对照表逐条可核。
- **权限矩阵交叉断言（M17）**：资源/会话页全部端点 `ov:browse:view`（admin/team_admin/user）；页面级角色差异 = AsUserBar 可见性（M14b spec 已覆盖），资源/会话页自身无角色分支渲染（与现网一致）。
- **真机联调（M10 后）收口点**：`viking://` 根层 fsTree 的真实形状（扁平 vs 嵌套）决定 `buildNestedTree` 的实际路径；`has_more` 字段名（snake/camel）已双兼容；会话详情标题回退链（title → uri 尾段 → session_id）与真机契约一致，无需改。
