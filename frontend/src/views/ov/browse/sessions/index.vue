<!-- 会话页（/browse/sessions）：会话列表 → 详情只读时间线（现网 SessionsPage.tsx 逐语义移植）
     - 详情 + context 组装时间线：GET /sessions/{id} 只返回元数据，消息在
       context.messages[].parts[].text；detail.messages 兼容保留（Q10：messages 端点仅 POST 写不接）；
     - context 区与 tool-results 默认折叠；请求失败与「空」区分（F3 口径：独立错误 Alert）；
     - tool-results 真机 {tool_results:[...]} 包装在页面层解包（数组形态兼容，接口层宽类型透传）；
     - 代看视角：AsUserBar 切换 → 列表与打开中的详情随 as_user_id 重查（query key 口径）。 -->
<template>
  <div class="ov-browse-sessions-page p-4">
    <h3 class="m-0 mb-4 text-lg font-semibold text-(--el-text-color-primary)">
      {{ $t("ovBrowseSessions.title") }}
    </h3>

    <!-- 代看视角条（AsUserBar）：admin/team_admin 可见，user 不渲染（组件内判定）。 -->
    <AsUserBar :value="asUserId" :view="{ role: userStore.ovMe?.role }" @change="handleViewChange" />

    <!-- 列表失败：显式呈错 + 重试，而非空表假成功（现网口径） -->
    <ElAlert
      v-if="listError"
      data-testid="sessions-load-error"
      type="error"
      show-icon
      :closable="false"
      class="mb-4!"
    >
      <template #title>
        <span>{{ listError }}</span>
      </template>
      <ElButton size="small" type="danger" data-testid="sessions-retry" @click="loadList">
        {{ $t("ovBrowseCommon.retry") }}
      </ElButton>
    </ElAlert>

    <ElTable
      v-loading="listLoading"
      :data="rows"
      :empty-text="$t('ovBrowseSessions.emptySessions')"
      class="sessions-table"
      @row-click="openRowDetail"
    >
      <ElTableColumn :label="$t('ovBrowseSessions.colName')" min-width="200">
        <template #default="{ row }">
          <ElButton link type="primary" size="small" @click="openDetail(sessionIdOf(row))">
            {{ sessionTitle(row) }}
          </ElButton>
        </template>
      </ElTableColumn>
      <ElTableColumn :label="$t('ovBrowseSessions.colTime')" width="170">
        <template #default="{ row }">{{ sessionTime(row) }}</template>
      </ElTableColumn>
      <ElTableColumn :label="$t('ovBrowseSessions.colStatus')" width="120">
        <template #default="{ row }">
          <ElTag v-if="typeof row.status === 'string' && row.status">{{ row.status }}</ElTag>
          <span v-else>—</span>
        </template>
      </ElTableColumn>
    </ElTable>

    <ElDrawer v-model="drawerOpen" :title="drawerTitle" size="640" class="sessions-detail-drawer">
      <div v-loading="detailLoading" class="detail-body">
        <ElAlert v-if="detailError" type="error" show-icon :closable="false" :title="detailError" />

        <!-- 时间线：detail.messages + context.messages 按序渲染（现网 detailMessages 口径）。 -->
        <div v-if="messages.length > 0" data-testid="session-timeline" class="session-timeline">
          <div
            v-for="message in messages"
            :key="`${message.role}-${message.index}`"
            class="timeline-message"
          >
            <div class="timeline-head">
              <ElTag :type="roleTagType(message.role)">{{ message.role }}</ElTag>
              <span v-if="message.created_at" class="timeline-time">
                {{ fmtDateTime(message.created_at) }}
              </span>
            </div>
            <div class="timeline-content">{{ message.content }}</div>
          </div>
        </div>

        <!-- context 区与 tool-results 默认折叠（antd Collapse 非 activeKey 口径：展开态跨打开保留）。 -->
        <ElCollapse v-model="openPanels" class="detail-collapse">
          <ElCollapseItem name="context" :title="$t('ovBrowseSessions.contextLabel')">
            <template v-if="isPanelOpen('context')">
              <div v-loading="contextLoading" class="collapse-body">
                <!-- F3（现网 B3 评审）：请求失败与「空」区分，不能静默呈空 body。 -->
                <ElAlert
                  v-if="contextError"
                  type="error"
                  show-icon
                  :closable="false"
                  :title="contextError"
                />
                <pre v-else-if="!contextLoading" class="context-text">{{ contextText(contextData) }}</pre>
              </div>
            </template>
          </ElCollapseItem>
          <ElCollapseItem name="tool-results" :title="toolResultsLabel">
            <template v-if="isPanelOpen('tool-results')">
              <div v-loading="toolResultsLoading" class="collapse-body">
                <!-- F3（现网 B3 评审）：失败不得误显「无工具结果」，错误态单独呈现。 -->
                <ElAlert
                  v-if="toolResultsError"
                  type="error"
                  show-icon
                  :closable="false"
                  :title="toolResultsError"
                />
                <span
                  v-else-if="!toolResultsLoading && toolResults.length === 0"
                  class="no-tool-results"
                >
                  {{ $t("ovBrowseSessions.noToolResults") }}
                </span>
                <ElCollapse
                  v-else-if="!toolResultsLoading"
                  v-model="openToolResultPanels"
                  class="tool-results-collapse"
                >
                  <ElCollapseItem
                    v-for="(item, index) in toolResults"
                    :key="index"
                    :name="String(index)"
                    :title="toolResultLabel(item, index)"
                  >
                    <pre v-if="openToolResultPanels.includes(String(index))" class="tool-result-text">{{ toolResultText(item) }}</pre>
                  </ElCollapseItem>
                </ElCollapse>
              </div>
            </template>
          </ElCollapseItem>
        </ElCollapse>
      </div>
    </ElDrawer>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import {
  ElAlert,
  ElButton,
  ElCollapse,
  ElCollapseItem,
  ElDrawer,
  ElTable,
  ElTableColumn,
  ElTag,
} from "element-plus";
import { vLoading as ElLoadingDirective } from "element-plus/es/components/loading/index";
// v-loading 指令样式：unplugin-element-plus 不映射深路径导入，此处显式引入
import "element-plus/es/components/loading/style/css";
import {
  OVBrowseAPI,
  type BrowseSession,
  type BrowseSessionDetail,
} from "@/api/ov/browse";
import { fmtDateTime } from "@utils/ov/datetime";
import { useUserStore } from "@stores";
import { extractBrowseErrorMessage } from "../components/browse-error";
import AsUserBar from "../components/AsUserBar.vue";

defineOptions({ name: "OvBrowseSessions" });

const vLoading = ElLoadingDirective;

const { t } = useI18n();
const userStore = useUserStore();

// ────────────── OV 透传字段容错（现网逐段移植） ──────────────

/** 真机 v0.5.5 会话主键：session_id 优先，id 回退（2026-12-11 抓包）。 */
function sessionIdOf(session: BrowseSession): string | null {
  for (const key of ["session_id", "id"]) {
    const value = session[key];
    if (typeof value === "string" && value.length > 0) return value;
  }
  return null;
}

/** 真机会话标题：title 缺失时取 uri 尾段，再回退主键。 */
function sessionTitle(session: BrowseSession): string {
  if (typeof session.title === "string" && session.title.length > 0) return session.title;
  if (typeof session.uri === "string" && session.uri.length > 0) {
    const tail = session.uri.split("/").filter(Boolean).pop();
    if (tail) return tail;
  }
  const id = sessionIdOf(session);
  return id ?? t("ovBrowseSessions.unnamedSession");
}

function sessionTime(session: BrowseSession): string {
  return fmtDateTime(session.updated_at ?? session.mod_time ?? session.created_at);
}

/** 单条消息正文：content 字符串优先；真机形态为 parts[].text（2026-12-11 抓包）。 */
function messageText(message: Record<string, unknown>): string {
  if (typeof message.content === "string" && message.content.length > 0) {
    return message.content;
  }
  const parts = message.parts;
  if (Array.isArray(parts)) {
    const texts = parts
      .map((part) => {
        if (typeof part === "string") return part;
        if (part && typeof part === "object") {
          const value = (part as Record<string, unknown>)["text"];
          return typeof value === "string" ? value : "";
        }
        return "";
      })
      .filter((text) => text.length > 0);
    if (texts.length > 0) return texts.join("\n");
  }
  return JSON.stringify(message, null, 2);
}

interface TimelineMessage {
  role: string;
  content: string;
  created_at: string | null;
  index: number;
}

/**
 * 时间线消息来源（真机 v0.5.5 契约差异，2026-12-11 终端复核）：
 * ``GET /sessions/{id}`` 只返回元数据（message_count 等），消息在
 * ``GET /sessions/{id}/context`` 的 ``messages[].parts[].text``；detail.messages 兼容保留。
 */
function detailMessages(
  detail: BrowseSessionDetail | null,
  context: Record<string, unknown> | null,
): TimelineMessage[] {
  const detailMessages_ = Array.isArray(detail?.messages) ? detail.messages : [];
  const contextMessages = Array.isArray(context?.messages)
    ? (context.messages as Array<Record<string, unknown>>)
    : [];
  const messages: Array<Record<string, unknown>> = [...detailMessages_, ...contextMessages];
  if (messages.length === 0) return [];
  return messages.map((message, index) => ({
    role: typeof message.role === "string" ? message.role : "unknown",
    content: messageText(message),
    created_at: typeof message.created_at === "string" ? message.created_at : null,
    // index 仅用于稳定 key，避免 role/time 全同导致列表 key 冲突。
    index,
  }));
}

/** OV 透传字段容错：tool-results 行的展示字段宽匹配。 */
function toolResultText(item: Record<string, unknown>): string {
  for (const key of ["content", "result", "output", "text"]) {
    const value = item[key];
    if (typeof value === "string" && value.length > 0) return value;
  }
  return JSON.stringify(item, null, 2);
}

function toolResultLabel(item: Record<string, unknown>, index: number): string {
  for (const key of ["tool", "name", "id"]) {
    const value = item[key];
    if (typeof value === "string" && value.length > 0) return value;
  }
  return t("ovBrowseSessions.toolResultIndex", { index: index + 1 });
}

/** tool-results 真机形状：{tool_results:[...]} 包装；数组形态兼容（2026-12-11 抓包）。 */
function extractToolResults(data: unknown): Array<Record<string, unknown>> {
  if (Array.isArray(data)) return data as Array<Record<string, unknown>>;
  if (data && typeof data === "object") {
    const wrapped = data as Record<string, unknown>;
    for (const key of ["tool_results", "results", "items"]) {
      const value = wrapped[key];
      if (Array.isArray(value)) return value as Array<Record<string, unknown>>;
    }
  }
  return [];
}

function contextText(context: Record<string, unknown> | null): string {
  if (!context || typeof context !== "object") return "";
  for (const key of ["content", "abstract", "overview", "text"]) {
    const value = context[key];
    if (typeof value === "string" && value.length > 0) return value;
  }
  return JSON.stringify(context, null, 2);
}

/** 现网 ROLE_COLORS（antd blue/green）→ EP type：user=primary、assistant=success，其余默认。 */
const ROLE_TAG_TYPES: Record<string, "primary" | "success"> = {
  user: "primary",
  assistant: "success",
};

function roleTagType(role: string): "primary" | "success" | undefined {
  return ROLE_TAG_TYPES[role];
}

// ────────────── 列表 ──────────────

const asUserId = ref<number | null>(null);

function handleViewChange(id: number | null) {
  asUserId.value = id;
}

const rows = ref<BrowseSession[]>([]);
const listLoading = ref(false);
const listError = ref<string | null>(null);

async function loadList() {
  listLoading.value = true;
  listError.value = null;
  try {
    const response = await OVBrowseAPI.sessionList({
      as_user_id: asUserId.value ?? undefined,
    });
    rows.value = Array.isArray(response.data.data) ? response.data.data : [];
  } catch (error) {
    listError.value = extractBrowseErrorMessage(error);
    rows.value = [];
  } finally {
    listLoading.value = false;
  }
}

// ────────────── 详情 Drawer ──────────────

const selectedId = ref<string | null>(null);

const drawerOpen = computed({
  get: () => selectedId.value !== null,
  set: (open: boolean) => {
    if (!open) selectedId.value = null;
  },
});

const detailData = ref<BrowseSessionDetail | null>(null);
const detailLoading = ref(false);
const detailError = ref<string | null>(null);
const contextData = ref<Record<string, unknown> | null>(null);
const contextLoading = ref(false);
const contextError = ref<string | null>(null);
const toolResultsRaw = ref<unknown>(null);
const toolResultsLoading = ref(false);
const toolResultsError = ref<string | null>(null);

const drawerTitle = computed(() =>
  detailData.value ? sessionTitle(detailData.value) : t("ovBrowseSessions.drawerTitle"),
);

const messages = computed(() => detailMessages(detailData.value, contextData.value));
const toolResults = computed(() => extractToolResults(toolResultsRaw.value));

const toolResultsLabel = computed(() => {
  const base = t("ovBrowseSessions.toolResultsLabel");
  return toolResults.value.length > 0 ? `${base}（${toolResults.value.length}）` : base;
});

function openDetail(id: string | null) {
  if (id === null) return;
  selectedId.value = id;
}

function openRowDetail(row: BrowseSession) {
  openDetail(sessionIdOf(row));
}

async function loadDetail() {
  if (selectedId.value === null) return;
  detailLoading.value = true;
  detailError.value = null;
  detailData.value = null;
  try {
    const response = await OVBrowseAPI.sessionDetail(selectedId.value, {
      as_user_id: asUserId.value ?? undefined,
    });
    detailData.value = response.data.data ?? null;
  } catch (error) {
    detailError.value = extractBrowseErrorMessage(error);
  } finally {
    detailLoading.value = false;
  }
}

async function loadContext() {
  if (selectedId.value === null) return;
  contextLoading.value = true;
  contextError.value = null;
  contextData.value = null;
  try {
    const response = await OVBrowseAPI.sessionContext(selectedId.value, {
      as_user_id: asUserId.value ?? undefined,
    });
    contextData.value = (response.data.data as Record<string, unknown> | null) ?? null;
  } catch (error) {
    contextError.value = extractBrowseErrorMessage(error);
  } finally {
    contextLoading.value = false;
  }
}

async function loadToolResults() {
  if (selectedId.value === null) return;
  toolResultsLoading.value = true;
  toolResultsError.value = null;
  toolResultsRaw.value = null;
  try {
    const response = await OVBrowseAPI.sessionToolResults(selectedId.value, {
      as_user_id: asUserId.value ?? undefined,
    });
    toolResultsRaw.value = response.data.data ?? null;
  } catch (error) {
    toolResultsError.value = extractBrowseErrorMessage(error);
  } finally {
    toolResultsLoading.value = false;
  }
}

/** 现网 query key 含 asUserId 口径：打开会话与视角切换均重查详情三件套。 */
function reloadDetail() {
  void loadDetail();
  void loadContext();
  void loadToolResults();
}

watch(selectedId, (id) => {
  if (id !== null) reloadDetail();
});

// 受控视角变化：列表重查；详情在 Drawer 打开期间换视角也重查。
watch(asUserId, () => {
  void loadList();
  if (selectedId.value !== null) reloadDetail();
});

onMounted(() => {
  void loadList();
});

// ────────────── 折叠面板 ──────────────

const openPanels = ref<string[]>([]);
const openToolResultPanels = ref<string[]>([]);

function isPanelOpen(name: string): boolean {
  return openPanels.value.includes(name);
}
</script>

<style scoped>
.sessions-table {
  width: 100%;
}

.sessions-table :deep(.el-table__row) {
  cursor: pointer;
}

.detail-body {
  min-height: 80px;
}

.session-timeline {
  margin-bottom: 16px;
}

.timeline-message {
  margin-bottom: 12px;
}

.timeline-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.timeline-time {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.timeline-content {
  margin-inline-start: 8px;
}

.collapse-body {
  min-height: 40px;
}

.context-text,
.tool-result-text {
  margin: 0;
  padding: 12px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-all;
}

.no-tool-results {
  color: var(--el-text-color-secondary);
}
</style>
