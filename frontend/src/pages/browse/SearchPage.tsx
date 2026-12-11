import { useState } from "react";
import { Alert, Button, Input, List, Radio, Space, Spin, Tag, Typography } from "antd";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { browseApi } from "@/api/browse";
import { useAuth } from "@/auth/auth-context";
import { fmtDateTime } from "@/utils/datetime";
import { AsUserBar } from "./components/AsUserBar";

/**
 * 检索页（BRW）：语义 find / 内容 grep / 文件名 glob 三模式。
 *
 * - grep/glob 必填 uri（默认 viking://resources），前端先行校验 viking:// 前缀，
 *   不合法内联报错且不发请求（后端 422 兜底）；
 * - OV 结果字段未真机固化：条目可为对象或纯字符串，逐字段容错抽取（不锁死类型），
 *   容器键 results/items/matches/files 依次回退；
 * - 结果点击跳转 /browse/resources?uri=<path>（B3 页面由 B4 收口联通，跳转参数在此锁定）；
 * - 需求变更 2026-12-01：个人空间命中（viking://user 精确值或 viking://user/ 前缀）不隐藏，
 *   仅在路径旁加「个人空间」Tag 供 admin 区分全局/个人命中。
 */

type SearchMode = "find" | "grep" | "glob";

const URI_PREFIX = "viking://";
const DEFAULT_URI = "viking://resources";

/**
 * 个人空间命中判定（需求变更 2026-12-01：admin 看板展示除 viking://user/ 外全部资源）。
 * 与 B3 ResourcesPage 的 shouldHideUri 同源口径（viking://user 精确值或 viking://user/
 * 前缀；user 后必须紧跟 `/`，viking://users 之类不误伤），但用途相反——此处仅做标注，
 * 结果不隐藏、不发过滤请求（过滤由数据面/后端决定）。
 * 独立实现而非 import B3 页面内部函数，避免跨页依赖。
 */
function isPersonalSpaceUri(uri: string | null | undefined): boolean {
  if (typeof uri !== "string") return false;
  return uri === "viking://user" || uri.startsWith("viking://user/");
}

/** 结果条目容错抽取：对象取 uri 键，字符串原样作为标题兜底。 */
function hitUri(hit: unknown): string | null {
  if (typeof hit === "string" && hit) return hit;
  if (typeof hit === "object" && hit !== null) {
    for (const key of ["uri", "path", "url"]) {
      const value = (hit as Record<string, unknown>)[key];
      if (typeof value === "string" && value) return value;
    }
  }
  return null;
}

function hitTitle(hit: unknown): string | null {
  if (typeof hit === "object" && hit !== null) {
    for (const key of ["title", "name", "uri", "path"]) {
      const value = (hit as Record<string, unknown>)[key];
      if (typeof value === "string" && value) return value;
    }
  }
  return null;
}

function hitSnippet(hit: unknown): string | null {
  if (typeof hit === "object" && hit !== null) {
    for (const key of ["content", "snippet", "text", "abstract"]) {
      const value = (hit as Record<string, unknown>)[key];
      if (typeof value === "string" && value) return value;
    }
  }
  return null;
}

function hitScore(hit: unknown): string {
  if (typeof hit === "object" && hit !== null) {
    const value = (hit as Record<string, unknown>)["score"];
    if (typeof value === "number") return value.toFixed(4);
  }
  return "—";
}

function hitLine(hit: unknown): string {
  if (typeof hit === "object" && hit !== null) {
    const value = (hit as Record<string, unknown>)["line"];
    if (typeof value === "number") return `L${value}`;
  }
  return "—";
}

function hitUpdatedAt(hit: unknown): string {
  if (typeof hit === "object" && hit !== null) {
    const value = (hit as Record<string, unknown>)["updated_at"];
    if (typeof value === "string" && value) return fmtDateTime(value);
  }
  return "—";
}

/** find 真机响应按 context_type 分组（memories/resources/skills 等）；grep/glob 为平铺数组或包装。 */
function extractHits(payload: Record<string, unknown> | unknown[]): unknown[] {
  if (Array.isArray(payload)) return payload;
  // 真机 v0.5.5 find 形状：{memories:[], resources:[...], skills:[...], ...}（2026-12-11 抓包）。
  const grouped: unknown[] = [];
  for (const key of ["resources", "skills", "memories", "sessions", "experiences"]) {
    const value = payload[key];
    if (Array.isArray(value)) grouped.push(...value);
  }
  if (grouped.length > 0) return grouped;
  for (const key of ["results", "items", "matches", "files", "hits", "data"]) {
    const value = payload[key];
    if (Array.isArray(value)) return value;
  }
  return [];
}

export function SearchPage() {
  const { me } = useAuth();
  const navigate = useNavigate();
  const [mode, setMode] = useState<SearchMode>("find");
  const [query, setQuery] = useState("");
  const [uri, setUri] = useState(DEFAULT_URI);
  const [submitted, setSubmitted] = useState<{
    mode: SearchMode;
    query: string;
    uri: string;
    asUserId: number | null;
    advanced: { limit?: number; scoreThreshold?: number; nodeLimit?: number };
  } | null>(null);
  const [asUserId, setAsUserId] = useState<number | null>(null);
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [limit, setLimit] = useState<string>("");
  const [scoreThreshold, setScoreThreshold] = useState<string>("");
  const [nodeLimit, setNodeLimit] = useState<string>("");

  const [uriError, setUriError] = useState<string | null>(null);
  // F6（B2 评审）：高级参数须为合法数字，非数字提交会静默变 null 被后端丢弃。
  const [advancedError, setAdvancedError] = useState<string | null>(null);

  const searchQuery = useQuery({
    // F2（B2 评审）：视角入 key 且请求读**当前** asUserId（而非提交时快照），
    // 代看切换后自动重查，避免旧视角结果与新视角警示条并存。
    queryKey: ["browseSearch", submitted, asUserId],
    queryFn: () => {
      const params = submitted!;
      if (params.mode === "find") {
        return browseApi.searchFind({
          query: params.query,
          limit: params.advanced.limit,
          score_threshold: params.advanced.scoreThreshold,
          as_user_id: asUserId,
        });
      }
      if (params.mode === "grep") {
        return browseApi.searchGrep({
          pattern: params.query,
          uri: params.uri,
          node_limit: params.advanced.nodeLimit,
          as_user_id: asUserId,
        });
      }
      return browseApi.searchGlob({
        pattern: params.query,
        uri: params.uri,
        node_limit: params.advanced.nodeLimit,
        as_user_id: asUserId,
      });
    },
    enabled: submitted !== null,
  });

  const switchMode = (next: SearchMode) => {
    setMode(next);
    setUriError(null);
  };

  const submit = () => {
    if (!query.trim()) return;
    if (mode !== "find") {
      const trimmed = uri.trim();
      if (!trimmed.startsWith(URI_PREFIX)) {
        setUriError("uri 须以 viking:// 开头");
        return;
      }
    }
    // F6（B2 评审）：limit/node_limit 须正整数；score_threshold 须 0~1 数字。
    const badNumber = (value: string): boolean =>
      value.trim() !== "" && !/^\d+$/.test(value.trim());
    const badScore = (value: string): boolean =>
      value.trim() !== "" &&
      (!/^\d+(\.\d+)?$/.test(value.trim()) || Number(value) < 0 || Number(value) > 1);
    if (
      (mode === "find" && (badNumber(limit) || badScore(scoreThreshold))) ||
      (mode !== "find" && badNumber(nodeLimit))
    ) {
      setAdvancedError("高级参数须为数字（score_threshold 取值 0~1）");
      return;
    }
    setAdvancedError(null);
    setUriError(null);
    setSubmitted({
      mode,
      query: query.trim(),
      uri: uri.trim(),
      asUserId,
      advanced: {
        limit: limit ? Number(limit) : undefined,
        scoreThreshold: scoreThreshold ? Number(scoreThreshold) : undefined,
        nodeLimit: nodeLimit ? Number(nodeLimit) : undefined,
      },
    });
  };

  const hits = searchQuery.data ? extractHits(searchQuery.data) : [];

  return (
    <>
      <Typography.Title level={3} style={{ marginTop: 0 }}>
        检索
      </Typography.Title>
      <AsUserBar value={asUserId} onChange={setAsUserId} view={{ role: me?.role }} />
      <Space direction="vertical" style={{ width: "100%" }} size={12}>
        <Radio.Group
          value={mode}
          onChange={(e) => switchMode(e.target.value as SearchMode)}
          options={[
            { label: "语义 find", value: "find" },
            { label: "内容 grep", value: "grep" },
            { label: "文件名 glob", value: "glob" },
          ]}
          optionType="button"
        />
        {mode !== "find" && (
          <>
            <Input
              placeholder="检索范围 uri"
              value={uri}
              onChange={(e) => setUri(e.target.value)}
              status={uriError ? "error" : undefined}
              style={{ maxWidth: 480 }}
            />
            {uriError && (
              <Typography.Text type="danger" role="alert">
                {uriError}
              </Typography.Text>
            )}
          </>
        )}
        <Space.Compact style={{ width: "100%", maxWidth: 640 }}>
          <Input
            placeholder={
              mode === "find" ? "输入检索内容" : mode === "grep" ? "内容 grep 关键词" : "文件名 glob 模式"
            }
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onPressEnter={submit}
          />
          <Button type="primary" onClick={submit}>
            检索
          </Button>
        </Space.Compact>
        <Button type="link" style={{ paddingLeft: 0 }} onClick={() => setAdvancedOpen(!advancedOpen)}>
          {advancedOpen ? "收起高级选项" : "高级选项"}
        </Button>
        {advancedOpen && (
          <Space wrap>
            {mode === "find" && (
              <>
                <Input
                  placeholder="limit"
                  value={limit}
                  onChange={(e) => setLimit(e.target.value)}
                  style={{ width: 120 }}
                />
                <Input
                  placeholder="score_threshold"
                  value={scoreThreshold}
                  onChange={(e) => setScoreThreshold(e.target.value)}
                  style={{ width: 160 }}
                />
              </>
            )}
            {mode !== "find" && (
              <Input
                placeholder="node_limit"
                value={nodeLimit}
                onChange={(e) => setNodeLimit(e.target.value)}
                style={{ width: 120 }}
              />
            )}
            {advancedError && (
              <Typography.Text type="danger" role="alert">
                {advancedError}
              </Typography.Text>
            )}
          </Space>
        )}
        {searchQuery.isError && (
          <Alert
            type="error"
            showIcon
            message={searchQuery.error.message}
            action={
              <Button size="small" danger onClick={() => void searchQuery.refetch()}>
                重试
              </Button>
            }
          />
        )}
        {searchQuery.isLoading && submitted !== null && <Spin />}
        {submitted !== null && !searchQuery.isLoading && !searchQuery.isError && (
          <List
            dataSource={hits}
            locale={{ emptyText: "无命中结果" }}
            renderItem={(hit) => {
              const target = hitUri(hit);
              return (
                <List.Item
                  style={{ cursor: target ? "pointer" : "default" }}
                  onClick={() => {
                    if (target) navigate(`/browse/resources?uri=${encodeURIComponent(target)}`);
                  }}
                >
                  <List.Item.Meta
                    title={
                      <Space>
                        {hitTitle(hit) ?? "—"}
                        <Typography.Text type="secondary">{hitScore(hit)}</Typography.Text>
                      </Space>
                    }
                    description={
                      <Space direction="vertical" size={0}>
                        <Space size={4} wrap>
                          <Typography.Text>{target ?? "—"}</Typography.Text>
                          {isPersonalSpaceUri(target) && (
                            <Tag color="purple" style={{ marginInlineEnd: 0 }}>
                              个人空间
                            </Tag>
                          )}
                        </Space>
                        <Typography.Text type="secondary">
                          {hitLine(hit)} · {hitUpdatedAt(hit)}
                        </Typography.Text>
                        {hitSnippet(hit) && (
                          <Typography.Paragraph
                            type="secondary"
                            style={{ marginBottom: 0 }}
                            ellipsis={{ rows: 2 }}
                          >
                            {hitSnippet(hit)}
                          </Typography.Paragraph>
                        )}
                      </Space>
                    }
                  />
                </List.Item>
              );
            }}
          />
        )}
      </Space>
    </>
  );
}
