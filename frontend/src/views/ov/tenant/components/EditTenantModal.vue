<!-- 编辑团队弹窗：只改显示名与备注；留空字段不随请求提交（后端 null 语义为「不变」） -->
<template>
  <ElDialog
    :model-value="modelValue"
    :title="dialogTitle"
    width="520px"
    destroy-on-close
    :close-on-click-modal="false"
    @update:model-value="handleVisibleChange"
  >
    <ElForm :model="formState" label-position="top" @submit.prevent="handleOk">
      <ElFormItem :label="$t('ovTenant.edit.displayNameLabel')" prop="display_name">
        <ElInput
          v-model="formState.display_name"
          data-testid="edit-display-name"
          maxlength="128"
        />
      </ElFormItem>
      <ElFormItem :label="$t('ovTenant.edit.remarkLabel')" prop="remark">
        <ElInput
          v-model="formState.remark"
          data-testid="edit-remark"
          type="textarea"
          :rows="3"
          maxlength="500"
        />
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton @click="handleCancel">{{ $t("ovTenant.edit.cancelButton") }}</ElButton>
      <ElButton type="primary" data-testid="edit-save" :loading="submitting" @click="handleOk">
        {{ $t("ovTenant.edit.saveButton") }}
      </ElButton>
    </template>
  </ElDialog>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { ElButton, ElDialog, ElForm, ElFormItem, ElInput, ElMessage } from "element-plus";
import OVTenantAPI, { type OVTenantDetail, type OVTenantUpdatePayload } from "@/api/ov/tenant";
import { extractTenantApiError } from "../api-error";

defineOptions({ name: "EditTenantModal" });

const props = defineProps<{ modelValue: boolean; tenant: OVTenantDetail }>();
const emit = defineEmits<{
  (e: "update:modelValue", value: boolean): void;
  /** 保存成功（弹窗关闭），父页面据此刷新详情 */
  (e: "saved"): void;
}>();

const { t } = useI18n();

const submitting = ref(false);
const formState = reactive({ display_name: "", remark: "" });

const dialogTitle = computed(() =>
  t("ovTenant.edit.title", { accountId: props.tenant?.account_id ?? "" })
);

// 打开时回填当前值（现网 setFieldsValue 口径）
watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      formState.display_name = props.tenant?.display_name ?? "";
      formState.remark = props.tenant?.remark ?? "";
    }
  },
  { immediate: true }
);

function handleVisibleChange(value: boolean): void {
  emit("update:modelValue", value);
}

function handleCancel(): void {
  emit("update:modelValue", false);
}

/** 留空（或全空白）的可选字段不随请求提交 */
function buildBody(): OVTenantUpdatePayload {
  const body: OVTenantUpdatePayload = {};
  if (formState.display_name && formState.display_name.trim().length > 0) {
    body.display_name = formState.display_name;
  }
  if (formState.remark && formState.remark.trim().length > 0) {
    body.remark = formState.remark;
  }
  return body;
}

async function handleOk(): Promise<void> {
  if (!props.tenant || submitting.value) return;
  submitting.value = true;
  try {
    await OVTenantAPI.update(props.tenant.id, buildBody());
    ElMessage.success(t("ovTenant.edit.success"));
    emit("update:modelValue", false);
    emit("saved");
  } catch (error) {
    ElMessage.error(extractTenantApiError(error, t("ovTenant.edit.failedFallback")).message);
  } finally {
    submitting.value = false;
  }
}
</script>
