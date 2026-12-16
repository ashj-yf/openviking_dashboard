<!-- 改密页（/change-password）：承载 must_change_password 强制改密门禁，改密只调用 POST /ov_user/change-password -->
<template>
  <div
    class="ov-change-password-page flex min-h-screen w-full items-center justify-center bg-(--fa-canvas) px-4 py-10"
  >
    <ElCard class="ov-change-password-card w-full max-w-md rounded-xl" shadow="hover">
      <template #header>
        <div class="flex flex-col gap-1">
          <span class="text-xs font-medium tracking-wide text-(--el-color-primary)">
            {{ brandName }}
          </span>
          <h1 class="m-0 text-xl font-semibold text-(--el-text-color-primary)">
            {{ headingText }}
          </h1>
          <p v-if="!isEnvAdmin" class="m-0 text-sm text-(--el-text-color-secondary)">
            {{ $t("changePassword.subTitle") }}
          </p>
        </div>
      </template>

      <ElAlert
        v-if="!isEnvAdmin && userStore.mustChangePassword"
        type="warning"
        show-icon
        :closable="false"
        class="mb-5!"
        :title="$t('changePassword.forceTitle')"
      />

      <!-- 超管账号 UI 禁改密：密码仅可经 .env 配置修改后重启生效（01 AUTH-3，现网 ChangePasswordPage 口径）——仅显示提示，不渲染表单 -->
      <ElAlert
        v-if="isEnvAdmin"
        type="warning"
        show-icon
        :closable="false"
        data-testid="env-admin-hint"
        :title="$t('changePassword.envAdminHint')"
      />

      <ElForm
        v-if="!isEnvAdmin"
        ref="formRef"
        :model="formState"
        :rules="rules"
        label-position="top"
        status-icon
        @submit.prevent="handleSubmit"
      >
        <ElFormItem :label="$t('changePassword.oldPassword')" prop="old_password">
          <ElInput
            v-model="formState.old_password"
            type="password"
            autocomplete="current-password"
            show-password
            data-testid="old-password"
            :placeholder="$t('changePassword.oldPasswordPlaceholder')"
          />
        </ElFormItem>

        <ElFormItem :label="$t('changePassword.newPassword')" prop="new_password">
          <ElInput
            v-model="formState.new_password"
            type="password"
            autocomplete="new-password"
            show-password
            data-testid="new-password"
            :placeholder="$t('changePassword.newPasswordPlaceholder')"
          />
        </ElFormItem>

        <ElFormItem :label="$t('changePassword.confirmPassword')" prop="confirm_password">
          <ElInput
            v-model="formState.confirm_password"
            type="password"
            autocomplete="new-password"
            show-password
            data-testid="confirm-password"
            :placeholder="$t('changePassword.confirmPasswordPlaceholder')"
          />
        </ElFormItem>

        <div class="mt-6 flex flex-col gap-3">
          <ElButton
            type="primary"
            class="h-10 w-full"
            native-type="submit"
            data-testid="change-password-submit"
            :loading="submitting"
          >
            {{ $t("changePassword.submit") }}
          </ElButton>

          <ElButton
            plain
            class="ml-0! h-10 w-full"
            native-type="button"
            data-testid="change-password-logout"
            :disabled="submitting"
            @click="handleLogout"
          >
            {{ $t("changePassword.logout") }}
          </ElButton>
        </div>
      </ElForm>
    </ElCard>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { useI18n } from "vue-i18n";
import { ElAlert, ElButton, ElCard, ElForm, ElFormItem, ElInput, ElMessage } from "element-plus";
import type { FormInstance, FormRules } from "element-plus";
import OVUserAPI from "@/api/ov/user";
import AppConfig from "@/config";
import { router } from "@/router";
import { useUserStore } from "@stores";
import { Auth, checkOvPasswordStrength, redirectToLogin } from "@utils";

defineOptions({ name: "ChangePassword" });

/** 页面表单状态：确认密码仅用于前端一致性校验，不随请求提交 */
interface ChangePasswordFormState {
  old_password: string;
  new_password: string;
  confirm_password: string;
}

const { t } = useI18n();
const userStore = useUserStore();

const brandName = AppConfig.systemInfo.name;

// .env 超管判定来自 /ov_user/me（OVMeOut.is_env_admin）：超管仅显示 .env 提示，不提供表单
const isEnvAdmin = computed(() => userStore.ovMe?.is_env_admin === true);

const headingText = computed(() => {
  // 现网超管卡片标题固定为「修改密码」；普通用户强制态显示强制告警标题
  if (isEnvAdmin.value) return t("changePassword.title");
  return userStore.mustChangePassword ? t("changePassword.forceTitle") : t("changePassword.title");
});

const formRef = ref<FormInstance>();
const submitting = ref(false);

const formState = reactive<ChangePasswordFormState>({
  old_password: "",
  new_password: "",
  confirm_password: "",
});

const validateNewPassword = (_rule: unknown, value: string, callback: (error?: Error) => void) => {
  if (!value || !value.trim()) {
    callback(new Error(t("changePassword.newPasswordRequired")));
    return;
  }
  const strengthError = checkOvPasswordStrength(value);
  if (strengthError) {
    callback(new Error(strengthError));
    return;
  }
  if (formState.old_password && value === formState.old_password) {
    callback(new Error(t("changePassword.passwordSameAsOld")));
    return;
  }
  if (formState.confirm_password) {
    void formRef.value?.validateField("confirm_password").catch(() => undefined);
  }
  callback();
};

const validateConfirmPassword = (
  _rule: unknown,
  value: string,
  callback: (error?: Error) => void
) => {
  if (!value || !value.trim()) {
    callback(new Error(t("changePassword.confirmPasswordRequired")));
    return;
  }
  if (value !== formState.new_password) {
    callback(new Error(t("changePassword.passwordMismatch")));
    return;
  }
  callback();
};

const rules = computed<FormRules<ChangePasswordFormState>>(() => ({
  old_password: [
    {
      required: true,
      message: t("changePassword.oldPasswordRequired"),
      trigger: "blur",
    },
  ],
  new_password: [
    {
      required: true,
      validator: validateNewPassword,
      trigger: "blur",
    },
  ],
  confirm_password: [
    {
      required: true,
      validator: validateConfirmPassword,
      trigger: "blur",
    },
  ],
}));

/**
 * 直接刷新进入本页时 OV 身份尚未加载（守卫对门禁豁免路由不触发 /ov_user/me）：
 * 这里尽力补一次，用于还原「强制改密」告警与标题。失败不影响改密表单的可用性，
 * 错误提示由 HTTP 拦截器统一给出。
 */
onMounted(async () => {
  if (userStore.ovMeLoaded || !Auth.isLoggedIn()) return;
  try {
    await userStore.loadOvMe();
  } catch (error) {
    console.warn("[ChangePassword] 加载 OV 用户信息失败，按普通改密页继续:", error);
  }
});

async function handleSubmit(): Promise<void> {
  if (!formRef.value) return;
  const valid = await formRef.value.validate().catch(() => false);
  if (!valid) return;

  submitting.value = true;
  try {
    // 改密只走 OV 域端点（POST /ov_user/change-password），请求体不含确认密码
    const response = await OVUserAPI.changePassword({
      old_password: formState.old_password,
      new_password: formState.new_password,
    });
    // 后端成功后已清除 must_change_password，本地同步清除强制改密状态
    userStore.setMustChangePassword(false);
    formState.old_password = "";
    formState.new_password = "";
    formState.confirm_password = "";
    ElMessage.success(response?.data?.msg || t("changePassword.successMessage"));
    // 回登录页重新认证；停留在改密页时 redirectToLogin 不会携带 redirect 参数
    await redirectToLogin();
  } catch (error) {
    // 错误提示（如「原密码输入错误」）已由 HTTP 拦截器统一弹出，这里仅留痕
    console.error("[ChangePassword] 修改密码失败:", error);
  } finally {
    submitting.value = false;
  }
}

async function handleLogout(): Promise<void> {
  try {
    await userStore.logout({ navigate: false });
  } catch (error) {
    // 退出接口失败的提示由 HTTP 拦截器统一给出；本地会话状态已清理，仍回登录页
    console.error("[ChangePassword] 退出登录失败:", error);
  }
  // 不携带 redirect 回跳：避免重新登录后被送回改密页
  await router.replace({ name: "Login" });
}
</script>
