<!-- 删除团队弹窗：二次确认 + 勾选确认后才能提交，请求体 { confirm: true } 由接口模块携带 -->
<template>
  <ElDialog
    :model-value="tenant !== null"
    :title="dialogTitle"
    width="480px"
    :close-on-click-modal="false"
    @update:model-value="handleVisibleChange"
    @closed="handleClosed"
  >
    <ElAlert type="error" show-icon :closable="false" :title="$t('ovTenant.delete.warning')" />
    <ElCheckbox v-model="acknowledged" class="mt-4!">
      {{ $t("ovTenant.delete.acknowledgeLabel") }}
    </ElCheckbox>
    <template #footer>
      <ElButton @click="handleCancel">{{ $t("ovTenant.delete.cancelButton") }}</ElButton>
      <ElButton
        type="primary"
        danger
        data-testid="delete-confirm"
        :disabled="!acknowledged"
        :loading="submitting"
        @click="handleOk"
      >
        {{ $t("ovTenant.delete.confirmButton") }}
      </ElButton>
    </template>
  </ElDialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { ElAlert, ElButton, ElCheckbox, ElDialog, ElMessage } from "element-plus";
import OVTenantAPI, { type OVTenantListItem } from "@/api/ov/tenant";
import { extractTenantApiError } from "../api-error";

defineOptions({ name: "DeleteTenantModal" });

const props = defineProps<{ tenant: OVTenantListItem | null }>();
const emit = defineEmits<{
  (e: "close"): void;
  /** 删除成功（弹窗关闭），父页面据此刷新列表 */
  (e: "deleted"): void;
}>();

const { t } = useI18n();

const acknowledged = ref(false);
const submitting = ref(false);

const dialogTitle = computed(() =>
  props.tenant ? t("ovTenant.delete.title", { accountId: props.tenant.account_id }) : ""
);

watch(
  () => props.tenant,
  () => {
    acknowledged.value = false;
  }
);

function handleVisibleChange(value: boolean): void {
  if (!value) emit("close");
}

function handleClosed(): void {
  acknowledged.value = false;
}

function handleCancel(): void {
  emit("close");
}

async function handleOk(): Promise<void> {
  if (!props.tenant || !acknowledged.value || submitting.value) return;
  submitting.value = true;
  try {
    await OVTenantAPI.remove(props.tenant.id);
    ElMessage.success(t("ovTenant.delete.success", { accountId: props.tenant.account_id }));
    emit("close");
    emit("deleted");
  } catch (error) {
    ElMessage.error(
      extractTenantApiError(error, t("ovTenant.delete.failedFallback")).message
    );
  } finally {
    submitting.value = false;
  }
}
</script>
