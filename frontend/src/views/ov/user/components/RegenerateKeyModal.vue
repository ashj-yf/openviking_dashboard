<!-- 重签密钥 / 补发密钥弹窗：照现网 RegenerateKeyModal.tsx 移植。
     待签发行（key_state=pending 或无 key）主按钮是「补发密钥」，走同一个重签接口；
     按钮均为默认样式（现网仅重签分支 danger——评审收尾 Minor-2 改回默认）。 -->
<template>
  <ElButton
    size="small"
    :type="pending ? undefined : 'danger'"
    data-testid="user-regenerate-key"
    @click="open = true"
  >
    {{ pending ? $t("ovUser.regenerate.provisionButton") : $t("ovUser.regenerate.button") }}
  </ElButton>
  <ElDialog
    v-model="open"
    :title="
      pending
        ? $t('ovUser.regenerate.titleProvision', { username: user.username })
        : $t('ovUser.regenerate.titleRegenerate', { username: user.username })
    "
    width="520px"
    destroy-on-close
    :close-on-click-modal="false"
    @closed="handleClosed"
  >
    <ElAlert
      type="warning"
      show-icon
      :closable="false"
      class="mb-4!"
      :title="$t('ovUser.regenerate.warning')"
    />
    <ElCollapse>
      <ElCollapseItem :title="$t('ovUser.regenerate.advancedLabel')" name="advanced">
        <ElFormItem>
          <template #label>{{ $t("ovUser.regenerate.seedLabel") }}</template>
          <ElInput
            v-model="seed"
            data-testid="regenerate-seed"
            maxlength="256"
            autocomplete="off"
          />
          <div class="ov-user-form-hint text-xs text-g-600">
            {{ $t("ovUser.regenerate.seedExtra") }}
          </div>
        </ElFormItem>
      </ElCollapseItem>
    </ElCollapse>
    <template #footer>
      <ElButton data-testid="regenerate-cancel" @click="open = false">
        {{ $t("ovUser.regenerate.cancelButton") }}
      </ElButton>
      <ElButton type="primary" data-testid="regenerate-ok" :loading="submitting" @click="handleOk">
        {{ $t("ovUser.regenerate.okButton") }}
      </ElButton>
    </template>
  </ElDialog>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import {
  ElAlert,
  ElButton,
  ElCollapse,
  ElCollapseItem,
  ElDialog,
  ElFormItem,
  ElInput,
  ElMessage,
} from "element-plus";
import { OVUserAPI, type OVUserListItem } from "@/api/ov/user";
import { extractUserApiError } from "../api-error";

defineOptions({ name: "RegenerateKeyModal" });

const props = defineProps<{ user: OVUserListItem }>();
const emit = defineEmits<{
  (e: "refresh"): void;
}>();

const { t } = useI18n();

const open = ref(false);
const seed = ref("");
const submitting = ref(false);

/** 待签发行：补发密钥文案与主按钮样式（现网口径） */
const pending = computed(() => props.user.key_state === "pending" || !props.user.has_key);

function handleClosed(): void {
  // 成功路径才会清空；取消后重开不得残留上次输入的 seed（现网口径）
  seed.value = "";
}

async function handleOk(): Promise<void> {
  if (submitting.value) return;
  submitting.value = true;
  try {
    await OVUserAPI.regenerateKey(props.user.id, seed.value || undefined);
    ElMessage.success({
      message: pending.value
        ? t("ovUser.regenerate.successProvision", { username: props.user.username })
        : t("ovUser.regenerate.successRegenerate", { username: props.user.username }),
    });
    open.value = false;
    emit("refresh");
  } catch (error) {
    ElMessage.error(extractUserApiError(error, t("ovUser.regenerate.failedFallback")).message);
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
