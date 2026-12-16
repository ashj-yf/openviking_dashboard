<!-- 检索页（/browse/search）：语义 find / 内容 grep / 文件名 glob 三模式（现网 SearchPage.tsx 逐语义移植）
     - grep/glob 必填 uri（默认 viking://resources），前端先行校验 viking:// 前缀，
       不合法内联报错且不发请求（后端 422 兜底）；
     - OV 结果字段未真机固化：条目可为对象或纯字符串，逐字段容错抽取（不锁死类型），
       容器键 results/items/matches/files 依次回退；
     - 结果点击跳转 /browse/resources?uri=<path>（资源页由 M14c 交付，跳转参数在此锁定）；
     - 需求变更 2026-12-01：个人空间命中（viking://user 精确值或 viking://user/ 前缀）不隐藏，
       仅在路径旁加「个人空间」Tag 供 admin 区分全局/个人命中；
     - 代看视角切换后检索自动以新 as_user_id 重发（现网 F2：queryFn 读当前视角）。 -->
<template>
  <div class="ov-browse-search-page p-4">
    <h3 class="m-0 mb-4 text-lg font-semibold text-(--el-text-color-primary)">
      {{ $t("ovBrowseSearch.title") }}
    </h3>

    <AsUserBar :value="asUserId" :view="{ role: userStore.ovMe?.role }" @change="handleViewChange" />

    <div class="mode-row">
      <ElRadioGroup :model-value="mode" @update:model-value="switchMode">
        <ElRadioButton value="find">{{ $t("ovBrowseSearch.modeFind") }}</ElRadioButton>
        <ElRadioButton value="grep">{{ $t("ovBrowseSearch.modeGrep") }}</ElRadioButton>
        <ElRadioButton value="glob">{{ $t("ovBrowseSearch.modeGlob") }}</ElRadioButton>
      </ElRadioGroup>
    </div>

    <template v-if="mode !== 'find'">
      <ElInput
        v-model="uri"
        data-testid="search-uri"
        :placeholder="$t('ovBrowseSearch.uriPlaceholder')"
        class="uri-input"
      />
      <div v-if="uriError" class="field-error" role="alert">{{ uriError }}</div>
    </template>

    <div class="query-row">
      <ElInput
        v-model="query"
        data-testid="search-query"
        :placeholder="queryPlaceholder"
        @keyup.enter="submit"
      />
      <ElButton type="primary" data-testid="search-submit" @click="submit">
        {{ $t("ovBrowseSearch.submit") }}
      </ElButton>
    </div>

    <ElButton type="primary" link data-testid="advanced-toggle" class="advanced-toggle" @click="advancedOpen = !advancedOpen">
      {{ advancedOpen ? $t("ovBrowseSearch.advancedCollapse") : $t("ovBrowseSearch.advancedToggle") }}
    </ElButton>

    <div v-if="advancedOpen" class="advanced-row">
      <template v-if="mode === 'find'">
        <ElInput
          v-model="limit"
          data-testid="advanced-limit"
          :placeholder="$t('ovBrowseSearch.limitPlaceholder')"
          class="advanced-input"
        />
        <ElInput
          v-model="scoreThreshold"
          data-testid="advanced-score-threshold"
          :placeholder="$t('ovBrowseSearch.scoreThresholdPlaceholder')"
          class="advanced-input-wide"
        />
      </template>
      <template v-else>
        <ElInput
          v-model="nodeLimit"
          data-testid="advanced-node-limit"
          :placeholder="$t('ovBrowseSearch.nodeLimitPlaceholder')"
          class="advanced-input"
        />
      </template>
      <div v-if="advancedError" class="field-error" role="alert">{{ advancedError }}</div>
    </div>

    <!-- 检索失败：显式呈错 + 重试，而非空结果假成功（现网口径） -->
    <ElAlert
      v-if="searchError"
      data-testid="search-load-error"
      type="error"
      show-icon
      :closable="false"
      class="mb-3!"
    >
      <template #title>
        <span>{{ searchError }}</span>
      </template>
      <ElButton size="small" type="danger" @click="runSearch">
        {{ $t("ovBrowseCommon.retry") }}
      </ElButton>
    </ElAlert>

    <div v-loading="searching && submitted !== null" class="results-area">
      <template v-if="submitted !== null && !searching && !searchError">
        <div v-if="hits.length === 0" class="no-results">{{ $t("ovBrowseSearch.noResults") }}</div>
        <ul v-else class="hit-list" data-testid="search-results">
          <li
            v-for="(hit, index) in hits"
            :key="index"
            class="hit-item"
            :class="{ clickable: hitUri(hit) !== null }"
            @click="openHit(hit)"
          >
            <div class="hit-title-row">
              <span class="hit-title">{{ hitTitle(hit) ?? "—" }}</span>
              <span class="hit-score">{{ hitScore(hit) }}</span>
            </div>
            <div class="hit-path-row">
              <span class="hit-path">{{ hitUri(hit) ?? "—" }}</span>
              <ElTag v-if="isPersonalSpaceUri(hitUri(hit))" color="purple" class="personal-tag">
                {{ $t("ovBrowseSearch.personalSpaceTag") }}
              </ElTag>
            </div>
            <div class="hit-meta">{{ hitLine(hit) }} · {{ hitUpdatedAt(hit) }}</div>
            <p v-if="hitSnippet(hit) !== null" class="hit-snippet">{{ hitSnippet(hit) }}</p>
          </li>
        </ul>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";
import { ElAlert, ElButton, ElInput, ElRadioButton, ElRadioGroup, ElTag } from "element-plus";
import { vLoading as ElLoadingDirective } from "element-plus/es/components/loading/index";
// v-loading 指令样式：unplugin-element-plus 不映射深路径导入，此处显式引入
import "element-plus/es/components/loading/style/css";
import { OVBrowseAPI } from "@/api/ov/browse";
import { fmtDateTime } from "@utils/ov/datetime";
import { useUserStore } from "@stores";
import { extractBrowseErrorMessage } from "../components/browse-error";
import AsUserBar from "../components/AsUserBar.vue";

defineOptions({ name: "OvBrowseSearch" });

const vLoading = ElLoadingDirective;

const { t } = useI18n();
const router = useRouter();
const userStore = useUserStore();

type SearchMode = "find" | "grep" | "glob";

const URI_PREFIX = "viking://";
const DEFAULT_URI = "viking://resources";

/**
 * 个人空间命中判定（需求变更 2026-12-01：admin 看板展示除 viking://user/ 外全部资源）。
 * 与 M14c ResourcesPage 的 shouldHideUri 同源口径（viking://user 精确值或 viking://user/
 * 前缀；user 后必须紧跟 `/`，viking://users 之类不误伤），但用途相反——此处仅做标注，
 * 结果不隐藏、不发过滤请求（过滤由数据面/后端决定）。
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

// ---- 表单状态 ----
const mode = ref<SearchMode>("find");
const query = ref("");
const uri = ref(DEFAULT_URI);
const asUserId = ref<number | null>(null);
const advancedOpen = ref(false);
const limit = ref("");
const scoreThreshold = ref("");
const nodeLimit = ref("");
const uriError = ref<string | null>(null);
// F6（现网 B2 评审）：高级参数须为合法数字，非数字提交会静默变 null 被后端丢弃。
const advancedError = ref<string | null>(null);

interface SubmittedSearch {
  mode: SearchMode;
  query: string;
  uri: string;
  advanced: { limit?: number; scoreThreshold?: number; nodeLimit?: number };
}

// F2（现网 B2 评审）：检索读**当前** asUserId（而非提交时快照），代看切换后自动重查，
// 避免旧视角结果与新视角警示条并存。
const submitted = ref<SubmittedSearch | null>(null);
const searching = ref(false);
const searchError = ref<string | null>(null);
const payload = ref<Record<string, unknown> | unknown[] | null>(null);

const queryPlaceholder = computed(() =>
  mode.value === "find"
    ? t("ovBrowseSearch.findPlaceholder")
    : mode.value === "grep"
      ? t("ovBrowseSearch.grepPlaceholder")
      : t("ovBrowseSearch.globPlaceholder")
);

function handleViewChange(id: number | null) {
  asUserId.value = id;
}

function switchMode(next: string | number | boolean | undefined) {
  mode.value = next as SearchMode;
  uriError.value = null;
}

// ---- 检索执行 ----

async function runSearch() {
  const params = submitted.value;
  if (!params) return;
  searching.value = true;
  searchError.value = null;
  try {
    let response;
    if (params.mode === "find") {
      response = await OVBrowseAPI.searchFind({
        query: params.query,
        limit: params.advanced.limit,
        score_threshold: params.advanced.scoreThreshold,
        as_user_id: asUserId.value ?? undefined,
      });
    } else if (params.mode === "grep") {
      response = await OVBrowseAPI.searchGrep({
        pattern: params.query,
        uri: params.uri,
        node_limit: params.advanced.nodeLimit,
        as_user_id: asUserId.value ?? undefined,
      });
    } else {
      response = await OVBrowseAPI.searchGlob({
        pattern: params.query,
        uri: params.uri,
        node_limit: params.advanced.nodeLimit,
        as_user_id: asUserId.value ?? undefined,
      });
    }
    payload.value = response.data.data ?? null;
  } catch (error) {
    searchError.value = extractBrowseErrorMessage(error);
    payload.value = null;
  } finally {
    searching.value = false;
  }
}

// 提交（submitted 变化）与视角切换（asUserId 变化）都触发重查；检索参数读当前视角
watch([submitted, asUserId], () => {
  if (submitted.value !== null) void runSearch();
});

function submit() {
  if (!query.value.trim()) return;
  if (mode.value !== "find") {
    const trimmed = uri.value.trim();
    if (!trimmed.startsWith(URI_PREFIX)) {
      uriError.value = t("ovBrowseSearch.uriPrefixError");
      return;
    }
  }
  // F6（现网 B2 评审）：limit/node_limit 须正整数；score_threshold 须 0~1 数字。
  const badNumber = (value: string): boolean =>
    value.trim() !== "" && !/^\d+$/.test(value.trim());
  const badScore = (value: string): boolean =>
    value.trim() !== "" &&
    (!/^\d+(\.\d+)?$/.test(value.trim()) || Number(value) < 0 || Number(value) > 1);
  if (
    (mode.value === "find" && (badNumber(limit.value) || badScore(scoreThreshold.value))) ||
    (mode.value !== "find" && badNumber(nodeLimit.value))
  ) {
    advancedError.value = t("ovBrowseSearch.advancedNumericError");
    return;
  }
  advancedError.value = null;
  uriError.value = null;
  submitted.value = {
    mode: mode.value,
    query: query.value.trim(),
    uri: uri.value.trim(),
    advanced: {
      limit: limit.value ? Number(limit.value) : undefined,
      scoreThreshold: scoreThreshold.value ? Number(scoreThreshold.value) : undefined,
      nodeLimit: nodeLimit.value ? Number(nodeLimit.value) : undefined,
    },
  };
}

const hits = computed(() => (payload.value ? extractHits(payload.value) : []));

function openHit(hit: unknown) {
  const target = hitUri(hit);
  if (target) router.push({ path: "/browse/resources", query: { uri: target } });
}
</script>

<style scoped>
.mode-row {
  margin-bottom: 12px;
}

.uri-input {
  max-width: 480px;
  margin-bottom: 12px;
}

.query-row {
  display: flex;
  gap: 8px;
  max-width: 640px;
  margin-bottom: 8px;
}

.advanced-toggle {
  padding-left: 0;
}

.advanced-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-bottom: 12px;
}

.advanced-input {
  width: 120px;
}

.advanced-input-wide {
  width: 160px;
}

.field-error {
  color: var(--el-color-danger);
  font-size: 12px;
}

.results-area {
  min-height: 24px;
}

.no-results {
  padding: 16px 0;
  text-align: center;
  color: var(--el-text-color-secondary);
}

.hit-list {
  list-style: none;
  margin: 0;
  padding: 0;
}

.hit-item {
  padding: 12px 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
  cursor: default;
}

.hit-item.clickable {
  cursor: pointer;
}

.hit-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.hit-score {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.hit-path-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 4px;
}

.hit-path {
  font-size: 13px;
}

.personal-tag {
  margin-inline-end: 0;
}

.hit-meta {
  margin-top: 4px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.hit-snippet {
  margin: 4px 0 0;
  color: var(--el-text-color-secondary);
  font-size: 13px;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
</style>
