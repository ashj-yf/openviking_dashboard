<!-- 团队列表页（/tenants）：菜单行由后端 M9 下发；详情页 /tenants/:id 是隐藏静态路由（见 router/routes.ts） -->
<template>
  <div class="ov-tenant-list-page">
    <ElCard class="fa-card ov-tenant-card" shadow="never">
      <template #header>
        <div class="ov-tenant-toolbar">
          <h3 class="ov-tenant-title">{{ $t("ovTenant.list.title") }}</h3>
          <div class="ov-tenant-toolbar-actions">
            <ElInput
              v-model="draft"
              data-testid="tenant-search"
              :placeholder="$t('ovTenant.list.searchPlaceholder')"
              clearable
              class="ov-tenant-search"
            />
            <ElButton
              v-if="canCreate"
              type="primary"
              data-testid="tenant-create"
              @click="createOpen = true"
            >
              {{ $t("ovTenant.list.createButton") }}
            </ElButton>
          </div>
        </div>
      </template>

      <!-- 查询失败必须显式呈错，不能以空表假装成功；重试按钮复用同一查询。 -->
      <ElAlert v-if="loadError" type="error" show-icon :closable="false" class="mb-4!">
        <template #title>
          <span data-testid="tenant-load-error">{{ loadError }}</span>
        </template>
        <ElButton size="small" data-testid="tenant-retry" @click="loadList">
          {{ $t("ovTenant.list.retryButton") }}
        </ElButton>
      </ElAlert>

      <ElTable
        v-loading="loading"
        :data="rows"
        row-key="id"
        :empty-text="$t('ovTenant.list.emptyText')"
      >
        <ElTableColumn :label="$t('ovTenant.list.colAccountId')" min-width="140">
          <template #default="{ row }">
            <RouterLink class="ov-tenant-link" :to="`/tenants/${row.id}`">
              {{ row.account_id }}
            </RouterLink>
          </template>
        </ElTableColumn>
        <ElTableColumn :label="$t('ovTenant.list.colDisplayName')" min-width="140">
          <template #default="{ row }">{{ row.display_name ?? "—" }}</template>
        </ElTableColumn>
        <ElTableColumn prop="admin_user_id" :label="$t('ovTenant.list.colAdmin')" min-width="120" />
        <ElTableColumn prop="user_count" :label="$t('ovTenant.list.colUserCount')" width="90" />
        <ElTableColumn :label="$t('ovTenant.list.colCreatedAt')" width="170">
          <template #default="{ row }">{{ fmtDateTime(row.created_at) }}</template>
        </ElTableColumn>
        <ElTableColumn :label="$t('ovTenant.list.colActions')" width="200">
          <template #default="{ row }">
            <RouterLink :to="`/tenants/${row.id}`">
              <ElButton size="small">{{ $t("ovTenant.list.detailButton") }}</ElButton>
            </RouterLink>
            <ElButton
              v-if="canSync"
              size="small"
              :data-testid="`tenant-sync-${row.id}`"
              @click="syncTarget = row as OVTenantListItem"
            >
              {{ $t("ovTenant.list.syncButton") }}
            </ElButton>
            <ElButton
              v-if="canDelete"
              type="danger"
              link
              size="small"
              :data-testid="`tenant-delete-${row.id}`"
              @click="deleteTarget = row as OVTenantListItem"
            >
              {{ $t("ovTenant.list.deleteButton") }}
            </ElButton>
          </template>
        </ElTableColumn>
      </ElTable>
    </ElCard>

    <CreateTenantModal v-model="createOpen" @created="loadList" />
    <SyncReportModal :tenant="syncTarget" @close="syncTarget = null" />
    <DeleteTenantModal :tenant="deleteTarget" @close="deleteTarget = null" @deleted="loadList" />
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import {
  ElAlert,
  ElButton,
  ElCard,
  ElInput,
  ElTable,
  ElTableColumn,
} from "element-plus";
import OVTenantAPI, { type OVTenantListItem } from "@/api/ov/tenant";
import { checkPerm } from "@/utils/checkPerm";
import { fmtDateTime } from "@utils/ov/datetime";
import { extractTenantApiError } from "./api-error";
import CreateTenantModal from "./components/CreateTenantModal.vue";
import DeleteTenantModal from "./components/DeleteTenantModal.vue";
import SyncReportModal from "./components/SyncReportModal.vue";

defineOptions({ name: "OVTenantList" });

const { t } = useI18n();

// 按钮级权限点（对账表 §3.2 第 2/4/5 条）；页面本身由菜单 ov:tenant:query 把守
const canCreate = computed(() => checkPerm("ov:tenant:create"));
const canSync = computed(() => checkPerm("ov:tenant:sync"));
const canDelete = computed(() => checkPerm("ov:tenant:delete"));

const loading = ref(false);
const rows = ref<OVTenantListItem[]>([]);
const loadError = ref("");

const createOpen = ref(false);
const syncTarget = ref<OVTenantListItem | null>(null);
const deleteTarget = ref<OVTenantListItem | null>(null);

/** 搜索框草稿 → 300ms 防抖 → 查询参数 q（现网行为原样移植） */
const draft = ref("");
const q = ref("");
let debounceTimer: number | undefined = undefined;

watch(draft, (val) => {
  window.clearTimeout(debounceTimer);
  debounceTimer = window.setTimeout(() => {
    q.value = val.trim();
  }, 300);
});

watch(q, () => {
  void loadList();
});

onMounted(() => {
  void loadList();
});

onBeforeUnmount(() => {
  window.clearTimeout(debounceTimer);
});

async function loadList(): Promise<void> {
  loading.value = true;
  loadError.value = "";
  try {
    const response = await OVTenantAPI.list(q.value || undefined);
    rows.value = response.data.data ?? [];
  } catch (error) {
    // 查询失败：展示后端错误原文（HTTP 级错误经拦截器只剩 message，即后端 msg）
    loadError.value = extractTenantApiError(error, t("httpMsg.requestFailed")).message;
    rows.value = [];
  } finally {
    loading.value = false;
  }
}
</script>

<style scoped>
.ov-tenant-card {
  min-height: 100%;
}

.ov-tenant-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.ov-tenant-title {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
}

.ov-tenant-toolbar-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}

.ov-tenant-search {
  width: 280px;
}

.ov-tenant-link {
  color: var(--el-color-primary);
  text-decoration: none;
}
</style>
