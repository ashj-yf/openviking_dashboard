<!-- 销户弹窗：照现网 DeleteUserModal.tsx 移植——警示不可恢复、勾选「我已知晓上述后果」后才允许确认。 -->
<template>
  <ElButton size="small" type="danger" data-testid="user-delete" @click="open = true">
    {{ $t("ovUser.del.button") }}
  </ElButton>
  <ElDialog
    v-model="open"
    :title="$t('ovUser.del.title', { username: user.username })"
    width="520px"
    :close-on-click-modal="false"
    @closed="handleClosed"
  >
    <div class="ov-user-delete-body">
      <ElAlert
        type="error"
        show-icon
        :closable="false"
        :title="$t('ovUser.del.warning')"
      />
      <ElCheckbox v-model="acknowledged" data-testid="delete-acknowledge">
        {{ $t("ovUser.del.acknowledge") }}
      </ElCheckbox>
    </div>
    <template #footer>
      <ElButton data-testid="delete-cancel" @click="open = false">
        {{ $t("ovUser.del.cancelButton") }}
      </ElButton>
      <ElButton
        type="danger"
        data-testid="delete-ok"
        :disabled="!acknowledged"
        :loading="submitting"
        @click="handleOk"
      >
        {{ $t("ovUser.del.okButton") }}
      </ElButton>
    </template>
  </ElDialog>
</template>

<script setup lang="ts">
import { ref } from "vue";
import { useI18n } from "vue-i18n";
import { ElAlert, ElButton, ElCheckbox, ElDialog, ElMessage } from "element-plus";
import { OVUserAPI, type OVUserListItem } from "@/api/ov/user";
import { extractUserApiError } from "../api-error";

defineOptions({ name: "DeleteUserModal" });

const props = defineProps<{ user: OVUserListItem }>();
const emit = defineEmits<{
  (e: "refresh"): void;
}>();

const { t } = useI18n();

const open = ref(false);
const acknowledged = ref(false);
const submitting = ref(false);

function handleClosed(): void {
  acknowledged.value = false;
}

async function handleOk(): Promise<void> {
  if (submitting.value) return;
  submitting.value = true;
  try {
    await OVUserAPI.remove(props.user.id);
    ElMessage.success({
      message: t("ovUser.del.success", { username: props.user.username }),
    });
    open.value = false;
    emit("refresh");
  } catch (error) {
    // 409（账户初始管理员不可删除等）提示且弹窗保留、行不刷新移除（现网口径）
    ElMessage.error(extractUserApiError(error, t("ovUser.del.failedFallback")).message);
  } finally {
    submitting.value = false;
  }
}
</script>

<style scoped>
.ov-user-delete-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
</style>
