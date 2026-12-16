<!-- 绑定校准弹窗：照现网 UserSyncModal.tsx 移植——点「校准」发起只读同步，成功后弹窗展示
     一致性与 OV 侧是否存在；无 footer（对齐现网 footer={null}，仅右上角关闭）。 -->
<template>
  <ElButton size="small" :loading="submitting" data-testid="user-sync" @click="handleSync">
    {{ $t("ovUser.sync.button") }}
  </ElButton>
  <ElDialog
    v-model="open"
    :title="$t('ovUser.sync.title', { username: user.username })"
    width="520px"
    @closed="report = null"
  >
    <ElDescriptions v-if="report" :column="1" border size="small">
      <ElDescriptionsItem :label="$t('ovUser.sync.ovExistsLabel')">
        {{ report.ov_exists ? $t("ovUser.sync.yes") : $t("ovUser.sync.no") }}
      </ElDescriptionsItem>
      <ElDescriptionsItem :label="$t('ovUser.sync.consistencyLabel')">
        <ElTag v-if="report.consistent" type="success">{{ $t("ovUser.sync.consistentTag") }}</ElTag>
        <ElTag v-else type="danger">{{ $t("ovUser.sync.inconsistentTag") }}</ElTag>
      </ElDescriptionsItem>
      <ElDescriptionsItem :label="$t('ovUser.sync.localRoleLabel')">
        {{ report.local_ov_role ?? "—" }}
      </ElDescriptionsItem>
      <ElDescriptionsItem :label="$t('ovUser.sync.ovRoleLabel')">
        {{ report.ov_role ?? "—" }}
      </ElDescriptionsItem>
    </ElDescriptions>
  </ElDialog>
</template>

<script setup lang="ts">
import { ref } from "vue";
import { useI18n } from "vue-i18n";
import {
  ElButton,
  ElDescriptions,
  ElDescriptionsItem,
  ElDialog,
  ElMessage,
  ElTag,
} from "element-plus";
import { OVUserAPI, type OVUserListItem, type OVUserSyncReport } from "@/api/ov/user";
import { extractUserApiError } from "../api-error";

defineOptions({ name: "UserSyncModal" });

const props = defineProps<{ user: OVUserListItem }>();

const { t } = useI18n();

const open = ref(false);
const submitting = ref(false);
const report = ref<OVUserSyncReport | null>(null);

async function handleSync(): Promise<void> {
  if (submitting.value) return;
  submitting.value = true;
  try {
    const response = await OVUserAPI.sync(props.user.id);
    report.value = response.data.data ?? null;
    open.value = true;
  } catch (error) {
    ElMessage.error(extractUserApiError(error, t("ovUser.sync.failedFallback")).message);
  } finally {
    submitting.value = false;
  }
}
</script>
