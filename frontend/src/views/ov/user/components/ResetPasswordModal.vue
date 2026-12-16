<!-- 重置密码弹窗：字段与校验规则照现网 ResetPasswordModal.tsx 移植。
     口令纪律：输入的口令只随请求体提交，不写日志、浏览器存储或 URL；全局提示一律关闭。 -->
<template>
  <ElButton size="small" data-testid="user-reset-password" @click="open = true">
    {{ $t("ovUser.reset.button") }}
  </ElButton>
  <ElDialog
    v-model="open"
    :title="$t('ovUser.reset.title', { username: user.username })"
    width="520px"
    destroy-on-close
    :close-on-click-modal="false"
    @closed="handleClosed"
  >
    <ElAlert
      v-if="topError"
      type="error"
      show-icon
      :closable="false"
      class="mb-4!"
      data-testid="reset-top-error"
      :title="topError"
    />
    <ElForm
      ref="formRef"
      :model="formState"
      :rules="rules"
      label-position="top"
      @submit.prevent="handleOk"
    >
      <ElFormItem :label="$t('ovUser.reset.newPasswordLabel')" prop="new_password">
        <ElInput
          v-model="formState.new_password"
          data-testid="reset-new-password"
          type="password"
          show-password
          autocomplete="new-password"
        />
      </ElFormItem>
      <ElFormItem>
        <ElCheckbox v-model="regenerate" data-testid="reset-regenerate">
          {{ $t("ovUser.reset.regenerateCheckbox") }}
        </ElCheckbox>
      </ElFormItem>
      <ElCollapse v-if="regenerate">
        <ElCollapseItem :title="$t('ovUser.reset.advancedLabel')" name="advanced">
          <ElFormItem prop="seed" :error="serverErrors.seed">
            <template #label>{{ $t("ovUser.reset.seedLabel") }}</template>
            <ElInput
              v-model="formState.seed"
              data-testid="reset-seed"
              maxlength="256"
              autocomplete="off"
            />
          </ElFormItem>
        </ElCollapseItem>
      </ElCollapse>
    </ElForm>
    <template #footer>
      <ElButton data-testid="reset-cancel" @click="open = false">
        {{ $t("ovUser.reset.cancelButton") }}
      </ElButton>
      <ElButton type="primary" data-testid="reset-ok" :loading="submitting" @click="handleOk">
        {{ $t("ovUser.reset.okButton") }}
      </ElButton>
    </template>
  </ElDialog>
</template>

<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import { useI18n } from "vue-i18n";
import {
  ElAlert,
  ElButton,
  ElCheckbox,
  ElCollapse,
  ElCollapseItem,
  ElDialog,
  ElForm,
  ElFormItem,
  ElInput,
  ElMessage,
} from "element-plus";
import type { FormInstance, FormRules } from "element-plus";
import { OVUserAPI, type OVUserListItem, type OVUserResetPasswordPayload } from "@/api/ov/user";
import { extractUserApiError } from "../api-error";

defineOptions({ name: "ResetPasswordModal" });

const props = defineProps<{ user: OVUserListItem }>();
const emit = defineEmits<{
  (e: "refresh"): void;
}>();

const { t } = useI18n();

const formRef = ref<FormInstance>();
const open = ref(false);
const regenerate = ref(false);
const submitting = ref(false);
const topError = ref("");

const formState = reactive({ new_password: "", seed: "" });
const serverErrors = reactive<Record<string, string>>({});

const rules = computed<FormRules<{ new_password: string; seed: string }>>(() => ({
  new_password: [
    { required: true, message: t("ovUser.reset.newPasswordRequired"), trigger: "blur" },
    { min: 8, max: 128, message: t("ovUser.reset.newPasswordLength"), trigger: "blur" },
  ],
}));

function handleClosed(): void {
  // 成功路径才会重置状态；取消/关闭后重开不得残留勾选联动与上次错误（现网口径）
  topError.value = "";
  regenerate.value = false;
  Object.keys(serverErrors).forEach((key) => delete serverErrors[key]);
  formState.new_password = "";
  formState.seed = "";
}

async function handleOk(): Promise<void> {
  if (!formRef.value || submitting.value) return;
  Object.keys(serverErrors).forEach((key) => delete serverErrors[key]);
  topError.value = "";
  const valid = await formRef.value.validate().catch(() => false);
  if (!valid) return;

  submitting.value = true;
  const payload: OVUserResetPasswordPayload = {
    new_password: formState.new_password,
    regenerate_key: regenerate.value,
    seed: regenerate.value ? formState.seed || null : null,
  };
  try {
    await OVUserAPI.resetPassword(props.user.id, payload);
    ElMessage.success({
      message: t("ovUser.reset.success", { username: props.user.username }),
    });
    open.value = false;
    emit("refresh");
  } catch (error) {
    topError.value = extractUserApiError(error, t("ovUser.reset.failedFallback")).message;
  } finally {
    submitting.value = false;
  }
}
</script>
