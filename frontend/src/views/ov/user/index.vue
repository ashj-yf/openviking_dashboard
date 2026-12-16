<!-- OV 用户列表页（/users）：菜单行由后端 M9 下发，不写静态路由。
     行为照现网 UserListPage.tsx 移植：列渲染、按团队与关键字筛选（300ms 防抖）、
     URL tenant_id 预置（从团队详情页跳入）、查询失败就地呈错并重试、开通弹窗。
     D6：无 LDAP 模式，本地模式下开通入口常显。 -->
<template>
  <div class="ov-user-list-page">
    <ElCard class="fa-card ov-user-card" shadow="never">
      <template #header>
        <div class="ov-user-toolbar">
          <h3 class="ov-user-title">{{ $t("ovUser.list.title") }}</h3>
          <div class="ov-user-toolbar-actions">
            <ElSelect
              v-if="isAdmin"
              :model-value="tenantFilter ?? undefined"
              data-testid="user-tenant-filter"
              :placeholder="$t('ovUser.list.teamFilterPlaceholder')"
              class="ov-user-tenant-filter"
              clearable
              @change="handleTenantChange"
            >
              <ElOption
                v-for="tenant in tenants"
                :key="tenant.id"
                :value="tenant.id"
                :label="tenant.account_id"
              />
            </ElSelect>
            <ElInput
              v-model="keywordDraft"
              data-testid="user-search"
              :placeholder="$t('ovUser.list.searchPlaceholder')"
              clearable
              class="ov-user-search"
            />
            <ElButton
              v-if="checkPerm('ov:user:create')"
              type="primary"
              data-testid="user-create"
              @click="provisionOpen = true"
            >
              {{ $t("ovUser.list.createButton") }}
            </ElButton>
          </div>
        </div>
      </template>

      <!-- 查询失败必须显式呈错，不能以空表假装成功；重试按钮复用同一查询（现网口径）。 -->
      <ElAlert v-if="loadError" type="error" show-icon :closable="false" class="mb-4!">
        <template #title>
          <span data-testid="user-load-error">{{ loadError }}</span>
        </template>
        <ElButton size="small" type="danger" data-testid="user-retry" @click="loadList">
          {{ $t("ovUser.list.retryButton") }}
        </ElButton>
      </ElAlert>

      <ElTable
        v-loading="loading"
        :data="rows"
        row-key="id"
        :empty-text="$t('ovUser.list.emptyText')"
      >
        <ElTableColumn prop="username" :label="$t('ovUser.list.colUsername')" min-width="120" />
        <ElTableColumn v-if="isAdmin" :label="$t('ovUser.list.colTeam')" min-width="110">
          <template #default="{ row }">{{ (row as OVUserListItem).account_id ?? "—" }}</template>
        </ElTableColumn>
        <ElTableColumn :label="$t('ovUser.list.colOvUserId')" min-width="120">
          <template #default="{ row }">{{ (row as OVUserListItem).ov_user_id ?? "—" }}</template>
        </ElTableColumn>
        <ElTableColumn :label="$t('ovUser.list.colOvRole')" min-width="110">
          <template #default="{ row }">{{
            formatOvRole((row as OVUserListItem).ov_role)
          }}</template>
        </ElTableColumn>
        <ElTableColumn :label="$t('ovUser.list.colKey')" width="90">
          <template #default="{ row }">
            <ElTag
              v-if="
                (row as OVUserListItem).key_state === 'pending' || !(row as OVUserListItem).has_key
              "
              type="warning"
              size="small"
            >
              {{ $t("ovUser.list.keyPending") }}
            </ElTag>
            <ElTag v-else type="success" size="small">
              {{ $t("ovUser.list.keyHosted") }}
            </ElTag>
          </template>
        </ElTableColumn>
        <ElTableColumn :label="$t('ovUser.list.colStatus')" width="90">
          <template #default="{ row }">
            <!-- 未开通行（无团队归属且非 env 超管）：专用 Tag 标识，待 admin 开通（现网口径） -->
            <ElTag
              v-if="
                (row as OVUserListItem).tenant_id == null && !(row as OVUserListItem).is_env_admin
              "
              type="warning"
              size="small"
            >
              {{ $t("ovUser.list.statusUnprovisioned") }}
            </ElTag>
            <ElTag v-else-if="(row as OVUserListItem).is_active" size="small">
              {{ $t("ovUser.list.statusEnabled") }}
            </ElTag>
            <ElTag v-else type="info" size="small">
              {{ $t("ovUser.list.statusDisabled") }}
            </ElTag>
          </template>
        </ElTableColumn>
        <ElTableColumn :label="$t('ovUser.list.colLastLogin')" width="170">
          <template #default="{ row }">
            {{ fmtDateTime((row as OVUserListItem).last_login_at) }}
          </template>
        </ElTableColumn>
        <ElTableColumn :label="$t('ovUser.list.colActions')" width="360">
          <template #default="{ row }">
            <UserActions :user="row as OVUserListItem" @refresh="loadList" />
          </template>
        </ElTableColumn>
      </ElTable>
    </ElCard>

    <ProvisionUserModal v-model="provisionOpen" @created="loadList" />
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute, useRouter } from "vue-router";
import {
  ElAlert,
  ElButton,
  ElCard,
  ElInput,
  ElOption,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElTag,
} from "element-plus";
import OVTenantAPI, { type OVTenantListItem } from "@/api/ov/tenant";
import OVUserAPI, { type OVUserListItem } from "@/api/ov/user";
import { checkPerm } from "@/utils/checkPerm";
import { useUserStore } from "@stores";
import { fmtDateTime } from "@utils/ov/datetime";
import { extractUserApiError } from "./api-error";
import ProvisionUserModal from "./components/ProvisionUserModal.vue";
import UserActions from "./components/UserActions.vue";

defineOptions({ name: "OVUserList" });

const { t } = useI18n();
const route = useRoute();
const router = useRouter();
const userStore = useUserStore();

const me = computed(() => userStore.ovMe);
const isAdmin = computed(() => me.value?.role === "admin");

const loading = ref(false);
const rows = ref<OVUserListItem[]>([]);
const loadError = ref("");

const provisionOpen = ref(false);
const tenants = ref<OVTenantListItem[]>([]);

/** 关键字草稿 → 300ms 防抖 → 查询参数 keyword（现网行为原样移植） */
const keywordDraft = ref("");
const keyword = ref("");
let debounceTimer: number | undefined = undefined;

watch(keywordDraft, (val) => {
  window.clearTimeout(debounceTimer);
  debounceTimer = window.setTimeout(() => {
    keyword.value = val.trim();
  }, 300);
});

/** 团队筛选以 URL 为唯一来源：从团队详情页跳入时（/users?tenant_id=<id>）按 URL 预置（现网口径） */
const tenantFilter = computed<number | null>(() => {
  if (!isAdmin.value) return null;
  const raw = route.query.tenant_id;
  if (typeof raw !== "string" || raw === "") return null;
  const parsed = Number(raw);
  return Number.isFinite(parsed) ? parsed : null;
});

watch(tenantFilter, () => {
  void loadList();
});

watch(keyword, () => {
  void loadList();
});

onMounted(() => {
  void loadList();
  if (isAdmin.value) {
    void loadTenants();
  }
});

onBeforeUnmount(() => {
  window.clearTimeout(debounceTimer);
});

async function loadList(): Promise<void> {
  loading.value = true;
  loadError.value = "";
  try {
    // tenant_id 仅平台管理员随请求携带（team_admin 由后端按会话身份强制本团队）
    const response = await OVUserAPI.list({
      tenant_id: isAdmin.value ? tenantFilter.value : null,
      keyword: keyword.value || null,
    });
    rows.value = response.data.data ?? [];
  } catch (error) {
    // 查询失败：展示后端错误原文（HTTP 级错误经拦截器只剩 message，即后端 msg）
    loadError.value = extractUserApiError(error, t("httpMsg.requestFailed")).message;
    rows.value = [];
  } finally {
    loading.value = false;
  }
}

async function loadTenants(): Promise<void> {
  try {
    const response = await OVTenantAPI.list();
    tenants.value = response.data.data ?? [];
  } catch {
    // 团队筛选下拉加载失败不阻塞列表（现网 useQuery 同口径：选项为空可继续用关键字筛选）
    tenants.value = [];
  }
}

function handleTenantChange(value: number | undefined): void {
  const query = { ...route.query };
  if (value != null) {
    query.tenant_id = String(value);
  } else {
    delete query.tenant_id;
  }
  void router.replace({ query });
}

/** OV 角色：admin → 团队管理员；user → 普通用户；其余（含未开通 null）→ —（现网口径） */
// ov_role 契约可缺省（M15b 生成类型为 string | null | undefined），缺省与 null 同走「—」占位（运行时零变化）
function formatOvRole(ovRole: string | null | undefined): string {
  if (ovRole === "admin") return t("ovUser.list.roleTeamAdmin");
  if (ovRole === "user") return t("ovUser.list.roleUser");
  return "—";
}
</script>

<style scoped>
.ov-user-card {
  min-height: 100%;
}

.ov-user-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.ov-user-title {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
}

.ov-user-toolbar-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}

.ov-user-tenant-filter {
  width: 180px;
}

.ov-user-search {
  width: 240px;
}
</style>
