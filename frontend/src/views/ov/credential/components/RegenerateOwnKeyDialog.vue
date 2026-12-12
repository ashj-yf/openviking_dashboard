<!-- 自助重签弹窗（现网 RegenerateOwnKeyModal 移植）：强提示 + 可选 Seed（高级选项折叠） -->
<template>
  <ElDialog
    v-model="open"
    :title="
      pending ? $t('ovCredential.regeneratePendingTitle') : $t('ovCredential.regenerateTitle')
    "
    width="520px"
    destroy-on-close
    :close-on-click-modal="false"
    @update:model-value="
      (value: boolean) => {
        if (!value) seed = '';
      }
    "
  >
    <ElAlert
      type="warning"
      show-icon
      :closable="false"
      class="mb-4!"
      :title="$t('ovCredential.regenerateAlert')"
    />

    <ElCollapse>
      <ElCollapseItem :title="$t('ovCredential.advancedOptions')" name="advanced">
        <ElForm label-position="top">
          <ElFormItem :label="$t('ovCredential.seedLabel')">
            <ElInput
              v-model="seed"
              maxlength="256"
              autocomplete="off"
              data-testid="regenerate-seed"
            />
            <div class="w-full pt-1 text-xs text-(--el-text-color-secondary)">
              {{ $t("ovCredential.seedExtra") }}
            </div>
          </ElFormItem>
        </ElForm>
      </ElCollapseItem>
    </ElCollapse>

    <template #footer>
      <ElButton @click="handleCancel">{{ $t("ovCredential.regenerateCancel") }}</ElButton>
      <ElButton type="primary" :loading="loading" @click="handleConfirm">
        {{ $t("ovCredential.regenerateConfirm") }}
      </ElButton>
    </template>
  </ElDialog>
</template>

<script setup lang="ts">
import { ref } from "vue";
import {
  ElAlert,
  ElButton,
  ElCollapse,
  ElCollapseItem,
  ElDialog,
  ElForm,
  ElFormItem,
  ElInput,
} from "element-plus";

defineProps<{
  /** 无留存 key 时标题为「补发我的 key」（现网口径） */
  pending: boolean;
  /** 重签请求进行中（确认按钮 loading；失败时弹窗保持打开） */
  loading: boolean;
}>();

const emit = defineEmits<{
  /** 确认重签：携带当前 seed（可为空串，由页面转换为空 seed 提交） */
  (e: "confirm", seed: string): void;
}>();

const open = defineModel<boolean>({ required: true });

const seed = ref("");

function handleCancel(): void {
  // 取消后重开不得残留上次输入的 seed，否则隐形确定性重签（现网 RegenerateOwnKeyModal 口径）
  seed.value = "";
  open.value = false;
}

function handleConfirm(): void {
  emit("confirm", seed.value);
}
</script>
