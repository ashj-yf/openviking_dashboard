<!-- 未开通用户开通弹窗：为未开通用户（两段式预建账号，D6 后 LDAP JIT 建档同构）补全团队与 OV 身份。
     字段与校验规则照现网 ProvisionJitModal.tsx 移植。 -->
<template>
  <ElDialog
    :model-value="modelValue"
    :title="$t('ovUser.provision.title')"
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
      data-testid="jit-top-error"
      :title="topError"
    />
    <ElForm
      ref="formRef"
      :model="formState"
      :rules="rules"
      label-position="top"
      @submit.prevent="handleOk"
    >
      <ElFormItem :label="$t('ovUser.provision.usernameLabel')">
        <span data-testid="jit-username">{{ user.username }}</span>
      </ElFormItem>
      <ElFormItem
        :label="$t('ovUser.provision.teamLabel')"
        prop="tenant_id"
        :error="serverErrors.tenant_id"
      >
        <ElSelect
          v-model="formState.tenant_id"
          data-testid="jit-tenant"
          :placeholder="$t('ovUser.provision.teamPlaceholder')"
          :loading="tenantsLoading"
        >
          <ElOption
            v-for="tenant in tenants"
            :key="tenant.id"
            :value="tenant.id"
            :label="tenant.account_id"
          />
        </ElSelect>
      </ElFormItem>
      <ElFormItem :label="$t('ovUser.provision.roleLabel')" prop="role">
        <ElRadioGroup v-model="formState.role">
          <ElRadio value="user">{{ $t("ovUser.list.roleUser") }}</ElRadio>
          <ElRadio value="team_admin">{{ $t("ovUser.list.roleTeamAdmin") }}</ElRadio>
        </ElRadioGroup>
      </ElFormItem>
      <ElFormItem
        :label="$t('ovUser.provision.ovUserIdLabel')"
        prop="ov_user_id"
        :error="serverErrors.ov_user_id"
      >
        <ElInput
          v-model="formState.ov_user_id"
          data-testid="jit-ov-user-id"
          maxlength="64"
          autocomplete="off"
        />
        <div class="ov-user-form-hint text-xs text-g-600">
          {{ $t("ovUser.provision.ovUserIdExtra") }}
        </div>
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton data-testid="jit-cancel" @click="handleCancel">
        {{ $t("ovUser.provision.cancelButton") }}
      </ElButton>
      <ElButton type="primary" data-testid="jit-ok" :loading="submitting" @click="handleOk">
        {{ $t("ovUser.provision.okButton") }}
      </ElButton>
    </template>
  </ElDialog>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import {
  ElAlert,
  ElButton,
  ElDialog,
  ElForm,
  ElFormItem,
  ElInput,
  ElMessage,
  ElOption,
  ElRadio,
  ElRadioGroup,
  ElSelect,
} from "element-plus";
import type { FormInstance, FormRules } from "element-plus";
import OVTenantAPI, { type OVTenantListItem } from "@/api/ov/tenant";
import {
  OVUserAPI,
  type OVUserListItem,
  type OVUserProvisionPayload,
  type OVUserRoleValue,
} from "@/api/ov/user";
import { extractUserApiError } from "../api-error";

defineOptions({ name: "ProvisionJitModal" });

const props = defineProps<{ modelValue: boolean; user: OVUserListItem }>();
const emit = defineEmits<{
  (e: "update:modelValue", value: boolean): void;
  /** 开通流程结束（成功或 502 半成品），父页面据此刷新列表 */
  (e: "provisioned"): void;
}>();

const { t } = useI18n();

const ID_PATTERN = /^[A-Za-z0-9_-]{1,64}$/;

const formRef = ref<FormInstance>();
const submitting = ref(false);
const topError = ref("");

interface ProvisionJitFormState {
  tenant_id: number | null;
  role: OVUserRoleValue;
  ov_user_id: string;
}

const emptyFormState = (): ProvisionJitFormState => ({
  tenant_id: null,
  role: "user",
  ov_user_id: "",
});

const formState = reactive<ProvisionJitFormState>(emptyFormState());
const serverErrors = reactive<Record<string, string>>({});

const tenants = ref<OVTenantListItem[]>([]);
const tenantsLoading = ref(false);

const rules = computed<FormRules<ProvisionJitFormState>>(() => ({
  tenant_id: [{ required: true, message: t("ovUser.provision.teamRequired"), trigger: "change" }],
  ov_user_id: [
    { pattern: ID_PATTERN, message: t("ovUser.provision.idPatternMessage"), trigger: "blur" },
  ],
}));

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return;
    topError.value = "";
    Object.keys(serverErrors).forEach((key) => delete serverErrors[key]);
    void loadTenants();
  }
);

async function loadTenants(): Promise<void> {
  tenantsLoading.value = true;
  try {
    const response = await OVTenantAPI.list();
    tenants.value = response.data.data ?? [];
  } catch {
    tenants.value = [];
  } finally {
    tenantsLoading.value = false;
  }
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
  Object.keys(serverErrors).forEach((key) => delete serverErrors[key]);
  topError.value = "";
  const valid = await formRef.value.validate().catch(() => false);
  if (!valid) return;

  submitting.value = true;
  const payload: OVUserProvisionPayload = {
    tenant_id: formState.tenant_id!,
    role: formState.role === "team_admin" ? "team_admin" : "user",
  };
  if (formState.ov_user_id.trim()) {
    payload.ov_user_id = formState.ov_user_id.trim();
  }
  try {
    const updated = (await OVUserAPI.provision(props.user.id, payload)).data.data;
    ElMessage.success({
      message: t("ovUser.provision.success", {
        username: updated?.username ?? props.user.username,
      }),
      duration: 6000,
    });
    emit("update:modelValue", false);
    emit("provisioned");
  } catch (error) {
    const apiError = extractUserApiError(error, t("ovUser.provision.failedFallback"));
    if (apiError.status === 502) {
      // OV 侧已注册但签发失败：半成品保留 OV 归属，可经「重签密钥」复活补救（B4 R1）
      ElMessage.warning({ message: apiError.message, duration: 8000 });
      emit("update:modelValue", false);
      emit("provisioned");
      return;
    }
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

<style scoped>
.ov-user-form-hint {
  width: 100%;
  line-height: 1.4;
}
</style>
