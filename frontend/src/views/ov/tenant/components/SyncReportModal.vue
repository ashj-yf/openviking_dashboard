<!-- 同步报告弹窗：父页面选中行后自动发起同步，成功后展示计数与差异用户（现网 SyncReportModal 展示规则） -->
<template>
  <ElDialog
    :model-value="tenant !== null"
    :title="dialogTitle"
    width="720px"
    :close-on-click-modal="false"
    @update:model-value="handleVisibleChange"
    @closed="handleClosed"
  >
    <template v-if="report">
      <ElDescriptions :column="3" size="small" border class="mb-4">
        <ElDescriptionsItem :label="$t('ovTenant.sync.ovUserCountLabel')">
          {{ report.ov_user_count }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="$t('ovTenant.sync.localUserCountLabel')">
          {{ report.local_user_count }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="$t('ovTenant.sync.matchedLabel')">
          {{ report.matched }}
        </ElDescriptionsItem>
      </ElDescriptions>

      <h4 class="ov-tenant-sync-section-title">{{ $t("ovTenant.sync.missingLocalTitle") }}</h4>
      <ElTable :data="report.missing_local" :empty-text="$t('ovTenant.sync.noDiff')" size="small">
        <ElTableColumn prop="ov_user_id" :label="$t('ovTenant.sync.colOvUserId')" />
        <ElTableColumn :label="$t('ovTenant.sync.colOvRole')">
          <template #default="{ row }">{{ row.ov_role ?? "—" }}</template>
        </ElTableColumn>
        <ElTableColumn :label="$t('ovTenant.sync.colUsername')">
          <template #default="{ row }">{{ row.username ?? "—" }}</template>
        </ElTableColumn>
      </ElTable>

      <h4 class="ov-tenant-sync-section-title">{{ $t("ovTenant.sync.extraLocalTitle") }}</h4>
      <ElTable :data="report.extra_local" :empty-text="$t('ovTenant.sync.noDiff')" size="small">
        <ElTableColumn prop="ov_user_id" :label="$t('ovTenant.sync.colOvUserId')" />
        <ElTableColumn :label="$t('ovTenant.sync.colOvRole')">
          <template #default="{ row }">{{ row.ov_role ?? "—" }}</template>
        </ElTableColumn>
        <ElTableColumn :label="$t('ovTenant.sync.colUsername')">
          <template #default="{ row }">{{ row.username ?? "—" }}</template>
        </ElTableColumn>
      </ElTable>
    </template>
  </ElDialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { ElDescriptions, ElDescriptionsItem, ElDialog, ElMessage, ElTable, ElTableColumn } from "element-plus";
import OVTenantAPI, { type OVTenantListItem, type OVTenantSyncReport } from "@/api/ov/tenant";
import { extractTenantApiError } from "../api-error";

defineOptions({ name: "SyncReportModal" });

const props = defineProps<{ tenant: OVTenantListItem | null }>();
const emit = defineEmits<{
  (e: "close"): void;
}>();

const { t } = useI18n();

const report = ref<OVTenantSyncReport | null>(null);
const submitting = ref(false);

const dialogTitle = computed(() =>
  props.tenant ? t("ovTenant.sync.title", { accountId: props.tenant.account_id }) : ""
);

// 父页面选中某行后发起同步；成功打开弹窗，失败以 toast 展示后端文案
watch(
  () => props.tenant,
  async (tenant) => {
    report.value = null;
    if (!tenant || submitting.value) return;
    submitting.value = true;
    try {
      const response = await OVTenantAPI.sync(tenant.id);
      report.value = response.data.data;
    } catch (error) {
      ElMessage.error(extractTenantApiError(error, t("ovTenant.sync.failedFallback")).message);
      emit("close");
    } finally {
      submitting.value = false;
    }
  }
);

function handleVisibleChange(value: boolean): void {
  if (!value) emit("close");
}

function handleClosed(): void {
  report.value = null;
}
</script>
