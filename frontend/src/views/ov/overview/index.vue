<!-- 系统总览页（/overview）：KPI 卡 + 健康卡 + observer 七组件卡 + OV 摘要卡 + 数据看板入口
     （现网 OverviewPage.tsx 移植；KPI/标签/文案按角色与权限点呈现，30s 双查询轮询） -->
<template>
  <div class="ov-overview-page p-4">
    <h3 class="m-0 mb-4 text-lg font-semibold text-(--el-text-color-primary)">
      {{ $t("ovOverview.title") }}
    </h3>

    <div class="mb-4 flex items-center gap-3">
      <span class="text-sm text-(--el-text-color-secondary)">
        {{ $t("ovOverview.autoRefreshHint") }}
      </span>
      <ElButton data-testid="overview-refresh" :icon="Refresh" @click="handleRefresh">
        {{ $t("ovOverview.refresh") }}
      </ElButton>
    </div>

    <!-- summary 端点失败：显式呈错 + 重试，页面壳不白屏（observer 查询独立不受影响） -->
    <ElAlert v-if="summaryError" type="error" show-icon :closable="false" class="mb-4!">
      <template #title>
        <span>{{ summaryError }}</span>
      </template>
      <ElButton size="small" type="danger" data-testid="summary-retry" @click="loadSummary">
        {{ $t("ovOverview.retry") }}
      </ElButton>
    </ElAlert>

    <div v-loading="summaryLoading" class="min-h-16">
      <template v-if="summary">
        <!-- KPI 区：admin 四卡（含团队数）；team_admin 三卡（无团队数卡，后端本团队收窄） -->
        <ElRow :gutter="16">
          <ElCol v-if="isAdmin" :span="6" class="mb-4">
            <StatisticCard
              :title="$t('ovOverview.kpiTenantCount')"
              :value="summary.tenant_count ?? '—'"
            />
          </ElCol>
          <ElCol :span="isAdmin ? 6 : 8" class="mb-4">
            <StatisticCard
              :title="isAdmin ? $t('ovOverview.kpiUsersTotal') : $t('ovOverview.kpiUsersTotalTeam')"
              :value="summary.users_total"
            />
          </ElCol>
          <ElCol :span="isAdmin ? 6 : 8" class="mb-4">
            <StatisticCard :title="$t('ovOverview.kpiUsersActive')" :value="summary.users_active" />
          </ElCol>
          <ElCol :span="isAdmin ? 6 : 8" class="mb-4">
            <StatisticCard
              :title="$t('ovOverview.kpiUsersDisabled')"
              :value="summary.users_disabled"
            />
          </ElCol>
        </ElRow>

        <BrowseEntriesCard />
        <HealthCard :summary="summary" class="mt-4!" />
        <OvSummaryCard
          v-if="canObserver"
          :summary="summary"
          class="mt-4!"
          @open-json="summaryJsonOpen = true"
        />
      </template>
    </div>

    <!-- observer 七卡区与 OV 摘要卡只对有 ov:overview:observer 权限的角色渲染
         （超管直通；现网行为 admin 才有、team_admin 无；权限判定走 checkPerm） -->
    <ObserverSection
      v-if="canObserver"
      class="mt-6!"
      :observer="observer"
      :loading="observerLoading"
      :error="observerError"
      @retry="loadObserver"
      @open="openObserverJson"
    />

    <OverviewJsonDrawer
      v-model="summaryJsonOpen"
      :title="$t('ovOverview.ovSummaryDrawerTitle')"
      :value="summary?.ov_summary ?? null"
    />
    <OverviewJsonDrawer
      :model-value="observerDrawerOpen"
      :title="observerDrawerTitle"
      :value="observerJsonData"
      :loading="observerJsonLoading"
      :error="observerJsonError"
      @update:model-value="handleObserverDrawerChange"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { ElAlert, ElButton, ElCol, ElRow } from "element-plus";
import { Refresh } from "@element-plus/icons-vue";
import { vLoading as ElLoadingDirective } from "element-plus/es/components/loading/index";
// v-loading 指令样式：unplugin-element-plus 不映射深路径导入，此处显式引入
import "element-plus/es/components/loading/style/css";
import { OVOverviewAPI, type ObserverAggregate, type OverviewSummary } from "@/api/ov/overview";
import { checkPerm } from "@/utils/checkPerm";
import { useUserStore } from "@stores";
import { extractOverviewErrorMessage } from "./overview-error";
import { OVERVIEW_REFRESH_INTERVAL_MS } from "./constants";
import BrowseEntriesCard from "./components/BrowseEntriesCard.vue";
import HealthCard from "./components/HealthCard.vue";
import OverviewJsonDrawer from "./components/OverviewJsonDrawer.vue";
import ObserverSection from "./components/ObserverSection.vue";
import OvSummaryCard from "./components/OvSummaryCard.vue";
import StatisticCard from "./components/StatisticCard.vue";

defineOptions({ name: "OvOverview" });

const vLoading = ElLoadingDirective;

const { t } = useI18n();

const userStore = useUserStore();
/** KPI 卡形态（团队数卡有无、用户总数标题）由 OV 身份角色决定（现网 isAdmin 语义） */
const isAdmin = computed(() => userStore.ovMe?.role === "admin");
/** observer 区与 OV 摘要卡按权限点渲染（checkPerm 超管直通） */
const canObserver = computed(() => checkPerm("ov:overview:observer"));

// ---- summary 查询（KPI + 健康 + OV 分节；OV 分节失败由 ov_error 降级呈现） ----
const summary = ref<OverviewSummary | null>(null);
const summaryLoading = ref(false);
const summaryError = ref<string | null>(null);

async function loadSummary(): Promise<void> {
  // 首次加载（尚无数据）呈 loading；轮询重取保留旧数据不闪 loading（同 react-query 行为）
  if (!summary.value) summaryLoading.value = true;
  summaryError.value = null;
  try {
    const response = await OVOverviewAPI.summary();
    summary.value = response.data.data ?? null;
  } catch (error) {
    summaryError.value = extractOverviewErrorMessage(error);
  } finally {
    summaryLoading.value = false;
  }
}

// ---- observer 聚合查询（仅可观察权限角色发起） ----
const observer = ref<ObserverAggregate | null>(null);
const observerLoading = ref(false);
const observerError = ref<string | null>(null);

async function loadObserver(): Promise<void> {
  if (!observer.value) observerLoading.value = true;
  observerError.value = null;
  try {
    const response = await OVOverviewAPI.observer();
    observer.value = response.data.data ?? null;
  } catch (error) {
    observerError.value = extractOverviewErrorMessage(error);
  } finally {
    observerLoading.value = false;
  }
}

// ---- 抽屉状态 ----
const summaryJsonOpen = ref(false);

const observerJsonKey = ref<string | null>(null);
const observerJsonData = ref<Record<string, unknown> | null>(null);
const observerJsonLoading = ref(false);
const observerJsonError = ref<string | null>(null);

const observerDrawerOpen = computed(() => observerJsonKey.value !== null);
const observerDrawerTitle = computed(() =>
  observerJsonKey.value
    ? t("ovOverview.observerDrawerTitle", { key: observerJsonKey.value })
    : t("ovOverview.observerDrawerFallbackTitle")
);

/**
 * observer 卡点击：打开抽屉并调单组件接口取原始 JSON（契约 #34）。
 * 响应信封 `data` 为 ObserverComponentOut 包装（`{ data, error }`），内层 `data`
 * 才是组件原始 JSON；单组件降级（`error` 非空）在抽屉内呈错误 Alert，不渲染原文。
 */
async function openObserverJson(key: string): Promise<void> {
  observerJsonKey.value = key;
  observerJsonData.value = null;
  observerJsonError.value = null;
  observerJsonLoading.value = true;
  try {
    const response = await OVOverviewAPI.observerOne(key);
    const component = response.data.data ?? null;
    observerJsonError.value = component?.error || null;
    observerJsonData.value = component?.data ?? null;
  } catch (error) {
    observerJsonError.value = extractOverviewErrorMessage(error);
  } finally {
    observerJsonLoading.value = false;
  }
}

function handleObserverDrawerChange(open: boolean): void {
  if (!open) {
    observerJsonKey.value = null;
    observerJsonData.value = null;
    observerJsonError.value = null;
  }
}

// ---- 手动刷新与 30s 轮询（OVR-6：summary 与 observer 双查询共用 30s 间隔） ----
function handleRefresh(): void {
  void loadSummary();
  if (canObserver.value) void loadObserver();
}

let refreshTimer: ReturnType<typeof setInterval> | undefined;

onMounted(() => {
  void loadSummary();
  if (canObserver.value) void loadObserver();
  refreshTimer = setInterval(() => {
    void loadSummary();
    if (canObserver.value) void loadObserver();
  }, OVERVIEW_REFRESH_INTERVAL_MS);
});

onUnmounted(() => {
  if (refreshTimer !== undefined) clearInterval(refreshTimer);
});
</script>
