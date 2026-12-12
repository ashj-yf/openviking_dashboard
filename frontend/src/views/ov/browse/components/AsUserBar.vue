<!-- 代看视角切换条（现网 AsUserBar.tsx 逐语义移植；browse 四页复用，M14c 的资源/会话页同款接法）
     - admin/team_admin 可见；user 不渲染（自助看板无代看入口）；
     - admin 可选任意用户；team_admin 选项同为全量用户列表，越权由后端 403 兜底
       （BROWSE_FORBIDDEN 语义文案，页面错误位直接展示）；
     - 受控组件：value = 被看用户 id（null = 本人视角），change 交由页面写入查询状态，
       视角变化触发列表/详情/检索自动重查（页面无需手动失效）；
     - 代看激活时黄色警示：逐条审计（browse.impersonate 由后端写，前端不感知）。
     数据源：M13b 交付的 OVUserAPI.list()（enabled 随角色：user 角色不发请求）。 -->
<template>
  <div v-if="isManager" class="as-user-bar" data-testid="as-user-bar">
    <span class="view-label">{{ $t("ovBrowseCommon.viewLabel") }}</span>
    <ElSelect
      class="as-user-select"
      :model-value="value ?? undefined"
      :placeholder="$t('ovBrowseCommon.selfViewPlaceholder')"
      clearable
      :loading="loading"
      @change="handleChange"
    >
      <ElOption
        v-for="option in options"
        :key="option.value"
        :value="option.value"
        :label="option.label"
      />
      <template #empty>
        <div class="as-user-select-empty">{{ $t("ovBrowseCommon.noImpersonatableUsers") }}</div>
      </template>
    </ElSelect>
    <ElAlert
      v-if="value !== null"
      class="as-user-alert"
      type="warning"
      show-icon
      :closable="false"
      :title="$t('ovBrowseCommon.impersonateAlert', { userId: value })"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { ElAlert, ElOption, ElSelect } from "element-plus";
import { OVUserAPI, type OVUserListItem } from "@/api/ov/user";

defineOptions({ name: "OvAsUserBar" });

/** 当前登录者角色（页面从 useUserStore().ovMe.role 传入，保持组件无 store 依赖） */
interface AsUserView {
  role: string | undefined;
}

const props = defineProps<{
  /** 当前代看目标用户 id；null 表示本人视角。 */
  value: number | null;
  view: AsUserView;
}>();

const emit = defineEmits<{
  change: [id: number | null];
}>();

const { t } = useI18n();

const isManager = computed(() => props.view.role === "admin" || props.view.role === "team_admin");

const users = ref<OVUserListItem[]>([]);
const loading = ref(false);

onMounted(async () => {
  // enabled 随角色（现网 useQuery enabled 口径）：user 角色不发起用户列表请求
  if (!isManager.value) return;
  loading.value = true;
  try {
    const response = await OVUserAPI.list();
    users.value = response.data.data ?? [];
  } catch {
    // 与现网一致：用户列表失败仅表现为下拉空态（全局提示由拦截器统一处理）
    users.value = [];
  } finally {
    loading.value = false;
  }
});

/** 兼容历史会话快照缺 username 的防御分支；无 username 不参与下拉选项。 */
function userOptionLabel(user: OVUserListItem): string {
  const username = typeof user.username === "string" ? user.username : "";
  const ovUserId = typeof user.ov_user_id === "string" ? user.ov_user_id : "";
  return ovUserId ? `${username} (${ovUserId})` : username;
}

const options = computed(() =>
  users.value
    .filter((user) => typeof user.username === "string" && user.username)
    .map((user) => ({ value: user.id, label: userOptionLabel(user) }))
);

/** 选中回传 id；清空（clear）与非法值统一回传 null（退出代看）。 */
function handleChange(next: number | string | null | undefined) {
  emit("change", typeof next === "number" ? next : null);
}
</script>

<style scoped>
.as-user-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 16px;
}

.view-label {
  color: var(--el-text-color-secondary);
  font-size: 14px;
}

.as-user-select {
  min-width: 220px;
}

.as-user-select-empty {
  padding: 10px 0;
  text-align: center;
  color: var(--el-text-color-secondary);
  font-size: 14px;
}

.as-user-alert {
  flex: 1 1 240px;
}
</style>
