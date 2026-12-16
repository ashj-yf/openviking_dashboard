<!-- 开通用户弹窗：字段与校验规则照现网 ProvisionUserModal.tsx 移植。
     team_admin 的团队与角色被锁定（不出现选择器，显示团队名——取自 OVTenantAPI.list() 的本团队行，
     无则显示占位 —，控制器裁定口径）；admin 未选团队即两段式创建，OV 专属字段隐藏、角色锁普通用户。 -->
<template>
  <ElDialog
    :model-value="modelValue"
    :title="$t('ovUser.create.title')"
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
      data-testid="provision-top-error"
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
        :label="$t('ovUser.create.usernameLabel')"
        prop="username"
        :error="serverErrors.username"
      >
        <ElInput
          v-model="formState.username"
          data-testid="provision-username"
          maxlength="64"
          autocomplete="off"
        />
      </ElFormItem>
      <ElFormItem
        :label="$t('ovUser.create.passwordLabel')"
        prop="password"
        :error="serverErrors.password"
      >
        <ElInput
          v-model="formState.password"
          data-testid="provision-password"
          type="password"
          show-password
          autocomplete="new-password"
        />
      </ElFormItem>
      <ElFormItem v-if="isTeamAdmin" :label="$t('ovUser.create.teamLabel')">
        <span data-testid="provision-locked-team">{{ ownTeamName }}</span>
      </ElFormItem>
      <ElFormItem
        v-else
        :label="$t('ovUser.create.teamLabel')"
        prop="tenant_id"
        :error="serverErrors.tenant_id"
      >
        <ElSelect
          v-model="formState.tenant_id"
          data-testid="provision-tenant"
          :placeholder="$t('ovUser.create.teamPlaceholder')"
          :loading="tenantsLoading"
          clearable
        >
          <ElOption
            v-for="tenant in tenants"
            :key="tenant.id"
            :value="tenant.id"
            :label="tenant.account_id"
          />
        </ElSelect>
        <div class="ov-user-form-hint text-xs text-g-600">
          {{ $t("ovUser.create.teamExtra") }}
        </div>
      </ElFormItem>
      <ElFormItem
        v-if="!noTenant"
        :label="$t('ovUser.create.ovUserIdLabel')"
        prop="ov_user_id"
        :error="serverErrors.ov_user_id"
      >
        <ElInput
          v-model="formState.ov_user_id"
          data-testid="provision-ov-user-id"
          maxlength="64"
          autocomplete="off"
          @input="ovTouched = true"
        />
        <div class="ov-user-form-hint text-xs text-g-600">
          {{ $t("ovUser.create.ovUserIdExtra") }}
        </div>
      </ElFormItem>
      <ElFormItem v-if="!isTeamAdmin" :label="$t('ovUser.create.roleLabel')" prop="role">
        <ElRadioGroup v-model="formState.role" :disabled="noTenant">
          <ElRadio value="user">{{ $t("ovUser.list.roleUser") }}</ElRadio>
          <ElRadio value="team_admin">{{ $t("ovUser.list.roleTeamAdmin") }}</ElRadio>
        </ElRadioGroup>
      </ElFormItem>
      <ElCollapse>
        <ElCollapseItem :title="$t('ovUser.create.advancedLabel')" name="advanced">
          <ElFormItem v-if="!noTenant" prop="seed" :error="serverErrors.seed">
            <template #label>{{ $t("ovUser.create.seedLabel") }}</template>
            <ElInput
              v-model="formState.seed"
              data-testid="provision-seed"
              maxlength="256"
              autocomplete="off"
            />
            <div class="ov-user-form-hint text-xs text-g-600">
              {{ $t("ovUser.create.seedExtra") }}
            </div>
          </ElFormItem>
        </ElCollapseItem>
      </ElCollapse>
    </ElForm>
    <template #footer>
      <ElButton data-testid="provision-cancel" @click="handleCancel">
        {{ $t("ovUser.create.cancelButton") }}
      </ElButton>
      <ElButton type="primary" data-testid="provision-ok" :loading="submitting" @click="handleOk">
        {{ $t("ovUser.create.okButton") }}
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
  ElCollapse,
  ElCollapseItem,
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
import { OVUserAPI, type OVUserCreatePayload, type OVUserRoleValue } from "@/api/ov/user";
import { useUserStore } from "@stores";
import { extractUserApiError } from "../api-error";

defineOptions({ name: "ProvisionUserModal" });

const props = defineProps<{ modelValue: boolean }>();
const emit = defineEmits<{
  (e: "update:modelValue", value: boolean): void;
  /** 开通流程结束（成功或 502 半成品），父页面据此刷新列表 */
  (e: "created"): void;
}>();

const { t } = useI18n();
const userStore = useUserStore();

/** 现网 ProvisionUserModal 的 ID_PATTERN：字母、数字、下划线、连字符，长度 1-64 */
const ID_PATTERN = /^[A-Za-z0-9_-]{1,64}$/;

const formRef = ref<FormInstance>();
const submitting = ref(false);
const topError = ref("");
const ovTouched = ref(false);

interface ProvisionUserFormState {
  username: string;
  password: string;
  tenant_id: number | null;
  ov_user_id: string;
  role: OVUserRoleValue;
  seed: string;
}

const emptyFormState = (): ProvisionUserFormState => ({
  username: "",
  password: "",
  tenant_id: null,
  ov_user_id: "",
  role: "user",
  seed: "",
});

const formState = reactive<ProvisionUserFormState>(emptyFormState());
/** 服务端 422 字段错误：按 loc 最后一个字段名挂到对应表单项（ElFormItem error 属性） */
const serverErrors = reactive<Record<string, string>>({});

const me = computed(() => userStore.ovMe);
const isTeamAdmin = computed(() => me.value?.role === "team_admin");
/** admin 未选团队：先创建为未开通账号，OV 身份与角色放宽到开通时再定（现网口径） */
const noTenant = computed(() => !isTeamAdmin.value && formState.tenant_id == null);

const tenants = ref<OVTenantListItem[]>([]);
const tenantsLoading = ref(false);

/**
 * team_admin 的锁定团队名：直接显示当前用户的 `ovMe.account_id`（现网精确 parity）。
 * 评审收尾改裁（D1）：不再调 OVTenantAPI.list()——该接口对 team_admin 必 403，
 * 零请求、零 403；无团队归属时占位 —。
 */
const ownTeamName = computed(() => me.value?.account_id ?? "—");

const rules = computed<FormRules<ProvisionUserFormState>>(() => ({
  username: [{ required: true, message: t("ovUser.create.usernameRequired"), trigger: "blur" }],
  password: [
    { required: true, message: t("ovUser.create.passwordRequired"), trigger: "blur" },
    { min: 8, max: 128, message: t("ovUser.create.passwordLength"), trigger: "blur" },
  ],
  ov_user_id: [
    { pattern: ID_PATTERN, message: t("ovUser.create.idPatternMessage"), trigger: "blur" },
  ],
}));

watch(
  () => formState.username,
  (username) => {
    // OV 用户 ID 默认跟随登录名；用户手动改过之后不再被覆盖（ovTouched）
    if (!ovTouched.value && username) formState.ov_user_id = username;
  }
);

watch(noTenant, (value) => {
  // 未选团队即未开通创建：角色强制普通用户（后端同规则 400 兜底）
  if (value) formState.role = "user";
});

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return;
    topError.value = "";
    ovTouched.value = false;
    Object.keys(serverErrors).forEach((key) => delete serverErrors[key]);
    // 团队下拉选项仅平台管理员需要（team_admin 的锁定团队名直接读 ovMe.account_id，零请求）
    if (me.value?.role === "admin") {
      void loadTenants();
    }
  }
);

async function loadTenants(): Promise<void> {
  tenantsLoading.value = true;
  try {
    const response = await OVTenantAPI.list();
    tenants.value = response.data.data ?? [];
  } catch {
    // 下拉加载失败不阻塞弹窗（选项为空，仍可提交未开通创建）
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
  ovTouched.value = false;
  Object.keys(serverErrors).forEach((key) => delete serverErrors[key]);
  Object.assign(formState, emptyFormState());
}

function handleCancel(): void {
  emit("update:modelValue", false);
}

/** tenant_id/role 仅 admin 随请求发送；team_admin 由后端按会话身份强制（契约 role 标注 @default user） */
function buildPayload(): OVUserCreatePayload {
  const body: OVUserCreatePayload = {
    username: formState.username,
    password: formState.password,
  };
  if (formState.ov_user_id.trim()) {
    body.ov_user_id = formState.ov_user_id.trim();
  }
  if (formState.seed.trim()) {
    body.seed = formState.seed.trim();
  }
  if (!isTeamAdmin.value) {
    if (formState.tenant_id != null) {
      body.tenant_id = formState.tenant_id;
    }
    // 未选团队即未开通创建：角色强制普通用户（后端同规则 400 兜底）
    body.role =
      formState.tenant_id == null
        ? "user"
        : formState.role === "team_admin"
          ? "team_admin"
          : "user";
  }
  return body;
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
    const created = (await OVUserAPI.create(buildPayload())).data.data;
    // 两段式创建：无团队 → 未开通账号，团队与密钥待列表开通时补全
    const message =
      created && created.tenant_id == null
        ? t("ovUser.create.successWithoutTenant", { username: created.username })
        : t("ovUser.create.successWithTenant", { username: created?.username ?? "" });
    ElMessage.success({ message, duration: 6000 });
    emit("update:modelValue", false);
    emit("created");
  } catch (error) {
    const apiError = extractUserApiError(error, t("ovUser.create.failedFallback"));
    if (apiError.status === 502) {
      // OV 侧已注册但签发失败：半成品保留 OV 归属，可经「重签密钥」复活补救（B4 R1）
      ElMessage.warning({ message: apiError.message, duration: 8000 });
      emit("update:modelValue", false);
      emit("created");
      return;
    }
    if (apiError.status === 403) {
      ElMessage.error(apiError.message);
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
