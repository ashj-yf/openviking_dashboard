import { apiRequest } from "@/api/client";
import { getToken } from "@/auth/token-store";
import type { Schema } from "@/types/api";

// BRW browse API 层（B3 创建兜底：B2 未落盘时序竞争下的 fallback）。
// ⚠️ B2 将以「文件尾追加」方式并入 skills/search 方法与类型——请勿重构本文件
// 既有 fs/content/sessions 部分；B2 新增内容请追加到文件尾部 B2 专属区。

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

/** 视角透传参数：admin 任意 / team_admin 本团队 / user 仅本人，越权后端 403。 */
export interface BrowseViewOpts {
  as_user_id?: number;
}

function withView(params: Record<string, string | number | null | undefined>, opts?: BrowseViewOpts) {
  return { ...params, as_user_id: opts?.as_user_id };
}

export const browseApi = {
  /** 目录树（uri 必填 viking:// 前缀）。 */
  fsTree(uri: string, opts?: BrowseViewOpts & { level_limit?: number }): Promise<BrowseFsNode> {
    return apiRequest<BrowseFsNode>("GET", "/browse/fs/tree", {
      query: withView({ uri, level_limit: opts?.level_limit }, opts),
    });
  },
  /** 目录列表（资源根固定 viking://resources）。 */
  fsLs(uri: string, opts?: BrowseViewOpts): Promise<BrowseFsNode[]> {
    return apiRequest<BrowseFsNode[]>("GET", "/browse/fs/ls", {
      query: withView({ uri }, opts),
    });
  },
  /** 单节点元数据。 */
  fsStat(uri: string, opts?: BrowseViewOpts): Promise<Record<string, unknown>> {
    return apiRequest<Record<string, unknown>>("GET", "/browse/fs/stat", {
      query: withView({ uri }, opts),
    });
  },
  /** 单节点扩展属性。 */
  fsAttrs(uri: string, opts?: BrowseViewOpts): Promise<Record<string, unknown>> {
    return apiRequest<Record<string, unknown>>("GET", "/browse/fs/attrs", {
      query: withView({ uri }, opts),
    });
  },
  /** 读文本内容（>1MB 后端 413；raw 语义见任务书——文本预览默认 false）。 */
  contentRead(
    uri: string,
    opts?: BrowseViewOpts & { offset?: number; limit?: number; raw?: boolean },
  ): Promise<unknown> {
    // 真机 v0.5.5：result 为裸字符串（文本内容）；亦兼容对象包装，调用方自行容错。
    return apiRequest<unknown>("GET", "/browse/content/read", {
      query: withView(
        {
          uri,
          offset: opts?.offset,
          limit: opts?.limit,
          raw: opts?.raw === true ? "true" : undefined,
        },
        opts,
      ),
    });
  },
  /** 会话列表。 */
  sessionList(opts?: BrowseViewOpts): Promise<BrowseSession[]> {
    return apiRequest<BrowseSession[]>("GET", "/browse/sessions", {
      query: withView({}, opts),
    });
  },
  /** 会话详情（含消息/状态，OV 透传）。 */
  sessionDetail(id: string, opts?: BrowseViewOpts): Promise<BrowseSessionDetail> {
    return apiRequest<BrowseSessionDetail>("GET", `/browse/sessions/${encodeURIComponent(id)}`, {
      query: withView({}, opts),
    });
  },
  /** 会话上下文。 */
  sessionContext(id: string, opts?: BrowseViewOpts): Promise<Record<string, unknown>> {
    return apiRequest<Record<string, unknown>>(
      "GET",
      `/browse/sessions/${encodeURIComponent(id)}/context`,
      { query: withView({}, opts) },
    );
  },
  /** 会话工具结果列表。 */
  sessionToolResults(id: string, opts?: BrowseViewOpts): Promise<Record<string, unknown>[]> {
    return apiRequest<Record<string, unknown>[]>(
      "GET",
      `/browse/sessions/${encodeURIComponent(id)}/tool-results`,
      { query: withView({}, opts) },
    );
  },

  // --- B2 区块方法（追加；as_user_id 透传口径：null/undefined 不发） ---

  /** GET /browse/skills — 技能列表（OV 透传数组）。 */
  skills(params: BrowseSkillListParams = {}): Promise<BrowseSkillItem[]> {
    return apiRequest<BrowseSkillItem[]>("GET", "/browse/skills", {
      query: {
        ...withAsUser(params),
        node_limit: params.node_limit ?? undefined,
      },
    });
  },
  /** GET /browse/skills/{name} — 技能详情（OV 透传对象）。 */
  skillDetail(name: string, params: BrowseSkillDetailParams = {}): Promise<BrowseSkillDetail> {
    return apiRequest<BrowseSkillDetail>(
      "GET",
      `/browse/skills/${encodeURIComponent(name)}`,
      {
        query: {
          ...withAsUser(params),
          // query 层只收 string；boolean 转字符串，false/undefined 省略不发（后端 bool 默认 false）。
          include_content: params.include_content === true ? "true" : undefined,
          include_files: params.include_files === true ? "true" : undefined,
          include_source: params.include_source === true ? "true" : undefined,
          level: params.level ?? undefined,
        },
      },
    );
  },
  /** POST /browse/search/find — 语义检索（body query 必填；as_user_id 走 query）。 */
  searchFind(body: BrowseFindBody): Promise<Record<string, unknown>> {
    const { as_user_id, ...rest } = body;
    return apiRequest<Record<string, unknown>>("POST", "/browse/search/find", {
      body: rest,
      query: withAsUser(body),
    });
  },
  /** POST /browse/search/grep — 内容检索（body pattern/uri 必填；as_user_id 走 query）。 */
  searchGrep(body: BrowseGrepBody): Promise<Record<string, unknown>> {
    const { as_user_id, ...rest } = body;
    return apiRequest<Record<string, unknown>>("POST", "/browse/search/grep", {
      body: rest,
      query: withAsUser(body),
    });
  },
  /** POST /browse/search/glob — 文件名检索（body pattern/uri 必填；as_user_id 走 query）。 */
  searchGlob(body: BrowseGlobBody): Promise<Record<string, unknown>> {
    const { as_user_id, ...rest } = body;
    return apiRequest<Record<string, unknown>>("POST", "/browse/search/glob", {
      body: rest,
      query: withAsUser(body),
    });
  },
};

// ---------------------------------------------------------------------------
// B3 区块：content/download（流式二进制透传；与上方 fs/sessions 同属 B3）。
// B2 区块（skills/search 方法与类型）在本文件尾部。
// ---------------------------------------------------------------------------

/**
 * 下载内容（GET /browse/content/download）：后端 StreamingResponse 二进制，
 * apiRequest 走 JSON fetch 不适用——原生 fetch + Bearer token 头
 * （token 不进 URL query），返回 Blob 供 URL.createObjectURL 触发浏览器下载。
 * 错误同样解析 {detail, ov_status} 形态。
 */
export async function contentDownload(
  uri: string,
  opts?: BrowseViewOpts,
): Promise<Blob> {
  const params = new URLSearchParams({ uri });
  if (opts?.as_user_id !== undefined) params.append("as_user_id", String(opts.as_user_id));
  const token = getToken();
  const headers: Record<string, string> = {};
  if (token) headers["Authorization"] = `Bearer ${token}`;

  let response: Response;
  try {
    response = await fetch(`/api/v1/browse/content/download?${params.toString()}`, { headers });
  } catch {
    throw new Error("网络异常，请稍后重试");
  }
  if (!response.ok) {
    let message = `下载失败（${response.status}）`;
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
        // F5（B3 评审）：detail 缺失时消费 ov_status，避免只剩裸 HTTP 码。
        message = `下载失败（OV ${String(payload.ov_status)}）`;
      }
    } catch {
      // 保留默认错误文案
    }
    throw new Error(message);
  }
  return await response.blob();
}

// ---------------------------------------------------------------------------
// B2 区块：skills/search 类型（方法已并入上方 browseApi 对象；契约快照同步统一放 B4）。
// OV 响应字段未真机固化：全部透传响应用宽类型 `Record<string, unknown>`，
// 展示层按需收窄，未知字段不做类型锁死。
// ---------------------------------------------------------------------------

/** 代看视角 query 透传（B2 区块口径）：null/undefined 不发。 */
export interface BrowseViewParams {
  as_user_id?: number | null;
}

/** OV 技能条目（字段随 OV 真机固化；name/title/description 等仅约定常见键，类型宽）。 */
export type BrowseSkillItem = Record<string, unknown>;

/** OV 技能详情（字段随 OV 真机固化；content 为 SKILL.md 纯文本或缺失）。 */
export type BrowseSkillDetail = Record<string, unknown>;

/** search/find 白名单 body：B4 起与契约快照生成类型对齐（`FindBody`），另叠代看视角。 */
export type BrowseFindBody = Schema["FindBody"] & BrowseViewParams;

/** search/grep 白名单 body：与契约快照生成类型对齐（`GrepBody`），另叠代看视角。 */
export type BrowseGrepBody = Schema["GrepBody"] & BrowseViewParams;

/** search/glob 白名单 body：与契约快照生成类型对齐（`GlobBody`），另叠代看视角。 */
export type BrowseGlobBody = Schema["GlobBody"] & BrowseViewParams;

export interface BrowseSkillListParams extends BrowseViewParams {
  node_limit?: number | null;
}

export interface BrowseSkillDetailParams extends BrowseViewParams {
  include_content?: boolean | null;
  include_files?: boolean | null;
  include_source?: boolean | null;
  level?: number | null;
}

function withAsUser(
  params: BrowseViewParams | undefined,
): Record<string, string | number | null | undefined> | undefined {
  if (!params || params.as_user_id === undefined || params.as_user_id === null) return undefined;
  return { as_user_id: params.as_user_id };
}
