import { useEffect, useMemo, useState } from "react";
import {
  Alert,
  Button,
  Input,
  Modal,
  Space,
  Spin,
  Table,
  Tag,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { DownloadOutlined, EyeOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { browseApi, contentDownload, type BrowseFsNode } from "@/api/browse";
import { useAuth } from "@/auth/auth-context";
import { AsUserBar } from "@/pages/browse/components/AsUserBar";
import { fmtDateTime } from "@/utils/datetime";

// BRW Resources 页（B3）：左目录树 + 右列表，预览/下载。
// 代看视角条复用 B2 的 AsUserBar。
// 需求变更（lead 2026-12-01）：默认根从 viking://resources 改为 viking:// 全局根，
// 前端过滤 viking://user/ 子树（shouldHideUri 纯函数，B4 可复用）；?uri= 手动跳转不拦截，
// 命中个人空间前缀时显示提示 Tag。

/** 全局根：fsTree 探测根层后过滤个人空间（需求变更口径）。 */
const GLOBAL_ROOT_URI = "viking://";

/**
 * 个人空间 URI 隐藏判定（需求变更：admin 看板不展示 viking://user/ 子树）。
 * 纯函数：viking://user/ 前缀与 viking://user 精确值隐藏；其余（viking://resources、
 * viking://memories 等）保留。前缀比对要求「user 后必跟 / 或恰为整段」，避免
 * viking://users 之类误伤。
 */
export function shouldHideUri(uri: string | undefined | null): boolean {
  if (typeof uri !== "string") return false;
  return uri === "viking://user" || uri.startsWith("viking://user/");
}

/** 二进制扩展名启发式：不给预览按钮，仅提供下载（任务书 §2）。 */
const BINARY_EXTENSIONS = new Set([
  ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz", ".tar",
  ".rar", ".7z", ".bin", ".exe", ".woff", ".woff2", ".ttf", ".mp3", ".mp4", ".wav",
]);

function extBinary(name: string | undefined): boolean {
  if (!name) return false;
  const dot = name.lastIndexOf(".");
  if (dot < 0) return false;
  return BINARY_EXTENSIONS.has(name.slice(dot).toLowerCase());
}

/** antd Tree 树形结构（OV 透传字段容错：name 缺失退回 uri 尾段）。 */
interface TreeItem {
  key: string;
  title: string;
  node: BrowseFsNode;
  children?: TreeItem[];
}

function nodeLabel(node: BrowseFsNode): string {
  if (typeof node.name === "string" && node.name.length > 0) return node.name;
  // 真机 v0.5.5 形状：节点带 rel_path（相对路径）而无 name（2026-12-11 抓包）。
  if (typeof node.rel_path === "string" && node.rel_path.length > 0) {
    const tail = node.rel_path.split("/").filter(Boolean).pop();
    if (tail) return tail;
  }
  const uri = typeof node.uri === "string" ? node.uri : "";
  return uri.split("/").filter(Boolean).pop() || uri || "(未命名)";
}

function nodeUri(node: BrowseFsNode): string {
  return typeof node.uri === "string" && node.uri.length > 0 ? node.uri : "";
}

function isDir(node: BrowseFsNode): boolean {
  // 真机 v0.5.5 形状用 isDir 布尔（2026-12-11 抓包）；type 字符串形态兼容。
  if (typeof node.isDir === "boolean") return node.isDir;
  if (typeof node.type === "string") return node.type === "dir" || node.type === "directory";
  // 两者缺失时以 children 存在与扩展名启发式兜底。
  return Array.isArray(node.children) && !extBinary(nodeLabel(node));
}

/** 更新时间容错：updated_at 优先，真机 modTime 回退。 */
function nodeUpdatedAt(node: BrowseFsNode): string | null {
  const value = node.updated_at ?? node.modTime ?? node.modified_at;
  return typeof value === "string" && value ? value : null;
}

function toTreeItems(nodes: BrowseFsNode[] | undefined): TreeItem[] {
  if (!Array.isArray(nodes)) return [];
  return nodes.map((node) => ({
    key: nodeUri(node) || nodeLabel(node),
    title: nodeLabel(node),
    node,
    children: Array.isArray(node.children) ? toTreeItems(node.children) : undefined,
  }));
}

/** content/read 响应容错取文本：裸字符串 / {content} / {text} / 其他 JSON。 */
function previewTextOf(payload: unknown): string {
  if (typeof payload === "string") return payload;
  if (payload && typeof payload === "object") {
    for (const key of ["content", "text", "data"]) {
      const value = (payload as Record<string, unknown>)[key];
      if (typeof value === "string") return value;
    }
  }
  return JSON.stringify(payload, null, 2);
}

/** fs/tree 响应容错：数组（真机 v0.5.5 扁平列表）或 {nodes|tree|items|root, has_more} 包装。 */
function normalizeTreePayload(data: unknown): { nodes: BrowseFsNode[]; hasMore: boolean } {
  if (Array.isArray(data)) return { nodes: data as BrowseFsNode[], hasMore: false };
  if (data && typeof data === "object") {
    const wrapped = data as Record<string, unknown>;
    const hasMore = wrapped.has_more === true || wrapped.hasMore === true;
    for (const key of ["nodes", "tree", "items", "children"]) {
      const value = wrapped[key];
      if (Array.isArray(value)) return { nodes: value as BrowseFsNode[], hasMore };
    }
    for (const key of ["root", "node"]) {
      const value = wrapped[key];
      if (value && typeof value === "object") {
        return { nodes: [value as BrowseFsNode], hasMore };
      }
    }
    return { nodes: [data as BrowseFsNode], hasMore };
  }
  return { nodes: [], hasMore: false };
}

/**
 * 真机 v0.5.5 fs/tree 返回**扁平**节点数组（2026-12-11 抓包，level_limit 内逐层平铺）：
 * 按 uri 父路径把扁平节点组装成嵌套树，保证左侧树呈现层级；已带 children 的结构原样保留。
 */
function buildNestedTree(nodes: BrowseFsNode[]): BrowseFsNode[] {
  if (nodes.some((node) => Array.isArray(node.children) && node.children.length > 0)) {
    return nodes;
  }
  const byUri = new Map<string, BrowseFsNode>();
  for (const node of nodes) {
    const uri = nodeUri(node).replace(/\/+$/, "");
    if (!uri) continue;
    byUri.set(uri, { ...node, children: [] });
  }
  const roots: BrowseFsNode[] = [];
  for (const node of byUri.values()) {
    const uri = nodeUri(node).replace(/\/+$/, "");
    const parent = byUri.get(uri.slice(0, uri.lastIndexOf("/")));
    if (parent && parent !== node) {
      (parent.children as BrowseFsNode[]).push(node);
    } else {
      roots.push(node);
    }
  }
  return roots;
}

function formatSize(size: unknown): string {
  if (typeof size !== "number" || Number.isNaN(size)) return "—";
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / 1024 / 1024).toFixed(1)} MB`;
}

export function ResourcesPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { me } = useAuth();
  // ?uri= 初始化（B2 SearchPage 结果跳转目标）；非法回退 viking:// 全局根。
  const queryUri = searchParams.get("uri");
  const [currentUri, setCurrentUri] = useState(
    queryUri && queryUri.startsWith("viking://") ? queryUri : GLOBAL_ROOT_URI,
  );
  // F2（B3 评审）：同页 query 变化（如 SearchPage 跳转命中已挂载页面）需同步地址与数据。
  useEffect(() => {
    const next = searchParams.get("uri");
    if (next && next.startsWith("viking://")) {
      setCurrentUri((prev) => (prev === next ? prev : next));
      setAddressDraft(next);
    }
  }, [searchParams]);
  // 代看视角（B2 AsUserBar）：value 变化写入 query key 自动重查。
  const [asUserId, setAsUserId] = useState<number | null>(null);
  const viewOpts = asUserId !== null ? { as_user_id: asUserId } : undefined;
  const [addressDraft, setAddressDraft] = useState(currentUri);
  const [previewNode, setPreviewNode] = useState<BrowseFsNode | null>(null);
  const [previewText, setPreviewText] = useState<string | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);

  // 左侧树：fsTree 初始化（level_limit=2），节点展开由 fsLs 懒加载进右侧列表。
  const treeQuery = useQuery({
    queryKey: ["browseFsTree", currentUri, asUserId],
    queryFn: () => browseApi.fsTree(currentUri, { level_limit: 2, ...viewOpts }),
  });

  // 右侧列表：fsLs(当前 uri)。
  const lsQuery = useQuery({
    queryKey: ["browseFsLs", currentUri, asUserId],
    queryFn: () => browseApi.fsLs(currentUri, viewOpts),
  });

  // F1（B3 评审）：过滤只作用于「列出上级/根层」——当前地址已在个人空间子树内时
  // 不隐藏树/行，否则深链进入后恒空（等价硬拦截，违背「不拦截、权限后端兜底」口径）。
  const insidePersonalSpace = shouldHideUri(currentUri);
  const hiddenNode = (node: BrowseFsNode): boolean =>
    !insidePersonalSpace &&
    (shouldHideUri(nodeUri(node)) || shouldHideUri(nodeLabel(node)));

  const treePayload = useMemo(
    () => normalizeTreePayload(treeQuery.data),
    [treeQuery.data],
  );

  const treeItems = useMemo<TreeItem[]>(() => {
    const { nodes } = treePayload;
    // 需求变更：根层过滤 viking://user/ 子树（树节点递归同一判定）。
    const filterHidden = (nodes: BrowseFsNode[]): BrowseFsNode[] =>
      nodes
        .filter((node) => !hiddenNode(node))
        .map((node) => ({
          ...node,
          children: Array.isArray(node.children)
            ? filterHidden(node.children)
            : node.children,
        }));
    return toTreeItems(filterHidden(buildNestedTree(nodes)));
  }, [treePayload, insidePersonalSpace]);

  const rows = useMemo<BrowseFsNode[]>(() => {
    const data = lsQuery.data;
    if (Array.isArray(data)) {
      // 需求变更：列出上级/根层时隐藏个人空间条目（当前已在个人空间内则不过滤）。
      return data.filter((node) => !hiddenNode(node));
    }
    // OV 端点可能返回 {items|children|nodes: [...]} 包装，容错解包。
    if (data && typeof data === "object") {
      const wrapped = data as Record<string, unknown>;
      for (const key of ["items", "children", "nodes"]) {
        if (Array.isArray(wrapped[key])) {
          return (wrapped[key] as BrowseFsNode[]).filter((node) => !hiddenNode(node));
        }
      }
    }
    return [];
  }, [lsQuery.data, insidePersonalSpace]);

  const navigate = (uri: string) => {
    if (!uri || !uri.startsWith("viking://")) return;
    setCurrentUri(uri);
    setAddressDraft(uri);
    setSearchParams({ uri });
  };

  const jump = () => {
    const trimmed = addressDraft.trim();
    if (!trimmed.startsWith("viking://")) return;
    navigate(trimmed);
  };

  const openPreview = async (node: BrowseFsNode) => {
    setPreviewNode(node);
    setPreviewLoading(true);
    setPreviewError(null);
    setPreviewText(null);
    try {
      const payload = await browseApi.contentRead(nodeUri(node), viewOpts);
      // 真机 v0.5.5（2026-12-11 抓包）：content/read 的 result 是裸字符串；
      // 兼容 {content}/{text} 包装，其余兜底 JSON 展示。
      const content = previewTextOf(payload);
      setPreviewText(content);
    } catch (error) {
      setPreviewError(error instanceof Error ? error.message : String(error));
    } finally {
      setPreviewLoading(false);
    }
  };

  const download = async (node: BrowseFsNode) => {
    setDownloadError(null);
    try {
      const blob = await contentDownload(nodeUri(node), viewOpts);
      const name = nodeLabel(node) || "download";
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = name;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (error) {
      setDownloadError(error instanceof Error ? error.message : String(error));
    }
  };

  const columns: ColumnsType<BrowseFsNode> = [
    {
      title: "名称",
      key: "name",
      render: (_, node) =>
        isDir(node) ? (
          <Button type="link" size="small" style={{ paddingInline: 0 }} onClick={() => navigate(nodeUri(node))}>
            {nodeLabel(node)}
          </Button>
        ) : (
          nodeLabel(node)
        ),
    },
    {
      title: "类型",
      key: "type",
      width: 80,
      render: (_, node) =>
        isDir(node) ? <Tag color="blue">目录</Tag> : <Tag>文件</Tag>,
    },
    { title: "大小", key: "size", width: 110, render: (_, node) => formatSize(node.size) },
    {
      title: "更新时间",
      key: "updated_at",
      width: 170,
      render: (_, node) => fmtDateTime(nodeUpdatedAt(node)),
    },
    {
      title: "操作",
      key: "actions",
      width: 150,
      render: (_, node) => {
        if (isDir(node)) return null;
        const binary = extBinary(nodeLabel(node));
        return (
          <Space size="small">
            {!binary && (
              <Button size="small" icon={<EyeOutlined />} onClick={() => openPreview(node)}>
                预览
              </Button>
            )}
            <Button size="small" icon={<DownloadOutlined />} onClick={() => download(node)}>
              下载
            </Button>
          </Space>
        );
      },
    },
  ];

  const errorMessage =
    treeQuery.error instanceof Error ? treeQuery.error.message : null;
  const lsError = lsQuery.error instanceof Error ? lsQuery.error.message : null;

  return (
    <>
      <Typography.Title level={3} style={{ marginTop: 0 }}>
        资源浏览
        {/* 需求变更：手动跳转/深链命中个人空间前缀时提示（不拦截，权限由后端兜底）。 */}
        {shouldHideUri(currentUri) && (
          <Tag color="orange" style={{ marginLeft: 12, verticalAlign: "middle" }} data-testid="personal-space-tag">
            个人空间视角
          </Tag>
        )}
      </Typography.Title>
      {/* 代看视角条（B2 AsUserBar）：admin/team_admin 可见，user 不渲染（组件内判定）。 */}
      <AsUserBar value={asUserId} onChange={setAsUserId} view={{ role: me?.role }} />
      {errorMessage && (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 16 }}
          message={errorMessage}
          action={
            <Button size="small" danger onClick={() => treeQuery.refetch()}>
              重试
            </Button>
          }
        />
      )}
      <Space.Compact style={{ width: "100%", marginBottom: 16 }}>
        <Input
          value={addressDraft}
          onChange={(e) => setAddressDraft(e.target.value)}
          onPressEnter={jump}
          placeholder="viking:// 路径"
          aria-label="当前路径"
        />
        <Button type="primary" onClick={jump}>
          跳转
        </Button>
      </Space.Compact>
      <div style={{ display: "flex", gap: 16, alignItems: "flex-start" }}>
        <div
          data-testid="fs-tree"
          style={{ width: 300, flexShrink: 0, border: "1px solid #f0f0f0", borderRadius: 6, padding: 8 }}
        >
          {treeQuery.isLoading ? (
            <Spin />
          ) : (
            <>
              <TreeNav
                items={treeItems}
                currentUri={currentUri}
                onSelect={(uri) => navigate(uri)}
              />
              {treePayload.hasMore && (
                <Typography.Text type="secondary" data-testid="tree-truncated">
                  节点过多，已截断（has_more）
                </Typography.Text>
              )}
            </>
          )}
        </div>
        <div style={{ flex: 1, minWidth: 0 }}>
          {lsError && (
            <Alert
              type="error"
              showIcon
              style={{ marginBottom: 16 }}
              message={lsError}
              action={
                <Button size="small" danger onClick={() => lsQuery.refetch()}>
                  重试
                </Button>
              }
            />
          )}
          <Table
            rowKey={(node) => nodeUri(node) || nodeLabel(node)}
            loading={lsQuery.isLoading}
            columns={columns}
            dataSource={rows}
            pagination={false}
            locale={{ emptyText: "暂无条目" }}
          />
        </div>
      </div>

      <Modal
        open={previewNode !== null}
        title={`预览：${previewNode ? nodeLabel(previewNode) : ""}`}
        width={720}
        footer={null}
        onCancel={() => setPreviewNode(null)}
      >
        {previewLoading && <Spin />}
        {previewError && <Alert type="error" showIcon message={previewError} />}
        {previewText !== null && (
          // markdown 按纯文本渲染，不引入新依赖（任务书 §2）。
          <pre
            style={{
              background: "#fafafa",
              border: "1px solid #f0f0f0",
              borderRadius: 6,
              padding: 12,
              overflow: "auto",
              maxHeight: 480,
              whiteSpace: "pre-wrap",
              wordBreak: "break-all",
            }}
          >
            {previewText}
          </pre>
        )}
      </Modal>

      {downloadError && (
        <Alert
          type="error"
          showIcon
          closable
          style={{ marginTop: 16 }}
          message={downloadError}
          onClose={() => setDownloadError(null)}
        />
      )}
    </>
  );
}

/** 极简嵌套树：无拖拽/无虚拟滚动；节点标题点击即选中导航（fsLs 由右侧列表 useQuery 承担）。 */
function TreeNav({
  items,
  currentUri,
  onSelect,
  depth = 0,
}: {
  items: TreeItem[];
  currentUri: string;
  onSelect: (uri: string) => void;
  depth?: number;
}) {
  return (
    <ul style={{ listStyle: "none", margin: 0, paddingInlineStart: depth > 0 ? 16 : 0 }}>
      {items.map((item) => (
        <li key={item.key}>
          <Button
            type="text"
            size="small"
            block
            style={{
              justifyContent: "flex-start",
              fontWeight: item.key === currentUri ? 600 : 400,
              color: item.key === currentUri ? "#1677ff" : undefined,
            }}
            onClick={() => onSelect(item.key)}
          >
            {item.title}
          </Button>
          {item.children && item.children.length > 0 && (
            <TreeNav items={item.children} currentUri={currentUri} onSelect={onSelect} depth={depth + 1} />
          )}
        </li>
      ))}
    </ul>
  );
}
