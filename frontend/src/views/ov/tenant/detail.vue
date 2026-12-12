<!-- 团队详情页（/tenants/:id）：隐藏静态路由，不进菜单；本地信息 + OV 三个区块 + 编辑 / 删除入口之外的详情操作 -->
<template>
  <div v-loading="loading" class="ov-tenant-detail-page">
    <!-- 团队不存在（404） -->
    <ElResult
      v-if="notFound"
      status="404"
      :title="$t('ovTenant.detail.notFoundTitle')"
      :sub-title="$t('ovTenant.detail.notFoundSubTitle')"
    >
      <template #extra>
        <RouterLink to="/tenants">
          <ElButton type="primary">{{ $t("ovTenant.detail.backToListButton") }}</ElButton>
        </RouterLink>
      </template>
    </ElResult>

    <!-- 其它加载失败：保留返回入口 -->
    <ElResult
      v-else-if="loadFailedMessage"
      status="warning"
      :title="$t('ovTenant.detail.loadFailedTitle')"
      :sub-title="loadFailedMessage"
    >
      <template #extra>
        <RouterLink to="/tenants">
          <ElButton>{{ $t("ovTenant.detail.backToListButton") }}</ElButton>
        </RouterLink>
      </template>
    </ElResult>

    <template v-else-if="detail">
      <div class="ov-tenant-detail-header">
        <div class="ov-tenant-detail-header-left">
          <RouterLink to="/tenants">
            <ElButton>{{ $t("ovTenant.detail.backToList") }}</ElButton>
          </RouterLink>
          <h3 class="ov-tenant-detail-title">{{ detail.account_id }}</h3>
        </div>
        <div class="ov-tenant-detail-header-right">
          <ElButton v-if="canEdit" data-testid="tenant-edit" @click="editOpen = true">
            {{ $t("ovTenant.detail.editButton") }}
          </ElButton>
          <RouterLink :to="`/users?tenant_id=${detail.id}`">
            <ElButton>{{ $t("ovTenant.detail.viewUsersButton") }}</ElButton>
          </RouterLink>
        </div>
      </div>

      <!-- OV 区块部分失败时后端仍返回 200：降级横幅 -->
      <ElAlert
        v-if="detail.ov_error"
        type="warning"
        show-icon
        :closable="false"
        class="mb-4!"
        :title="$t('ovTenant.detail.ovErrorBanner', { error: detail.ov_error })"
      />

      <ElCard shadow="never" class="mb-4">
        <ElDescriptions :column="2" border size="small">
          <ElDescriptionsItem :label="$t('ovTenant.detail.labelAccountId')">
            {{ detail.account_id }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="$t('ovTenant.detail.labelDisplayName')">
            {{ detail.display_name ?? "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="$t('ovTenant.detail.labelAdmin')">
            {{ detail.admin_user_id }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="$t('ovTenant.detail.labelUserCount')">
            {{ detail.user_count }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="$t('ovTenant.detail.labelRemark')" :span="2">
            {{ detail.remark ?? "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="$t('ovTenant.detail.labelCreatedAt')">
            {{ fmtDateTime(detail.created_at) }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="$t('ovTenant.detail.labelSyncedAt')">
            {{ fmtDateTime(detail.synced_at) }}
          </ElDescriptionsItem>
        </ElDescriptions>
      </ElCard>

      <ElCard
        v-for="section in sections"
        :key="section.key"
        shadow="never"
        class="mb-4"
      >
        <template #header>
          <div class="ov-tenant-section-header">
            <span>{{ section.title }}</span>
            <ElButton
              v-if="section.value"
              size="small"
              @click="openDrawer(section)"
            >
              {{ $t("ovTenant.detail.viewJsonButton") }}
            </ElButton>
          </div>
        </template>
        <p v-if="section.value" class="ov-tenant-section-hint">
          {{ $t("ovTenant.detail.jsonHint", { count: Object.keys(section.value).length }) }}
        </p>
        <ElEmpty v-else :description="$t('ovTenant.detail.ovUnavailable')" :image-size="60" />
      </ElCard>
    </template>

    <EditTenantModal v-model="editOpen" :tenant="detail ?? EMPTY_DETAIL" @saved="loadDetail" />
    <JsonDrawer v-model="drawerOpen" :title="drawerTitle" :value="drawerValue" />
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";
import {
  ElAlert,
  ElButton,
  ElCard,
  ElDescriptions,
  ElDescriptionsItem,
  ElEmpty,
  ElResult,
} from "element-plus";
import OVTenantAPI, { type OVTenantDetail } from "@/api/ov/tenant";
import { HttpError } from "@utils";
import { checkPerm } from "@/utils/checkPerm";
import { fmtDateTime } from "@utils/ov/datetime";
import { useWorktabStore } from "@stores";
import { extractTenantApiError } from "./api-error";
import EditTenantModal from "./components/EditTenantModal.vue";
import JsonDrawer from "./components/JsonDrawer.vue";

defineOptions({ name: "OVTenantDetail" });

const EMPTY_DETAIL: OVTenantDetail = {
  id: 0,
  account_id: "",
  display_name: null,
  remark: null,
  admin_user_id: "",
  user_count: 0,
  synced_at: null,
  created_at: null,
  ov_account: null,
  configuration: null,
  settings: null,
  ov_error: null,
};

const { t } = useI18n();
const route = useRoute();
const worktabStore = useWorktabStore();

const loading = ref(false);
const detail = ref<OVTenantDetail | null>(null);
const notFound = ref(false);
const loadFailedMessage = ref("");

const editOpen = ref(false);
const drawerOpen = ref(false);
const drawerTitle = ref("");
const drawerValue = ref<unknown>(null);

interface JsonSection {
  key: string;
  title: string;
  value: Record<string, unknown> | null;
}

const sections = computed<JsonSection[]>(() => [
  { key: "ov_account", title: t("ovTenant.detail.sectionAccount"), value: detail.value?.ov_account ?? null },
  { key: "configuration", title: t("ovTenant.detail.sectionConfiguration"), value: detail.value?.configuration ?? null },
  { key: "settings", title: t("ovTenant.detail.sectionSettings"), value: detail.value?.settings ?? null },
]);

function openDrawer(section: JsonSection): void {
  drawerTitle.value = section.title;
  drawerValue.value = section.value;
  drawerOpen.value = true;
}

/** 标签页标题立即生效；面包屑 / 浏览器标题经匹配记录 meta.title 在下一次导航生效 */
function syncTitle(name: string): void {
  worktabStore.updateTabTitle(route.fullPath, name);
  const leaf = route.matched[route.matched.length - 1];
  if (leaf) leaf.meta.title = name;
}

async function loadDetail(): Promise<void> {
  const id = Number(route.params.id);
  loading.value = true;
  notFound.value = false;
  loadFailedMessage.value = "";
  try {
    const response = await OVTenantAPI.get(id);
    detail.value = response.data.data;
    if (detail.value) {
      // 标签页经 worktab store 持久化，回退标题用本地数字 ID（与 URL 口径一致）；
      // OV account_id 是硬约束禁止写入 localStorage 的敏感字段，页面正文照现网展示
      syncTitle(detail.value.display_name || String(id));
    }
  } catch (error) {
    detail.value = null;
    if (error instanceof HttpError && error.code === 404) {
      notFound.value = true;
      return;
    }
    loadFailedMessage.value = extractTenantApiError(
      error,
      t("ovTenant.detail.loadFailedSubFallback")
    ).message;
  } finally {
    loading.value = false;
  }
}

// 从列表进入 / 在详情间切换（/tenants/1 → /tenants/2）都重新拉取
watch(
  () => route.params.id,
  () => {
    void loadDetail();
  },
  { immediate: true }
);

// 编辑按钮按钮级权限点（对账表 §3.2 第 3 条）
const canEdit = computed(() => checkPerm("ov:tenant:update"));
</script>
