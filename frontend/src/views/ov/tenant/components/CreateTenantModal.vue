<!-- 新建团队弹窗：字段与校验规则照现网 CreateTenantModal.tsx 移植；seed 在折叠的高级选项里 -->
<template>
  <ElDialog
    :model-value="modelValue"
    :title="$t('ovTenant.create.title')"
    width="520px"
    destroy-on-close
    :close-on-click-modal="false"
    @update:model-value="handleVisibleChange"
    @closed="handleClosed"
  >
    <ElAlert
      v-if="topError"
      type="error"
      show-icon
      :closable="false"
      class="mb-4!"
      data-testid="create-top-error"
      :title="topError"
    />
    <ElForm
      ref="formRef"
      :model="formState"
      :rules="rules"
      label-position="top"
      @submit.prevent="handleOk"
    >
      <ElFormItem
        :label="$t('ovTenant.create.accountIdLabel')"
        prop="account_id"
        :error="serverErrors.account_id"
      >
        <ElInput
          v-model="formState.account_id"
          data-testid="create-account-id"
          :placeholder="$t('ovTenant.create.accountIdPlaceholder')"
        />
      </ElFormItem>
      <ElFormItem
        :label="$t('ovTenant.create.adminOvIdLabel')"
        prop="admin_user_id"
        :error="serverErrors.admin_user_id"
      >
        <ElInput v-model="formState.admin_user_id" data-testid="create-admin-ov-id" />
      </ElFormItem>
      <ElFormItem
        :label="$t('ovTenant.create.adminUsernameLabel')"
        prop="admin_username"
        :error="serverErrors.admin_username"
      >
        <ElInput
          v-model="formState.admin_username"
          data-testid="create-admin-username"
          maxlength="64"
        />
      </ElFormItem>
      <ElFormItem
        :label="$t('ovTenant.create.adminPasswordLabel')"
        prop="admin_password"
        :error="serverErrors.admin_password"
      >
        <ElInput
          v-model="formState.admin_password"
          data-testid="create-admin-password"
          type="password"
          show-password
          autocomplete="new-password"
        />
      </ElFormItem>
      <ElFormItem
        :label="$t('ovTenant.create.displayNameLabel')"
        prop="display_name"
        :error="serverErrors.display_name"
      >
        <ElInput
          v-model="formState.display_name"
          data-testid="create-display-name"
          maxlength="128"
        />
      </ElFormItem>
      <ElFormItem
        :label="$t('ovTenant.create.remarkLabel')"
        prop="remark"
        :error="serverErrors.remark"
      >
        <ElInput
          v-model="formState.remark"
          data-testid="create-remark"
          type="textarea"
          maxlength="500"
          :rows="2"
        />
      </ElFormItem>
      <ElCollapse>
        <ElCollapseItem :title="$t('ovTenant.create.advancedLabel')" name="advanced">
          <ElFormItem prop="seed" :error="serverErrors.seed">
            <template #label>{{ $t("ovTenant.create.seedLabel") }}</template>
            <ElInput
              v-model="formState.seed"
              data-testid="create-seed"
              maxlength="256"
              autocomplete="off"
            />
            <div class="ov-tenant-form-hint text-xs text-g-600">
              {{ $t("ovTenant.create.seedExtra") }}
            </div>
          </ElFormItem>
        </ElCollapseItem>
      </ElCollapse>
    </ElForm>
    <template #footer>
      <ElButton data-testid="create-cancel" @click="handleCancel">
        {{ $t("ovTenant.create.cancelButton") }}
      </ElButton>
      <ElButton type="primary" data-testid="create-ok" :loading="submitting" @click="handleOk">
        {{ $t("ovTenant.create.okButton") }}
      </ElButton>
    </template>
  </ElDialog>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { ElAlert, ElButton, ElCollapse, ElCollapseItem, ElDialog, ElForm, ElFormItem, ElInput, ElMessage } from "element-plus";
import type { FormInstance, FormRules } from "element-plus";
import OVTenantAPI, { type OVTenantCreatePayload, type OVTenantCreated } from "@/api/ov/tenant";
import { checkOvPasswordStrength } from "@/utils/form";
import { extractTenantApiError } from "../api-error";

defineOptions({ name: "CreateTenantModal" });

const props = defineProps<{ modelValue: boolean }>();
const emit = defineEmits<{
  (e: "update:modelValue", value: boolean): void;
  /** 创建成功（弹窗已关闭），父页面据此刷新列表 */
  (e: "created"): void;
}>();

const { t } = useI18n();

/** 现网 CreateTenantModal 的 ID_PATTERN：字母、数字、下划线、连字符，长度 1-64 */
const ID_PATTERN = /^[A-Za-z0-9_-]{1,64}$/;

const formRef = ref<FormInstance>();
const submitting = ref(false);
const topError = ref("");

interface CreateTenantFormState {
  account_id: string;
  admin_user_id: string;
  admin_username: string;
  admin_password: string;
  display_name: string;
  remark: string;
  seed: string;
}

const emptyFormState = (): CreateTenantFormState => ({
  account_id: "",
  admin_user_id: "",
  admin_username: "",
  admin_password: "",
  display_name: "",
  remark: "",
  seed: "",
});

const formState = reactive<CreateTenantFormState>(emptyFormState());
/** 服务端 422 字段错误：按 loc 最后一个字段名挂到对应表单项（ElFormItem error 属性） */
const serverErrors = reactive<Record<string, string>>({});

const validateStrength = (_rule: unknown, value: string, callback: (error?: Error) => void) => {
  if (!value || !value.trim()) {
    callback(new Error(t("ovTenant.create.adminPasswordRequired")));
    return;
  }
  const strengthError = checkOvPasswordStrength(value);
  if (strengthError) {
    callback(new Error(strengthError));
    return;
  }
  callback();
};

const rules = computed<FormRules<CreateTenantFormState>>(() => ({
  account_id: [
    { required: true, message: t("ovTenant.create.accountIdRequired"), trigger: "blur" },
    { pattern: ID_PATTERN, message: t("ovTenant.create.idPatternMessage"), trigger: "blur" },
  ],
  admin_user_id: [
    { required: true, message: t("ovTenant.create.adminOvIdRequired"), trigger: "blur" },
    { pattern: ID_PATTERN, message: t("ovTenant.create.idPatternMessage"), trigger: "blur" },
  ],
  admin_username: [
    { required: true, message: t("ovTenant.create.adminUsernameRequired"), trigger: "blur" },
  ],
  admin_password: [{ required: true, validator: validateStrength, trigger: "blur" }],
}));

watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      topError.value = "";
      Object.keys(serverErrors).forEach((key) => delete serverErrors[key]);
    }
  }
);

/** 可选字段留空不随请求提交（对齐现网 antd Form 的未填写字段不进载荷口径） */
function buildPayload(): OVTenantCreatePayload {
  const payload: OVTenantCreatePayload = {
    account_id: formState.account_id,
    admin_user_id: formState.admin_user_id,
    admin_username: formState.admin_username,
    admin_password: formState.admin_password,
  };
  if (formState.display_name && formState.display_name.trim().length > 0) {
    payload.display_name = formState.display_name;
  }
  if (formState.remark && formState.remark.trim().length > 0) {
    payload.remark = formState.remark;
  }
  if (formState.seed && formState.seed.trim().length > 0) {
    payload.seed = formState.seed;
  }
  return payload;
}

function handleVisibleChange(value: boolean): void {
  emit("update:modelValue", value);
}

function handleClosed(): void {
  topError.value = "";
  Object.keys(serverErrors).forEach((key) => delete serverErrors[key]);
  Object.assign(formState, emptyFormState());
}

function handleCancel(): void {
  emit("update:modelValue", false);
}

async function handleOk(): Promise<void> {
  if (!formRef.value || submitting.value) return;
  // 重置上一轮的服务端字段错误后再校验
  Object.keys(serverErrors).forEach((key) => delete serverErrors[key]);
  topError.value = "";
  const valid = await formRef.value.validate().catch(() => false);
  if (!valid) return;

  submitting.value = true;
  try {
    const created = (await OVTenantAPI.create(buildPayload())).data.data as OVTenantCreated;
    // 现网口径：成功提示线下交付初始密码；key 未随创建返回时额外提示到凭证页重签
    ElMessage.success(
      t("ovTenant.create.createSuccess", { accountId: created.account_id })
    );
    if (!created.key_provisioned) {
      ElMessage.warning(t("ovTenant.create.keyNotProvisioned"));
    }
    emit("update:modelValue", false);
    emit("created");
  } catch (error) {
    // 409 等整体错误展示后端文案，弹窗不关闭；422 字段错误挂到对应表单项
    const apiError = extractTenantApiError(error, t("ovTenant.create.createFailedFallback"));
    if (Object.keys(apiError.fields).length > 0) {
      Object.assign(serverErrors, apiError.fields);
      return;
    }
    topError.value = apiError.message;
  } finally {
    submitting.value = false;
  }
}
</script>
