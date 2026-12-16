<!-- 行内操作：照现网 UserActions.tsx 移植。
     权限点（checkPerm）控制按钮是否出现；行级规则（行数据 × 当前用户）控制禁用与隐藏：
     - 自己所在的行不出现角色选择、启停开关与销户按钮；
     - 团队管理员面对「团队管理员」目标的行（canManage=false）：所有操作控件禁用；
     - 「开通账号」（JIT 补全）只对未开通行出现，且仅平台管理员可见（.env 超管行排除）。 -->
<template>
  <div v-if="!canManage" class="ov-user-actions" data-testid="user-actions" data-ready="true">
    <ElTooltip :content="$t('ovUser.actions.teamAdminLockTooltip')" placement="top">
      <span class="ov-user-actions-locked">
        <ElButton
          v-if="user.auth_source !== 'ldap' && checkPerm('ov:user:reset_password')"
          size="small"
          disabled
        >
          {{ $t("ovUser.reset.button") }}
        </ElButton>
        <ElButton v-if="checkPerm('ov:user:regenerate_key')" size="small" disabled>
          {{ $t("ovUser.regenerate.button") }}
        </ElButton>
        <ElButton v-if="checkPerm('ov:user:query')" size="small" disabled>
          {{ $t("ovUser.sync.button") }}
        </ElButton>
      </span>
    </ElTooltip>
  </div>
  <div v-else class="ov-user-actions" data-testid="user-actions" data-ready="true">
    <ElButton
      v-if="isPlatformAdmin && isUnprovisioned && checkPerm('ov:user:provision')"
      size="small"
      type="primary"
      data-testid="user-provision"
      @click="provisionOpen = true"
    >
      {{ $t("ovUser.actions.provisionButton") }}
    </ElButton>
    <ElSelect
      v-if="isPlatformAdmin && !isSelf && checkPerm('ov:user:role')"
      :model-value="roleValue"
      size="small"
      class="ov-user-role-select"
      data-testid="user-role-select"
      @change="handleRoleChange"
    >
      <ElOption value="user" :label="$t('ovUser.list.roleUser')" />
      <ElOption value="team_admin" :label="$t('ovUser.list.roleTeamAdmin')" />
    </ElSelect>
    <ResetPasswordModal
      v-if="!isSelf && user.auth_source !== 'ldap' && checkPerm('ov:user:reset_password')"
      :user="user"
      @refresh="emit('refresh')"
    />
    <RegenerateKeyModal
      v-if="user.ov_user_id && checkPerm('ov:user:regenerate_key')"
      :user="user"
      @refresh="emit('refresh')"
    />
    <template v-if="!isSelf && checkPerm('ov:user:status')">
      <!-- 停用不可逆影响登录，走二次确认；Switch 受控且不接 change，仅作 Popconfirm 触发器（现网口径） -->
      <ElPopconfirm
        v-if="user.is_active"
        :title="$t('ovUser.actions.disableConfirmTitle', { username: user.username })"
        :confirm-button-text="$t('ovUser.actions.disableConfirmOk')"
        :cancel-button-text="$t('ovUser.actions.disableConfirmCancel')"
        width="260"
        @confirm="handleDisable"
      >
        <template #reference>
          <ElSwitch
            :model-value="true"
            inline-prompt
            :active-text="$t('ovUser.actions.switchOn')"
            :inactive-text="$t('ovUser.actions.switchOff')"
            data-testid="user-status-switch"
          />
        </template>
      </ElPopconfirm>
      <!-- 从停用态恢复无破坏性，直接发送 enable（用例契约：启用直接发送 enable） -->
      <ElSwitch
        v-else
        :model-value="false"
        inline-prompt
        :active-text="$t('ovUser.actions.switchOn')"
        :inactive-text="$t('ovUser.actions.switchOff')"
        data-testid="user-status-switch"
        @change="handleEnable"
      />
    </template>
    <UserSyncModal v-if="user.ov_user_id && checkPerm('ov:user:query')" :user="user" />
    <DeleteUserModal
      v-if="!isSelf && checkPerm('ov:user:delete')"
      :user="user"
      @refresh="emit('refresh')"
    />
    <ProvisionJitModal
      v-if="isPlatformAdmin && isUnprovisioned"
      v-model="provisionOpen"
      :user="user"
      @provisioned="emit('refresh')"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import {
  ElButton,
  ElOption,
  ElPopconfirm,
  ElSelect,
  ElSwitch,
  ElTooltip,
  ElMessage,
} from "element-plus";
import { OVUserAPI, type OVUserListItem, type OVUserRoleValue } from "@/api/ov/user";
import { checkPerm } from "@/utils/checkPerm";
import { useUserStore } from "@stores";
import { extractUserApiError } from "../api-error";
import ProvisionJitModal from "./ProvisionJitModal.vue";
import ResetPasswordModal from "./ResetPasswordModal.vue";
import RegenerateKeyModal from "./RegenerateKeyModal.vue";
import DeleteUserModal from "./DeleteUserModal.vue";
import UserSyncModal from "./UserSyncModal.vue";

defineOptions({ name: "OVUserActions" });

const props = defineProps<{ user: OVUserListItem }>();
const emit = defineEmits<{
  /** 任一操作成功（或角色变更失败后）由父页面刷新列表，对齐现网 invalidateQueries(["users"]) */
  (e: "refresh"): void;
}>();

const { t } = useI18n();
const userStore = useUserStore();

const me = computed(() => userStore.ovMe);
const isSelf = computed(() => me.value?.id === props.user.id);
const isPlatformAdmin = computed(() => me.value?.role === "admin");
const targetIsTeamAdmin = computed(() => props.user.role === "team_admin");
// 未开通行：无团队归属且非 env 超管（两段式预建账号，D6 后 LDAP JIT 建档同构），
// 仅平台 admin 可为其开通（后端 403/409 兜底）。
const isUnprovisioned = computed(() => props.user.tenant_id == null && !props.user.is_env_admin);
const canManage = computed(
  () =>
    isPlatformAdmin.value ||
    (me.value?.role === "team_admin" &&
      me.value?.tenant_id === props.user.tenant_id &&
      !targetIsTeamAdmin.value)
);

const roleValue = computed<OVUserRoleValue>(() =>
  props.user.role === "team_admin" ? "team_admin" : "user"
);

const provisionOpen = ref(false);

async function handleRoleChange(role: OVUserRoleValue): Promise<void> {
  try {
    await OVUserAPI.setRole(props.user.id, role);
    emit("refresh");
  } catch (error) {
    // 409（最后一位团队管理员不可降级等）展示后端文案，并刷新行（现网口径）
    ElMessage.error(extractUserApiError(error, t("ovUser.actions.roleChangeFailed")).message);
    emit("refresh");
  }
}

async function handleDisable(): Promise<void> {
  try {
    await OVUserAPI.disable(props.user.id);
    emit("refresh");
  } catch (error) {
    ElMessage.error(extractUserApiError(error, t("ovUser.actions.statusChangeFailed")).message);
  }
}

async function handleEnable(): Promise<void> {
  try {
    await OVUserAPI.enable(props.user.id);
    emit("refresh");
  } catch (error) {
    ElMessage.error(extractUserApiError(error, t("ovUser.actions.statusChangeFailed")).message);
  }
}
</script>

<style scoped>
.ov-user-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}

.ov-user-role-select {
  width: 110px;
}
</style>
