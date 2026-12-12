/**
 * OpenViking Dashboard · OV browse 域（数据看板）接口封装（`module_ov_browse`）
 *
 * 对应契约对账表 #35–#49（`.superpowers/plans/2026-12-11-fa-contract-mapping.md`），
 * 全部 15 个 `/ov_browse/*` 端点（M14b 交付，M14c 的资源页 / 会话页共用）：
 * - `GET  /ov_browse/skills`                        → 对外 `/api/v1/ov_browse/skills`（`ResponseSchema[Any]`）
 * - `GET  /ov_browse/skills/{skill_name}`           → 对外 `/api/v1/ov_browse/skills/{skill_name}`
 * - `POST /ov_browse/search/find`                   → 对外 `/api/v1/ov_browse/search/find`（FindBody 白名单）
 * - `POST /ov_browse/search/grep`                   → 对外 `/api/v1/ov_browse/search/grep`（GrepBody 白名单）
 * - `POST /ov_browse/search/glob`                   → 对外 `/api/v1/ov_browse/search/glob`（GlobBody 白名单）
 * - `GET  /ov_browse/fs/tree`                       → 对外 `/api/v1/ov_browse/fs/tree`（uri 必填 `^viking://`）
 * - `GET  /ov_browse/fs/ls` | `/fs/stat` | `/fs/attrs`
 * - `GET  /ov_browse/content/read`（>1MB 后端 413）
 * - `GET  /ov_browse/content/download`              → **豁免信封**：StreamResponse 二进制真流式，
 *     不走 FA `request`（其解析 JSON 信封，不适用裸二进制）——独立函数 `contentDownload`
 *     用原生 `fetch`：baseURL 取 `import.meta.env.VITE_APP_BASE_API || "/api/v1"`，token 取
 *     `useUserStore().accessToken` 放 `Authorization: Bearer` 头（**token 绝不进 URL query**），
 *     返回 Blob 供 `URL.createObjectURL` 触发浏览器下载；错误响应解析 `{detail, ov_status}` 形态
 *     （detail 字符串优先 → detail.message → ov_status 兜底文案，现网 F5 口径）。
 * - `GET  /ov_browse/sessions` | `/sessions/{id}` | `/sessions/{id}/context` | `/sessions/{id}/tool-results`
 *
 * 红线与口径：
 * - 红线 #3：`uri` 参数由后端校验 `^viking://`；grep/glob 的 `uri` 前端构造时保证前缀合法
 *   （页面层内联报错且不发请求）；search 白名单 body 只发白名单字段（extra=forbid，未知字段 422）。
 * - 红线 #4：全部 15 端点接受可选代看参数 `as_user_id`（`BrowseViewOpts` / `BrowseViewParams` 口径，
 *   null/undefined 不发参数）；admin 任意 / team_admin 本团队 / user 仅本人的兜底校验在后端；
 *   `browse.impersonate` 审计由后端写，前端不感知。
 * - search 端点的 `as_user_id` 走 **query**（契约 #47–#49 为 query 参数），body 只含白名单字段。
 * - OV 响应字段未真机固化：宽类型 `Record<string, unknown>` 透传，展示层按需收窄（现网口径）。
 * - 敏感纪律：任何 OV 响应体、token、用户 id 组合不写 console / storage / URL
 *   （download 的 query 只有 `uri` 与可选 `as_user_id`）。
 */
import { request, type ExtendedRequestConfig } from "@utils";
import i18n from "@/locales";
import { useUserStore } from "@stores";

/** vue-i18n 全局 t 的命名参数形态（locales/index.ts 的 $t 只暴露单参签名；contentDownload 文案需插值） */
const translate = i18n.global.t as unknown as (
  key: string,
  named?: Record<string, unknown>
) => string;

// ────────────── 透传宽形状类型（现网 browse.ts 逐段移植） ──────────────

/**
 * OV 数据面透传宽形状（字段随 OV 真机固化，Q12 快照为准）：
 * fs/tree 节点、fs/ls 行、fs/stat/fs/attrs 元数据共用此宽 interface。
 */
export interface BrowseFsNode {
  name?: string;
  uri?: string;
  type?: string;
  /** 真机 v0.5.5 形状：目录布尔标记（2026-12-11 抓包）。 */
  isDir?: boolean;
  /** 真机 v0.5.5 形状：相对路径（无 name 时的展示名来源）。 */
  rel_path?: string;
  size?: number | null;
  updated_at?: string | null;
  /** 真机 v0.5.5 形状：修改时间（updated_at 缺失时回退）。 */
  modTime?: string | null;
  modified_at?: string | null;
  children?: BrowseFsNode[];
  [key: string]: unknown;
}

/** 会话列表行宽形状。真机 v0.5.5：session_id/uri/is_dir/mod_time（2026-12-11 抓包）。 */
export interface BrowseSession {
  id?: string;
  /** 真机 v0.5.5 主键字段（id 缺失时回退）。 */
  session_id?: string;
  /** 真机会话 uri（形如 viking://user/x/sessions/<id>）。 */
  uri?: string;
  title?: string | null;
  status?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
  /** 真机更新时间字段（updated_at 缺失时回退）。 */
  mod_time?: string | null;
  [key: string]: unknown;
}

/** 会话详情（OV 透传，含消息/状态字段）。 */
export interface BrowseSessionDetail extends BrowseSession {
  messages?: Array<{
    role?: string;
    content?: string;
    created_at?: string | null;
    [key: string]: unknown;
  }>;
  [key: string]: unknown;
}

/** 视角透传参数（方法实参口径）：admin 任意 / team_admin 本团队 / user 仅本人，越权后端 403。 */
export interface BrowseViewOpts {
  as_user_id?: number;
}

/** 代看视角 query 透传（body 类型叠加口径）：null/undefined 不发。 */
export interface BrowseViewParams {
  as_user_id?: number | null;
}

/** OV 技能条目（字段随 OV 真机固化；name/title/description 等仅约定常见键，类型宽）。 */
export type BrowseSkillItem = Record<string, unknown>;

/** OV 技能详情（字段随 OV 真机固化；content 为 SKILL.md 纯文本或缺失）。 */
export type BrowseSkillDetail = Record<string, unknown>;

// ────────────── search 白名单 body（对齐现网生成类型 FindBody / GrepBody / GlobBody） ──────────────

/** search/find 白名单 body（v0.5.4 FindRequest 子集，未知字段 422），另叠代看视角。 */
export interface BrowseFindBodyCore {
  query: string;
  limit?: number | null;
  score_threshold?: number | null;
  filter?: Record<string, unknown> | null;
  tags?: string[] | null;
  level?: unknown;
  read_content?: boolean | null;
}
export type BrowseFindBody = BrowseFindBodyCore & BrowseViewParams;

/** search/grep 白名单 body（pattern/uri 必填，uri 校验 viking:// 前缀），另叠代看视角。 */
export interface BrowseGrepBodyCore {
  pattern: string;
  uri: string;
  exclude_uri?: string | null;
  case_insensitive?: boolean | null;
  node_limit?: number | null;
  level_limit?: number | null;
  tags?: string[] | null;
  include_tags?: boolean | null;
  before_context?: number | null;
  after_context?: number | null;
}
export type BrowseGrepBody = BrowseGrepBodyCore & BrowseViewParams;

/** search/glob 白名单 body（pattern/uri 必填，uri 校验 viking:// 前缀），另叠代看视角。 */
export interface BrowseGlobBodyCore {
  pattern: string;
  uri: string;
  node_limit?: number | null;
  extra_fields?: string[] | null;
  tags?: string[] | null;
  include_tags?: boolean | null;
}
export type BrowseGlobBody = BrowseGlobBodyCore & BrowseViewParams;

export interface BrowseSkillListParams extends BrowseViewParams {
  node_limit?: number | null;
}

export interface BrowseSkillDetailParams extends BrowseViewParams {
  include_content?: boolean | null;
  include_files?: boolean | null;
  include_source?: boolean | null;
  level?: number | null;
}

// ────────────── query 组装辅助（现网 withView / withAsUser 语义：null/undefined 不发） ──────────────

/** 把显式参数与代看视角拼成 query 对象；null/undefined 的键一律不出现，空对象归一为 undefined。 */
function buildQuery(
  params: Record<string, string | number | null | undefined>,
  opts?: BrowseViewParams,
): Record<string, string | number> | undefined {
  const query: Record<string, string | number> = {};
  for (const [key, value] of Object.entries(params)) {
    if (value !== null && value !== undefined) query[key] = value;
  }
  if (opts?.as_user_id !== undefined && opts.as_user_id !== null) {
    query["as_user_id"] = opts.as_user_id;
  }
  return Object.keys(query).length > 0 ? query : undefined;
}

/** 代看视角独立透传（skills / search 口径）：无 as_user_id 时不产出该键。 */
function withAsUser(params: BrowseViewParams | undefined): Record<string, number> | undefined {
  if (!params || params.as_user_id === undefined || params.as_user_id === null) return undefined;
  return { as_user_id: params.as_user_id };
}

/** search 白名单 body：按契约白名单挑键（undefined 键不发），未知字段一律剥离（红线 #3，extra=forbid）。 */
function pickBody<T extends object>(body: T, keys: ReadonlyArray<keyof T>): Partial<T> {
  const picked: Partial<T> = {};
  for (const key of keys) {
    if (body[key] !== undefined) picked[key] = body[key];
  }
  return picked;
}

const FIND_BODY_KEYS = ["query", "limit", "score_threshold", "filter", "tags", "level", "read_content"] as const;
const GREP_BODY_KEYS = [
  "pattern",
  "uri",
  "exclude_uri",
  "case_insensitive",
  "node_limit",
  "level_limit",
  "tags",
  "include_tags",
  "before_context",
  "after_context",
] as const;
const GLOB_BODY_KEYS = ["pattern", "uri", "node_limit", "extra_fields", "tags", "include_tags"] as const;

const API_PATH = "/ov_browse";

export const OVBrowseAPI = {
  /** 目录树（#37；uri 必填 viking:// 前缀；0042093 扁平数组 + has_more 由页面组装）。 */
  fsTree(uri: string, opts?: BrowseViewOpts & { level_limit?: number }) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/fs/tree`,
      method: "get",
      params: buildQuery({ uri, level_limit: opts?.level_limit }, opts),
    };
    return request<ApiResponse<BrowseFsNode>>(config);
  },

  /** 目录列表（#38；资源根固定 viking://resources）。 */
  fsLs(uri: string, opts?: BrowseViewOpts) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/fs/ls`,
      method: "get",
      params: buildQuery({ uri }, opts),
    };
    return request<ApiResponse<BrowseFsNode[]>>(config);
  },

  /** 单节点元数据（#39）。 */
  fsStat(uri: string, opts?: BrowseViewOpts) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/fs/stat`,
      method: "get",
      params: buildQuery({ uri }, opts),
    };
    return request<ApiResponse<Record<string, unknown>>>(config);
  },

  /** 单节点扩展属性（#40）。 */
  fsAttrs(uri: string, opts?: BrowseViewOpts) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/fs/attrs`,
      method: "get",
      params: buildQuery({ uri }, opts),
    };
    return request<ApiResponse<Record<string, unknown>>>(config);
  },

  /** 读文本内容（#41；>1MB 后端 413；raw 语义见任务书——文本预览默认 false）。 */
  contentRead(uri: string, opts?: BrowseViewOpts & { offset?: number; limit?: number; raw?: boolean }) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/content/read`,
      method: "get",
      params: buildQuery(
        {
          uri,
          offset: opts?.offset,
          limit: opts?.limit,
          raw: opts?.raw === true ? "true" : undefined,
        },
        opts,
      ),
    };
    return request<ApiResponse<unknown>>(config);
  },

  /** 会话列表（#43；0042093 真机契约 session_id / uri / mod_time）。 */
  sessionList(opts?: BrowseViewOpts) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/sessions`,
      method: "get",
      params: buildQuery({}, opts),
    };
    return request<ApiResponse<BrowseSession[]>>(config);
  },

  /** 会话详情（#44；含消息/状态，OV 透传）。 */
  sessionDetail(id: string, opts?: BrowseViewOpts) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/sessions/${encodeURIComponent(id)}`,
      method: "get",
      params: buildQuery({}, opts),
    };
    return request<ApiResponse<BrowseSessionDetail>>(config);
  },

  /** 会话上下文（#45；真机 `context.messages[].parts[].text`，解包由页面层做）。 */
  sessionContext(id: string, opts?: BrowseViewOpts) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/sessions/${encodeURIComponent(id)}/context`,
      method: "get",
      params: buildQuery({}, opts),
    };
    return request<ApiResponse<Record<string, unknown>>>(config);
  },

  /** 会话工具结果列表（#46；`{tool_results}` 包装解包与现网一致——页面层 extractToolResults 容错）。 */
  sessionToolResults(id: string, opts?: BrowseViewOpts) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/sessions/${encodeURIComponent(id)}/tool-results`,
      method: "get",
      params: buildQuery({}, opts),
    };
    return request<ApiResponse<Record<string, unknown>[]>>(config);
  },

  /** 技能列表（#35；OV 透传数组，真机 {skills:[...]} 包装解包在页面层）。 */
  skills(params: BrowseSkillListParams = {}) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/skills`,
      method: "get",
      params: buildQuery({ node_limit: params.node_limit ?? undefined }, params),
    };
    return request<ApiResponse<BrowseSkillItem[]>>(config);
  },

  /** 技能详情（#36；include_* 布尔转 "true"，false/undefined 省略不发——后端 bool 默认 false）。 */
  skillDetail(name: string, params: BrowseSkillDetailParams = {}) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/skills/${encodeURIComponent(name)}`,
      method: "get",
      params: buildQuery(
        {
          include_content: params.include_content === true ? "true" : undefined,
          include_files: params.include_files === true ? "true" : undefined,
          include_source: params.include_source === true ? "true" : undefined,
          level: params.level ?? undefined,
        },
        params,
      ),
    };
    return request<ApiResponse<BrowseSkillDetail>>(config);
  },

  /** 语义检索（#47；body 白名单 FindBody，as_user_id 走 query）。 */
  searchFind(body: BrowseFindBody) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/search/find`,
      method: "post",
      data: pickBody(body, FIND_BODY_KEYS),
      params: withAsUser(body),
    };
    return request<ApiResponse<Record<string, unknown>>>(config);
  },

  /** 内容检索（#48；body 白名单 GrepBody 含 uri，as_user_id 走 query）。 */
  searchGrep(body: BrowseGrepBody) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/search/grep`,
      method: "post",
      data: pickBody(body, GREP_BODY_KEYS),
      params: withAsUser(body),
    };
    return request<ApiResponse<Record<string, unknown>>>(config);
  },

  /** 文件名检索（#49；body 白名单 GlobBody 含 uri，as_user_id 走 query）。 */
  searchGlob(body: BrowseGlobBody) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/search/glob`,
      method: "post",
      data: pickBody(body, GLOB_BODY_KEYS),
      params: withAsUser(body),
    };
    return request<ApiResponse<Record<string, unknown>>>(config);
  },
};

/**
 * 下载内容（#42 豁免信封）：后端 StreamResponse 二进制真流式，FA `request` 解析 JSON 信封
 * 不适用——原生 `fetch` + Bearer token 头（token 不进 URL query），返回 Blob 供
 * `URL.createObjectURL` 触发浏览器下载。错误同样解析 `{detail, ov_status}` 形态（F5 口径）。
 */
export async function contentDownload(uri: string, opts?: BrowseViewOpts): Promise<Blob> {
  const params = new URLSearchParams({ uri });
  if (opts?.as_user_id !== undefined && opts.as_user_id !== null) {
    params.append("as_user_id", String(opts.as_user_id));
  }
  const token = useUserStore().accessToken;
  const headers: Record<string, string> = {};
  if (token) headers["Authorization"] = `Bearer ${token}`;

  const baseURL = import.meta.env.VITE_APP_BASE_API || "/api/v1";

  let response: Response;
  try {
    response = await fetch(`${baseURL}${API_PATH}/content/download?${params.toString()}`, {
      headers,
    });
  } catch {
    throw new Error(translate("ovBrowseCommon.downloadNetworkError"));
  }
  if (!response.ok) {
    let message = translate("ovBrowseCommon.downloadFailed", { status: response.status });
    try {
      const payload = (await response.json()) as { detail?: unknown; ov_status?: unknown };
      if (typeof payload?.detail === "string" && payload.detail.length > 0) {
        message = payload.detail;
      } else if (
        typeof payload?.detail === "object" &&
        payload.detail !== null &&
        "message" in payload.detail &&
        typeof (payload.detail as { message: unknown }).message === "string"
      ) {
        message = (payload.detail as { message: string }).message;
      } else if (
        typeof payload?.ov_status === "number" ||
        (typeof payload?.ov_status === "string" && payload.ov_status.length > 0)
      ) {
        // F5（现网 B3 评审）：detail 缺失时消费 ov_status，避免只剩裸 HTTP 码。
        message = translate("ovBrowseCommon.downloadFailedOvStatus", {
          status: String(payload.ov_status),
        });
      }
    } catch {
      // 保留默认错误文案
    }
    throw new Error(message);
  }
  return await response.blob();
}

export default OVBrowseAPI;
