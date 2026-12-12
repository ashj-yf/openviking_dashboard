<!-- 本地审计分区：草稿筛选 + 显式查询提交；受控分页由服务端响应驱动（现网 LocalAuditSection 移植） -->
<template>
  <div>
    <ElCard shadow="never" class="mb-4!">
      <div class="flex flex-wrap items-center gap-3">
        <ElSelect
          :model-value="draftAction"
          clearable
          class="w-[140px]!"
          :aria-label="$t('ovAudit.colAction')"
          @update:model-value="(value?: string) => (draftAction = value ?? '')"
        >
          <ElOption
            v-for="option in actionOptions"
            :key="option.value"
            :label="option.label"
            :value="option.value"
          />
        </ElSelect>
        <ElInput
          v-model="draftActor"
          clearable
          class="w-[180px]!"
          :placeholder="$t('ovAudit.actorPlaceholder')"
        />
        <ElDatePicker
          v-model="draftRange"
          type="datetimerange"
          :aria-label="$t('ovAudit.colTime')"
        />
        <ElButton type="primary" @click="applyFilters">{{ $t("ovAudit.query") }}</ElButton>
        <ElButton @click="resetFilters">{{ $t("ovAudit.reset") }}</ElButton>
      </div>
    </ElCard>

    <!-- 查询失败必须显式呈错，不能以空表假装成功；列表级错误用页面内告警条（现网口径，不用 message） -->
    <ElAlert v-if="errorMsg" type="error" show-icon :closable="false" class="mb-4!">
      <template #title>
        <span>{{ errorMsg }}</span>
      </template>
      <ElButton size="small" type="danger" @click="load">{{ $t("ovAudit.retry") }}</ElButton>
    </ElAlert>

    <ElCard shadow="never">
      <ElTable v-loading="loading" :data="rows" row-key="id">
        <ElTableColumn :label="$t('ovAudit.colTime')" width="170">
          <template #default="{ row }">
            {{ fmtDateTime(row.created_at) }}
          </template>
        </ElTableColumn>
        <ElTableColumn prop="actor_name" :label="$t('ovAudit.colActor')" />
        <ElTableColumn :label="$t('ovAudit.colAction')">
          <template #default="{ row }">
            <ElTag>{{ row.action }}</ElTag>
          </template>
        </ElTableColumn>
        <ElTableColumn :label="$t('ovAudit.colTarget')">
          <template #default="{ row }">
            {{ targetText(row as OVAuditLog) }}
          </template>
        </ElTableColumn>
        <ElTableColumn :label="$t('ovAudit.colIp')">
          <template #default="{ row }">
            {{ (row as OVAuditLog).ip ?? "—" }}
          </template>
        </ElTableColumn>
        <ElTableColumn :label="$t('ovAudit.colActions')" width="90">
          <template #default="{ row }">
            <ElButton size="small" @click="current = row as OVAuditLog">
              {{ $t("ovAudit.detail") }}
            </ElButton>
          </template>
        </ElTableColumn>
      </ElTable>

      <!-- 受控分页：current / pageSize / total 完全由服务端响应驱动，
           翻页写回 filters 并触发重查（现网首个受控分页的口径） -->
      <ElPagination
        class="mt-4 justify-end"
        :current-page="paginationCurrent"
        :page-size="paginationSize"
        :total="paginationTotal"
        :page-sizes="[10, 20, 50, 100]"
        layout="total, sizes, prev, pager, next, jumper"
        @current-change="handlePageChange"
        @size-change="handleSizeChange"
      />
    </ElCard>

    <ElDrawer v-model="detailVisible" :title="detailTitle" size="560" :close-on-click-modal="false">
      <template v-if="current">
        <ElDescriptions :column="1" size="small" border>
          <ElDescriptionsItem :label="$t('ovAudit.colActor')">
            {{ current.actor_name }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="$t('ovAudit.colAction')">
            {{ current.action }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="$t('ovAudit.colTarget')">
            {{ targetText(current) }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="$t('ovAudit.colIp')">
            {{ current.ip ?? "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="$t('ovAudit.colTime')">
            {{ fmtDateTime(current.created_at) }}
          </ElDescriptionsItem>
        </ElDescriptions>

        <h5 class="mb-2 mt-4 text-base font-medium">detail</h5>
        <pre v-if="current.detail" class="json-pre">{{ formatJson(current.detail) }}</pre>
        <span v-else class="text-(--el-text-color-secondary)">{{ $t("ovAudit.noDetail") }}</span>
      </template>
    </ElDrawer>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import {
  ElAlert,
  ElButton,
  ElCard,
  ElDatePicker,
  ElDescriptions,
  ElDescriptionsItem,
  ElDrawer,
  ElInput,
  ElOption,
  ElPagination,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElTag,
} from "element-plus";
import { vLoading as ElLoadingDirective } from "element-plus/es/components/loading/index";
// v-loading 指令样式：unplugin-element-plus 不映射深路径导入，此处显式引入
import "element-plus/es/components/loading/style/css";
import { OVAuditAPI, type OVAuditLog, type OVAuditLogPage } from "@/api/ov/audit";
import { fmtDateTime } from "@utils/ov/datetime";
import { extractErrorMessage } from "../audit-error";

const vLoading = ElLoadingDirective;

const { t } = useI18n();

/** 本地审计筛选：草稿（draft*）+ 显式提交（filters）；时间区间以 ISO 8601 UTC 串提交 */
interface LocalAuditFilters {
  action: string | null;
  actor: string | null;
  start: string | null;
  end: string | null;
  page: number;
  pageSize: number;
}

const INITIAL_FILTERS: LocalAuditFilters = {
  action: null,
  actor: null,
  start: null,
  end: null,
  page: 1,
  pageSize: 20,
};

/** action 域筛选项：后端按前缀匹配（audit_service.list_logs startswith），空串表示全部 */
const actionOptions = computed(() => [
  { value: "", label: t("ovAudit.actionAll") },
  { value: "auth.", label: "auth." },
  { value: "tenant.", label: "tenant." },
  { value: "user.", label: "user." },
  { value: "key.", label: "key." },
  { value: "ldap.", label: "ldap." },
  // BRW 批次新增：代看审计（browse.impersonate）
  { value: "browse.", label: "browse." },
]);

const filters = ref<LocalAuditFilters>({ ...INITIAL_FILTERS });
const draftAction = ref("");
const draftActor = ref("");
const draftRange = ref<[Date, Date] | null>(null);
const current = ref<OVAuditLog | null>(null);

const pageData = ref<OVAuditLogPage | null>(null);
const loading = ref(false);
const errorMsg = ref<string | null>(null);

const rows = computed(() => pageData.value?.items ?? []);
const paginationCurrent = computed(() => pageData.value?.page ?? filters.value.page);
const paginationSize = computed(() => pageData.value?.page_size ?? filters.value.pageSize);
const paginationTotal = computed(() => pageData.value?.total ?? 0);

const detailVisible = computed({
  get: () => current.value !== null,
  set: (value: boolean) => {
    if (!value) current.value = null;
  },
});

const detailTitle = computed(() =>
  current.value ? `${t("ovAudit.detailTitle")} #${current.value.id}` : t("ovAudit.detailTitle")
);

function targetText(record: OVAuditLog): string {
  return [record.target_type, record.target_id].filter(Boolean).join(":") || "—";
}

function formatJson(value: unknown): string {
  return JSON.stringify(value, null, 2);
}

async function load(): Promise<void> {
  loading.value = true;
  errorMsg.value = null;
  try {
    const response = await OVAuditAPI.listLogs({
      action: filters.value.action || undefined,
      actor: filters.value.actor || undefined,
      start: filters.value.start || undefined,
      end: filters.value.end || undefined,
      page: filters.value.page,
      page_size: filters.value.pageSize,
    });
    pageData.value = response.data.data;
  } catch (error) {
    errorMsg.value = extractErrorMessage(error);
    pageData.value = null;
  } finally {
    loading.value = false;
  }
}

function applyFilters(): void {
  const [start, end] = draftRange.value ?? [];
  filters.value = {
    action: draftAction.value === "" ? null : draftAction.value,
    actor: draftActor.value.trim() || null,
    start: start ? start.toISOString() : null,
    end: end ? end.toISOString() : null,
    page: 1,
    pageSize: filters.value.pageSize,
  };
  void load();
}

function resetFilters(): void {
  draftAction.value = "";
  draftActor.value = "";
  draftRange.value = null;
  filters.value = { ...INITIAL_FILTERS, pageSize: filters.value.pageSize };
  void load();
}

function handlePageChange(page: number): void {
  filters.value = { ...filters.value, page };
  void load();
}

function handleSizeChange(size: number): void {
  filters.value = { ...filters.value, pageSize: size };
  void load();
}

onMounted(() => {
  void load();
});
</script>

<style lang="scss" scoped>
.json-pre {
  margin: 0;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
  background: var(--el-fill-color-lighter);
  padding: 12px;
  overflow: auto;
}
</style>
