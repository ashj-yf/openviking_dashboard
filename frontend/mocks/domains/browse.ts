import { http, HttpResponse, type HttpHandler } from "msw";

// BRW browse 域 mock。
// 所有权：本文件 B2 独占；B3 曾在时序竞争下整体覆盖（fs/sessions 部分），已按「原文保留」合并。
// 维护纪律：B2 拥有 skills/search 区块；B3 拥有 fs/content/sessions 区块——后续修改只动自己区块，
// reset/set/capture 状态变量互不交叉（skills/search 用独立 resetSkillsSearchMock 与 capturedSkillsSearch）。
// 导出命名与 audit.ts 风格一致：makeXxx / resetXxx / setXxxError / getXxxRequests。

type JsonValue =
  | string
  | number
  | boolean
  | null
  | JsonValue[]
  | { [key: string]: JsonValue };

/** fs/tree 节点（OV 透传，宽形状；字段随 OV 真机固化）。 */
export interface BrowseTreeNode {
  name?: string;
  uri?: string;
  type?: string;
  size?: number | null;
  updated_at?: string | null;
  children?: BrowseTreeNode[];
  [key: string]: unknown;
}

export function makeTreeNode(overrides: Partial<BrowseTreeNode> = {}): BrowseTreeNode {
  return {
    name: "resources",
    uri: "viking://resources",
    type: "dir",
    size: null,
    updated_at: null,
    children: [],
    ...overrides,
  };
}

export interface BrowseSessionRow {
  id?: string;
  title?: string | null;
  status?: string | null;
  updated_at?: string | null;
  created_at?: string | null;
  [key: string]: unknown;
}

/** 真机 v0.5.5 会话行形状（2026-12-11 抓包）：session_id/uri/is_dir/mod_time。 */
export function makeRealSessionRow(
  overrides: Record<string, unknown> = {},
): Record<string, unknown> {
  return {
    session_id: "sess-real-1",
    uri: "viking://user/alice/sessions/sess-real-1",
    is_dir: false,
    mod_time: "2026-12-11T08:29:17.000Z",
    ...overrides,
  };
}

export function makeSessionRow(overrides: Partial<BrowseSessionRow> = {}): BrowseSessionRow {
  return {
    id: "sess-1",
    title: "默认会话",
    status: "active",
    created_at: "2026-11-30T08:00:00Z",
    updated_at: "2026-11-30T09:00:00Z",
    ...overrides,
  };
}

export interface BrowseMessage {
  role?: string;
  content?: string;
  created_at?: string | null;
  [key: string]: unknown;
}

const DEFAULT_TREE: BrowseTreeNode = makeTreeNode({
  children: [
    makeTreeNode({ name: "docs", uri: "viking://resources/docs" }),
    makeTreeNode({ name: "readme.md", uri: "viking://resources/readme.md", type: "file", size: 120 }),
  ],
});

const DEFAULT_LS_ROWS: BrowseTreeNode[] = [
  makeTreeNode({ name: "docs", uri: "viking://resources/docs" }),
  makeTreeNode({
    name: "readme.md",
    uri: "viking://resources/readme.md",
    type: "file",
    size: 120,
    updated_at: "2026-11-30T09:00:00Z",
  }),
];

let treePayload: BrowseTreeNode | BrowseTreeNode[];
let lsPayload: BrowseTreeNode[] | Record<string, unknown>;
let statPayload: Record<string, unknown>;
let readPayload: Record<string, unknown>;
let readError: { status: number; body: unknown } | null = null;
let fsError: { status: number; body: unknown } | null = null;
let sessionsPayload: BrowseSessionRow[];
let sessionDetailPayload: Record<string, unknown>;
let sessionContextPayload: Record<string, unknown>;
let toolResultsPayload: unknown;
let sessionsError: { status: number; body: unknown } | null = null;
let downloadError: { status: number; body: unknown } | null = null;
// F3（B3 评审）：context / tool-results 独立错误注入，用于区分「失败」与「空」。
let contextError: { status: number; body: unknown } | null = null;
let toolResultsError: { status: number; body: unknown } | null = null;

export interface CapturedRequest {
  method: string;
  url: string;
  authorization: string | null;
}

const captured: CapturedRequest[] = [];

export function resetBrowseMock(
  options: {
    tree?: BrowseTreeNode | BrowseTreeNode[];
    ls?: BrowseTreeNode[];
    sessions?: BrowseSessionRow[];
  } = {},
): void {
  treePayload = options.tree ?? DEFAULT_TREE;
  lsPayload = options.ls ?? DEFAULT_LS_ROWS;
  statPayload = { uri: "viking://resources/readme.md", type: "file", size: 120 };
  readPayload = { uri: "viking://resources/readme.md", content: "# hello\nworld" };
  sessionsPayload = options.sessions ?? [makeSessionRow()];
  sessionDetailPayload = {
    id: "sess-1",
    title: "默认会话",
    status: "active",
    messages: [
      { role: "user", content: "你好", created_at: "2026-11-30T08:00:00Z" },
      { role: "assistant", content: "你好，有什么可以帮你？", created_at: "2026-11-30T08:00:05Z" },
    ],
  };
  sessionContextPayload = { uri: "viking://sessions/sess-1/context", abstract: "上下文摘要" };
  toolResultsPayload = [
    { id: "tr-1", tool: "search", content: "结果文本" },
    { id: "tr-2", tool: "glob", content: "文件列表" },
  ];
  fsError = null;
  readError = null;
  sessionsError = null;
  downloadError = null;
  contextError = null;
  toolResultsError = null;
  captured.length = 0;
}

/** 覆盖会话详情响应体（真机元数据形态）。 */
export function setSessionDetailPayload(payload: Record<string, unknown>): void {
  sessionDetailPayload = payload;
}

/** 覆盖会话 context 响应体（真机消息在 messages[].parts[].text）。 */
export function setSessionContextPayload(payload: Record<string, unknown>): void {
  sessionContextPayload = payload;
}

/** 覆盖 tool-results 响应体（真机 {tool_results:[...]} 包装）。 */
export function setToolResultsPayload(payload: unknown): void {
  toolResultsPayload = payload;
}

/** 注入 fs/sessions 列表级错误（须在 resetBrowseMock 之后调用）。 */
export function setBrowseError(status: number, body: unknown): void {
  fsError = { status, body };
}

/** 注入 content/read 错误（413 大内容等）。 */
export function setBrowseReadError(status: number, body: unknown): void {
  readError = { status, body };
}

/** 注入 sessions 错误。 */
export function setBrowseSessionsError(status: number, body: unknown): void {
  sessionsError = { status, body };
}

/** 注入 context 错误（会话上下文折叠区失败态）。 */
export function setBrowseContextError(status: number, body: unknown): void {
  contextError = { status, body };
}

/** 注入 tool-results 错误（工具结果折叠区失败态）。 */
export function setBrowseToolResultsError(status: number, body: unknown): void {
  toolResultsError = { status, body };
}

/** 注入 content/download 错误（原生 fetch 路径，不经过 apiRequest）。 */
export function setBrowseDownloadError(status: number, body: unknown): void {
  downloadError = { status, body };
}

export function getBrowseRequests(method?: string): CapturedRequest[] {
  const rows = method ? captured.filter((r) => r.method === method) : [...captured];
  return rows;
}

function capture(request: Request): void {
  captured.push({
    method: request.method,
    url: request.url,
    authorization: request.headers.get("Authorization"),
  });
}

function queryOf(url: string): URLSearchParams {
  return new URL(url).searchParams;
}

// ---------------------------------------------------------------------------
// skills/search 夹具（B2 区块）
// ---------------------------------------------------------------------------

/** OV 技能透传条目：字段随 OV 真机固化，夹具仅保证可解析渲染（不锁死未知字段）。 */
export function makeBrowseSkill(
  overrides: Record<string, unknown> = {},
): Record<string, unknown> {
  return {
    name: "openviking-memory",
    description: "读写 OpenViking 记忆与上下文",
    updated_at: "2026-11-20T08:00:00Z",
    ...overrides,
  };
}

/** OV 技能详情透传：content 为 SKILL.md 纯文本占位，字段随 OV 真机固化。 */
export function makeBrowseSkillDetail(
  overrides: Record<string, unknown> = {},
): Record<string, unknown> {
  return {
    name: "openviking-memory",
    description: "读写 OpenViking 记忆与上下文",
    content: "# openviking-memory\n\n按 SKILL.md 指引使用本技能。",
    files: ["SKILL.md"],
    ...overrides,
  };
}

/** search/find 命中条目占位（形态随 OV 真机固化）。 */
export function makeFindHit(
  overrides: Record<string, unknown> = {},
): Record<string, unknown> {
  return {
    uri: "viking://resources/docs/plan.md",
    score: 0.91,
    title: "BRW 看板计划",
    content: "……检索命中片段……",
    ...overrides,
  };
}

/** search/grep 命中条目占位。 */
export function makeGrepHit(
  overrides: Record<string, unknown> = {},
): Record<string, unknown> {
  return {
    uri: "viking://resources/docs/plan.md",
    line: 12,
    content: "命中行文本",
    ...overrides,
  };
}

/** search/glob 命中条目占位。 */
export function makeGlobHit(
  overrides: Record<string, unknown> = {},
): Record<string, unknown> {
  return { uri: "viking://resources/docs/plan.md", ...overrides };
}

function defaultSkills(): Record<string, unknown>[] {
  return [
    makeBrowseSkill(),
    makeBrowseSkill({ name: "ov-experience-memory", description: "经验记忆检索" }),
  ];
}

let skills: Record<string, unknown>[] = defaultSkills();
// 真机 v0.5.5 形状 {root_uris, skills:[...], total} 注入位（2026-12-11 抓包）。
let skillsPayloadOverride: Record<string, unknown> | null = null;
let skillDetail: Record<string, unknown> = makeBrowseSkillDetail();
// 检索默认载荷故意使用三种不同容器键（results/matches/files），锁定前端容错抽取逻辑。
let findPayload: Record<string, unknown> = { total: 1, results: [makeFindHit()] };
let grepPayload: Record<string, unknown> = { matches: [makeGrepHit()] };
let globPayload: Record<string, unknown> = { files: [makeGlobHit()] };

let skillsError: { status: number; body: unknown } | null = null;
let detailError: { status: number; body: unknown } | null = null;
let findError: { status: number; body: unknown } | null = null;
let grepError: { status: number; body: unknown } | null = null;
let globError: { status: number; body: unknown } | null = null;

export interface CapturedBrowseSkillsRequest {
  method: string;
  url: string;
  body: unknown;
}
const capturedSkillsSearch: CapturedBrowseSkillsRequest[] = [];

/** 重置 skills/search 夹具（独立于 B3 的 resetBrowseMock；skills/search 页测试用本函数）。 */
export function resetSkillsSearchMock(
  list: Record<string, unknown>[] | null = defaultSkills(),
): void {
  skills = list === null ? [] : list;
  skillDetail = makeBrowseSkillDetail();
  findPayload = { total: 1, results: [makeFindHit()] };
  grepPayload = { matches: [makeGrepHit()] };
  globPayload = { files: [makeGlobHit()] };
  skillsError = null;
  detailError = null;
  skillsPayloadOverride = null;
  findError = null;
  grepError = null;
  globError = null;
  capturedSkillsSearch.length = 0;
}

/** 注入 GET /browse/skills 列表错误（须在 resetSkillsSearchMock 之后调用，reset 会清空）。 */
/** 覆盖技能列表响应体为对象包装（真机 {root_uris, skills, total} 形态）。 */
export function setSkillsPayload(payload: Record<string, unknown>): void {
  skillsPayloadOverride = payload;
}

/** 覆盖技能详情响应体（F3：原用例无注入口，自定义 content 被 reset 冲掉）。 */
export function setSkillDetailPayload(payload: Record<string, unknown>): void {
  skillDetail = payload;
}

export function setSkillsError(status: number, body: unknown): void {
  skillsError = { status, body };
}

/** 注入 GET /browse/skills/{name} 详情错误（OV 错误形态 {detail, ov_status}）。 */
export function setSkillDetailError(status: number, body: unknown): void {
  detailError = { status, body };
}

export function setFindPayload(payload: Record<string, unknown>): void {
  findPayload = payload;
}

export function setGrepPayload(payload: Record<string, unknown>): void {
  grepPayload = payload;
}

export function setGlobPayload(payload: Record<string, unknown>): void {
  globPayload = payload;
}

export function setFindError(status: number, body: unknown): void {
  findError = { status, body };
}

export function setGrepError(status: number, body: unknown): void {
  grepError = { status, body };
}

export function setGlobError(status: number, body: unknown): void {
  globError = { status, body };
}

export function getSkillsSearchRequests(method?: string): CapturedBrowseSkillsRequest[] {
  return method
    ? capturedSkillsSearch.filter((r) => r.method === method)
    : [...capturedSkillsSearch];
}

// ---------------------------------------------------------------------------
// handlers
// ---------------------------------------------------------------------------

export const browseHandlers: HttpHandler[] = [
  // --- fs/content/sessions（B3 区块，原文保留） ---
  http.get("*/api/v1/browse/fs/tree", ({ request }) => {
    capture(request);
    if (fsError) return HttpResponse.json(fsError.body as JsonValue, { status: fsError.status });
    if (queryOf(request.url).get("uri") === null) {
      return HttpResponse.json({ detail: "uri required" }, { status: 422 });
    }
    return HttpResponse.json(treePayload);
  }),
  http.get("*/api/v1/browse/fs/ls", ({ request }) => {
    capture(request);
    if (fsError) return HttpResponse.json(fsError.body as JsonValue, { status: fsError.status });
    // 懒加载：uri 深于根时返回该目录自己的行（区分根列表，便于断言展开渲染）。
    // F6（B3 评审）：去掉 as_user_id 门，展开即可断言渲染结果而非仅断言请求。
    if (queryOf(request.url).get("uri")?.includes("/docs")) {
      return HttpResponse.json([makeTreeNode({ name: "guide.md", uri: "viking://resources/docs/guide.md", type: "file", size: 30 })]);
    }
    return HttpResponse.json(lsPayload);
  }),
  http.get("*/api/v1/browse/fs/stat", ({ request }) => {
    capture(request);
    if (fsError) return HttpResponse.json(fsError.body as JsonValue, { status: fsError.status });
    return HttpResponse.json(statPayload);
  }),
  http.get("*/api/v1/browse/fs/attrs", ({ request }) => {
    capture(request);
    if (fsError) return HttpResponse.json(fsError.body as JsonValue, { status: fsError.status });
    return HttpResponse.json(statPayload);
  }),
  http.get("*/api/v1/browse/content/read", ({ request }) => {
    capture(request);
    if (readError) {
      return HttpResponse.json(readError.body as JsonValue, { status: readError.status });
    }
    return HttpResponse.json(readPayload);
  }),
  http.get("*/api/v1/browse/content/download", ({ request }) => {
    capture(request);
    if (downloadError) {
      return HttpResponse.json(downloadError.body as JsonValue, { status: downloadError.status });
    }
    return new HttpResponse("file-bytes", {
      status: 200,
      headers: { "Content-Type": "application/octet-stream", "Content-Disposition": "attachment" },
    });
  }),
  http.get("*/api/v1/browse/sessions", ({ request }) => {
    capture(request);
    if (sessionsError) {
      return HttpResponse.json(sessionsError.body as JsonValue, { status: sessionsError.status });
    }
    return HttpResponse.json(sessionsPayload);
  }),
  http.get("*/api/v1/browse/sessions/:id", ({ request }) => {
    capture(request);
    if (sessionsError) {
      return HttpResponse.json(sessionsError.body as JsonValue, { status: sessionsError.status });
    }
    return HttpResponse.json(sessionDetailPayload);
  }),
  http.get("*/api/v1/browse/sessions/:id/context", ({ request }) => {
    capture(request);
    if (contextError) {
      return HttpResponse.json(contextError.body as JsonValue, { status: contextError.status });
    }
    if (sessionsError) {
      return HttpResponse.json(sessionsError.body as JsonValue, { status: sessionsError.status });
    }
    return HttpResponse.json(sessionContextPayload);
  }),
  http.get("*/api/v1/browse/sessions/:id/tool-results", ({ request }) => {
    capture(request);
    if (toolResultsError) {
      return HttpResponse.json(toolResultsError.body as JsonValue, { status: toolResultsError.status });
    }
    if (sessionsError) {
      return HttpResponse.json(sessionsError.body as JsonValue, { status: sessionsError.status });
    }
    return HttpResponse.json(toolResultsPayload as JsonValue);
  }),

  // --- skills/search（B2 区块）；/skills/{name} 是 /skills 的更长路径，放最前避免先命中列表（同 audit.ts /ov 先例） ---
  http.get("*/api/v1/browse/skills/:name", ({ request }) => {
    capturedSkillsSearch.push({ method: "GET", url: request.url, body: null });
    if (detailError) {
      return HttpResponse.json(detailError.body as JsonValue, { status: detailError.status });
    }
    return HttpResponse.json(skillDetail);
  }),
  http.get("*/api/v1/browse/skills", ({ request }) => {
    capturedSkillsSearch.push({ method: "GET", url: request.url, body: null });
    if (skillsError) {
      return HttpResponse.json(skillsError.body as JsonValue, { status: skillsError.status });
    }
    if (skillsPayloadOverride) return HttpResponse.json(skillsPayloadOverride as JsonValue);
    return HttpResponse.json(skills);
  }),
  http.post("*/api/v1/browse/search/find", async ({ request }) => {
    capturedSkillsSearch.push({
      method: "POST",
      url: request.url,
      body: await request.clone().json(),
    });
    if (findError) {
      return HttpResponse.json(findError.body as JsonValue, { status: findError.status });
    }
    return HttpResponse.json(findPayload);
  }),
  http.post("*/api/v1/browse/search/grep", async ({ request }) => {
    capturedSkillsSearch.push({
      method: "POST",
      url: request.url,
      body: await request.clone().json(),
    });
    if (grepError) {
      return HttpResponse.json(grepError.body as JsonValue, { status: grepError.status });
    }
    return HttpResponse.json(grepPayload);
  }),
  http.post("*/api/v1/browse/search/glob", async ({ request }) => {
    capturedSkillsSearch.push({
      method: "POST",
      url: request.url,
      body: await request.clone().json(),
    });
    if (globError) {
      return HttpResponse.json(globError.body as JsonValue, { status: globError.status });
    }
    return HttpResponse.json(globPayload);
  }),
];
