<!-- 资源浏览页（/browse/resources）：左目录树 + 右列表 + 预览/下载（现网 ResourcesPage.tsx 逐语义移植）
     - 默认根 viking:// 全局层（fsTree level_limit=2），前端过滤 viking://user/ 子树（shouldHideUri）；
     - ?uri= 手动跳转/深链不拦截，命中个人空间前缀时显示「个人空间视角」Tag（权限后端兜底）；
     - 当前地址已在个人空间子树内时树/列表不过滤（深链进入不恒空，F1 口径）；
     - 预览走 contentRead（>1MB 后端 413，错误文案由拦截器并入 HttpError.message）；
     - 下载走 M14b contentDownload（原生 fetch + Bearer，token 不进 URL），页面只做
       Blob → createObjectURL → a[download] 触发浏览器下载，错误直接展示解析后的文案；
     - 真机 v0.5.5 形状容错：isDir / rel_path / modTime；fs/tree 扁平数组按 uri 父路径
       组装嵌套树，{nodes, has_more} 包装提示截断。 -->
<template>
  <div class="ov-browse-resources-page p-4">
    <h3 class="m-0 mb-4 text-lg font-semibold text-(--el-text-color-primary)">
      {{ $t("ovBrowseResources.title") }}
      <!-- 需求变更：手动跳转/深链命中个人空间前缀时提示（不拦截，权限由后端兜底）。 -->
      <ElTag
        v-if="insidePersonalSpace"
        data-testid="personal-space-tag"
        color="orange"
        class="personal-space-tag"
      >
        {{ $t("ovBrowseResources.personalSpaceTag") }}
      </ElTag>
    </h3>

    <!-- 代看视角条（AsUserBar）：admin/team_admin 可见，user 不渲染（组件内判定）。 -->
    <AsUserBar :value="asUserId" :view="{ role: userStore.ovMe?.role }" @change="handleViewChange" />

    <!-- 树请求失败：显式呈错 + 重试，而非空树假成功（现网口径） -->
    <ElAlert
      v-if="treeError"
      data-testid="tree-error"
      type="error"
      show-icon
      :closable="false"
      class="mb-4!"
    >
      <template #title>
        <span>{{ treeError }}</span>
      </template>
      <ElButton size="small" type="danger" data-testid="tree-retry" @click="loadTree">
        {{ $t("ovBrowseCommon.retry") }}
      </ElButton>
    </ElAlert>

    <div class="address-row">
      <ElInput
        v-model="addressDraft"
        data-testid="address-input"
        :aria-label="$t('ovBrowseResources.addressLabel')"
        :placeholder="$t('ovBrowseResources.addressPlaceholder')"
        @keyup.enter="jump"
      />
      <ElButton type="primary" data-testid="address-jump" @click="jump">
        {{ $t("ovBrowseResources.jumpAction") }}
      </ElButton>
    </div>

    <div class="browse-layout">
      <div v-loading="treeLoading" data-testid="fs-tree" class="fs-tree">
        <template v-if="!treeLoading">
          <TreeNav :items="treeItems" :current-uri="currentUri" @select="navigate" />
          <div v-if="treeHasMore" data-testid="tree-truncated" class="tree-truncated">
            {{ $t("ovBrowseResources.treeTruncated") }}
          </div>
        </template>
      </div>

      <div class="list-area">
        <!-- 列表请求失败：显式呈错 + 重试，而非空表假成功（现网口径） -->
        <ElAlert
          v-if="lsError"
          data-testid="ls-error"
          type="error"
          show-icon
          :closable="false"
          class="mb-4!"
        >
          <template #title>
            <span>{{ lsError }}</span>
          </template>
          <ElButton size="small" type="danger" data-testid="ls-retry" @click="loadLs">
            {{ $t("ovBrowseCommon.retry") }}
          </ElButton>
        </ElAlert>

        <ElTable
          v-loading="lsLoading"
          :data="rows"
          :empty-text="$t('ovBrowseResources.emptyEntries')"
          class="resources-table"
        >
          <ElTableColumn :label="$t('ovBrowseResources.colName')" min-width="160">
            <template #default="{ row }">
              <ElButton
                v-if="isDir(row)"
                link
                type="primary"
                size="small"
                class="name-link"
                @click="navigate(nodeUri(row))"
              >
                {{ nodeLabel(row) }}
              </ElButton>
              <span v-else>{{ nodeLabel(row) }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn :label="$t('ovBrowseResources.colType')" width="80">
            <template #default="{ row }">
              <ElTag v-if="isDir(row)" type="primary">{{ $t("ovBrowseResources.typeDir") }}</ElTag>
              <ElTag v-else>{{ $t("ovBrowseResources.typeFile") }}</ElTag>
            </template>
          </ElTableColumn>
          <ElTableColumn :label="$t('ovBrowseResources.colSize')" width="110">
            <template #default="{ row }">{{ formatSize(row.size) }}</template>
          </ElTableColumn>
          <ElTableColumn :label="$t('ovBrowseResources.colUpdatedAt')" width="170">
            <template #default="{ row }">{{ fmtDateTime(nodeUpdatedAt(row)) }}</template>
          </ElTableColumn>
          <ElTableColumn :label="$t('ovBrowseResources.colActions')" width="150">
            <template #default="{ row }">
              <template v-if="!isDir(row)">
                <!-- 二进制扩展名不给预览按钮，仅提供下载（现网启发式口径） -->
                <ElButton
                  v-if="!extBinary(nodeLabel(row))"
                  size="small"
                  @click="openPreview(row)"
                >
                  {{ $t("ovBrowseResources.previewAction") }}
                </ElButton>
                <ElButton size="small" @click="download(row)">
                  {{ $t("ovBrowseResources.downloadAction") }}
                </ElButton>
              </template>
            </template>
          </ElTableColumn>
        </ElTable>
      </div>
    </div>

    <ElDialog v-model="previewOpen" :title="previewTitle" width="720" class="resources-preview-dialog">
      <div v-loading="previewLoading" class="preview-body">
        <ElAlert v-if="previewError" type="error" show-icon :closable="false" :title="previewError" />
        <!-- markdown 按纯文本渲染，不引入新依赖（现网口径）。 -->
        <pre v-if="previewText !== null" class="preview-text">{{ previewText }}</pre>
      </div>
    </ElDialog>

    <ElAlert
      v-if="downloadError"
      data-testid="download-error"
      type="error"
      show-icon
      closable
      class="mt-4!"
      :title="downloadError"
      @close="downloadError = null"
    />
  </div>
</template>

<script lang="ts">
/**
 * 个人空间 URI 隐藏判定（需求变更：admin 看板不展示 viking://user/ 子树）。
 * 纯函数：viking://user/ 前缀与 viking://user 精确值隐藏；其余（viking://resources、
 * viking://memories 等）保留。前缀比对要求「user 后必跟 / 或恰为整段」，避免
 * viking://users 之类误伤。放非 setup 块导出，供测试与同域复用。
 */
export function shouldHideUri(uri: string | undefined | null): boolean {
  if (typeof uri !== "string") return false;
  return uri === "viking://user" || uri.startsWith("viking://user/");
}
</script>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute, useRouter } from "vue-router";
import type { RouteLocationNormalizedLoaded } from "vue-router";
import {
  ElAlert,
  ElButton,
  ElDialog,
  ElInput,
  ElTable,
  ElTableColumn,
  ElTag,
} from "element-plus";
import { vLoading as ElLoadingDirective } from "element-plus/es/components/loading/index";
// v-loading 指令样式：unplugin-element-plus 不映射深路径导入，此处显式引入
import "element-plus/es/components/loading/style/css";
import { OVBrowseAPI, contentDownload, type BrowseFsNode } from "@/api/ov/browse";
import { fmtDateTime } from "@utils/ov/datetime";
import { useUserStore } from "@stores";
import { extractBrowseErrorMessage } from "../components/browse-error";
import AsUserBar from "../components/AsUserBar.vue";
import TreeNav from "./TreeNav.vue";
import type { TreeItem } from "./TreeNav.vue";

defineOptions({ name: "OvBrowseResources" });

const vLoading = ElLoadingDirective;

const { t } = useI18n();
const route = useRoute();
const router = useRouter();
const userStore = useUserStore();

/** 全局根：fsTree 探测根层后过滤个人空间（需求变更口径）。 */
const GLOBAL_ROOT_URI = "viking://";
const URI_PREFIX = "viking://";

/** 二进制扩展名启发式：不给预览按钮，仅提供下载（现网任务书 §2）。 */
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

// ────────────── OV 透传字段容错（现网逐段移植） ──────────────

function nodeLabel(node: BrowseFsNode): string {
  if (typeof node.name === "string" && node.name.length > 0) return node.name;
  // 真机 v0.5.5 形状：节点带 rel_path（相对路径）而无 name（2026-12-11 抓包）。
  if (typeof node.rel_path === "string" && node.rel_path.length > 0) {
    const tail = node.rel_path.split("/").filter(Boolean).pop();
    if (tail) return tail;
  }
  const uri = typeof node.uri === "string" ? node.uri : "";
  return uri.split("/").filter(Boolean).pop() || uri || t("ovBrowseResources.unnamedNode");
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

// ────────────── 状态 ──────────────

const asUserId = ref<number | null>(null);

function handleViewChange(id: number | null) {
  asUserId.value = id;
}

/** ?uri= 初始化（SearchPage 结果跳转目标）；非法回退 viking:// 全局根。 */
function queryUriOf(current: RouteLocationNormalizedLoaded): string | null {
  const raw = current.query.uri;
  const value = Array.isArray(raw)
    ? typeof raw[0] === "string"
      ? raw[0]
      : null
    : typeof raw === "string"
      ? raw
      : null;
  return value !== null && value.startsWith(URI_PREFIX) ? value : null;
}

const currentUri = ref<string>(queryUriOf(route) ?? GLOBAL_ROOT_URI);
const addressDraft = ref<string>(currentUri.value);

// F1（现网 B3 评审）：过滤只作用于「列出上级/根层」——当前地址已在个人空间子树内时
// 不隐藏树/行，否则深链进入后恒空（等价硬拦截，违背「不拦截、权限后端兜底」口径）。
const insidePersonalSpace = computed(() => shouldHideUri(currentUri.value));
const hiddenNode = (node: BrowseFsNode): boolean =>
  !insidePersonalSpace.value &&
  (shouldHideUri(nodeUri(node)) || shouldHideUri(nodeLabel(node)));

// ────────────── 左侧树：fsTree 初始化（level_limit=2） ──────────────

const treeLoading = ref(false);
const treeError = ref<string | null>(null);
const treeNodes = ref<BrowseFsNode[]>([]);
const treeHasMore = ref(false);

async function loadTree() {
  treeLoading.value = true;
  treeError.value = null;
  try {
    const response = await OVBrowseAPI.fsTree(currentUri.value, {
      level_limit: 2,
      as_user_id: asUserId.value ?? undefined,
    });
    const payload = normalizeTreePayload(response.data.data);
    treeNodes.value = payload.nodes;
    treeHasMore.value = payload.hasMore;
  } catch (error) {
    treeError.value = extractBrowseErrorMessage(error);
    treeNodes.value = [];
    treeHasMore.value = false;
  } finally {
    treeLoading.value = false;
  }
}

const treeItems = computed<TreeItem[]>(() => {
  // 需求变更：根层过滤 viking://user/ 子树（树节点递归同一判定）。
  const filterHidden = (nodes: BrowseFsNode[]): BrowseFsNode[] =>
    nodes
      .filter((node) => !hiddenNode(node))
      .map((node) => ({
        ...node,
        children: Array.isArray(node.children) ? filterHidden(node.children) : node.children,
      }));
  return toTreeItems(filterHidden(buildNestedTree(treeNodes.value)));
});

// ────────────── 右侧列表：fsLs(当前 uri) ──────────────

const lsLoading = ref(false);
const lsError = ref<string | null>(null);
const lsData = ref<BrowseFsNode[] | Record<string, unknown> | null>(null);

async function loadLs() {
  lsLoading.value = true;
  lsError.value = null;
  try {
    const response = await OVBrowseAPI.fsLs(currentUri.value, {
      as_user_id: asUserId.value ?? undefined,
    });
    lsData.value = response.data.data ?? null;
  } catch (error) {
    lsError.value = extractBrowseErrorMessage(error);
    lsData.value = null;
  } finally {
    lsLoading.value = false;
  }
}

const rows = computed<BrowseFsNode[]>(() => {
  const data = lsData.value;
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
});

// ────────────── 导航（现网口径：非 viking:// 一律拒绝） ──────────────

function navigate(uri: string) {
  if (!uri || !uri.startsWith(URI_PREFIX)) return;
  currentUri.value = uri;
  addressDraft.value = uri;
  void router.push({ query: { uri } });
}

function jump() {
  const trimmed = addressDraft.value.trim();
  if (!trimmed.startsWith(URI_PREFIX)) return;
  navigate(trimmed);
}

// F2（现网 B3 评审）：同页 query 变化（如 SearchPage 跳转命中已挂载页面）需同步地址与数据。
watch(
  () => route.query.uri,
  (next) => {
    const value = typeof next === "string" ? next : null;
    if (value && value.startsWith(URI_PREFIX)) {
      if (currentUri.value !== value) currentUri.value = value;
      addressDraft.value = value;
    }
  },
);

// 现网 query key ["browseFsTree"/"browseFsLs", currentUri, asUserId] 口径：
// uri 与代看视角变化均重查树与列表
watch([currentUri, asUserId], () => {
  void loadTree();
  void loadLs();
});

onMounted(() => {
  void loadTree();
  void loadLs();
});

// ────────────── 预览 ──────────────

const previewOpen = ref(false);
const previewNode = ref<BrowseFsNode | null>(null);
const previewText = ref<string | null>(null);
const previewLoading = ref(false);
const previewError = ref<string | null>(null);

const previewTitle = computed(() => {
  const name = previewNode.value ? nodeLabel(previewNode.value) : "";
  return `${t("ovBrowseResources.previewTitle")}${name}`;
});

async function openPreview(node: BrowseFsNode) {
  previewNode.value = node;
  previewOpen.value = true;
  previewLoading.value = true;
  previewError.value = null;
  previewText.value = null;
  try {
    // 真机 v0.5.5（2026-12-11 抓包）：content/read 的 result 是裸字符串；
    // 兼容 {content}/{text} 包装，其余兜底 JSON 展示。
    const response = await OVBrowseAPI.contentRead(nodeUri(node), {
      as_user_id: asUserId.value ?? undefined,
    });
    previewText.value = previewTextOf(response.data.data);
  } catch (error) {
    previewError.value = extractBrowseErrorMessage(error);
  } finally {
    previewLoading.value = false;
  }
}

// ────────────── 下载 ──────────────

const downloadError = ref<string | null>(null);

async function download(node: BrowseFsNode) {
  downloadError.value = null;
  try {
    const blob = await contentDownload(nodeUri(node), {
      as_user_id: asUserId.value ?? undefined,
    });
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
    downloadError.value = extractBrowseErrorMessage(error);
  }
}
</script>

<style scoped>
.personal-space-tag {
  margin-left: 12px;
  vertical-align: middle;
}

.address-row {
  display: flex;
  gap: 8px;
  max-width: 640px;
  margin-bottom: 16px;
}

.browse-layout {
  display: flex;
  gap: 16px;
  align-items: flex-start;
}

.fs-tree {
  width: 300px;
  flex-shrink: 0;
  min-height: 60px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
  padding: 8px;
}

.list-area {
  flex: 1;
  min-width: 0;
}

.name-link {
  padding-inline: 0;
}

.tree-truncated {
  margin-top: 4px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.preview-body {
  min-height: 80px;
}

.preview-text {
  margin: 0;
  padding: 12px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
  overflow: auto;
  max-height: 480px;
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
