<!-- Skills 页（/browse/skills）：OV 技能列表 + 详情 Drawer（现网 SkillsPage.tsx 逐语义移植）
     OV 响应字段未真机固化：列取值逐字段容错（name||title 回退，缺失列显 —），
     未知字段不做类型锁死；SKILL.md 内容按纯文本 <pre> 预渲染，不引入 markdown 依赖。
     代看视角：AsUserBar 切换 → 列表与详情随 as_user_id 重查（key 口径与现网 query key 一致）。 -->
<template>
  <div class="ov-browse-skills-page p-4">
    <h3 class="m-0 mb-4 text-lg font-semibold text-(--el-text-color-primary)">
      {{ $t("ovBrowseSkills.title") }}
    </h3>

    <AsUserBar :value="asUserId" :view="{ role: userStore.ovMe?.role }" @change="handleViewChange" />

    <!-- 列表失败：显式呈错 + 重试，而非空表假成功（现网口径） -->
    <ElAlert
      v-if="listError"
      data-testid="skills-load-error"
      type="error"
      show-icon
      :closable="false"
      class="mb-4!"
    >
      <template #title>
        <span>{{ listError }}</span>
      </template>
      <ElButton size="small" type="danger" @click="loadSkills">
        {{ $t("ovBrowseCommon.retry") }}
      </ElButton>
    </ElAlert>

    <ElTable v-loading="listLoading" :data="skills" class="skills-table">
      <ElTableColumn :label="$t('ovBrowseSkills.colName')" min-width="160">
        <template #default="{ row }">{{ skillName(row) }}</template>
      </ElTableColumn>
      <ElTableColumn :label="$t('ovBrowseSkills.colDescription')" min-width="220">
        <template #default="{ row }">{{ skillDescription(row) }}</template>
      </ElTableColumn>
      <ElTableColumn :label="$t('ovBrowseSkills.colUpdatedAt')" min-width="140">
        <template #default="{ row }">{{ skillUpdatedAt(row) }}</template>
      </ElTableColumn>
      <ElTableColumn :label="$t('ovBrowseSkills.colActions')" width="90">
        <template #default="{ row }">
          <!-- F7（现网 B2 评审）：name 缺失即无法定位技能详情端点（title 不是资源名），
               不给可点击入口，避免必然 404 与空详情 -->
          <ElButton
            size="small"
            :disabled="requestNameOf(row) === null"
            :title="requestNameOf(row) === null ? $t('ovBrowseSkills.missingNameHint') : undefined"
            @click="openDetail(requestNameOf(row))"
          >
            {{ $t("ovBrowseSkills.detailAction") }}
          </ElButton>
        </template>
      </ElTableColumn>
    </ElTable>

    <ElDrawer
      v-model="drawerOpen"
      :title="drawerTitle"
      size="560"
      destroy-on-close
      class="skills-detail-drawer"
    >
      <div v-loading="detailLoading" class="detail-body">
        <template v-if="detailError">
          <ElAlert type="error" show-icon :closable="false">
            <template #title>
              <span>{{ detailError }}</span>
            </template>
            <ElButton size="small" type="danger" @click="loadDetail">
              {{ $t("ovBrowseCommon.retry") }}
            </ElButton>
          </ElAlert>
        </template>
        <template v-else-if="detail">
          <p v-if="skillDescription(detail) !== '—'" class="detail-description">
            {{ skillDescription(detail) }}
          </p>
          <pre v-if="skillContent(detail) !== null" class="skill-content">{{ skillContent(detail) }}</pre>
          <span v-else class="no-content">{{ $t("ovBrowseSkills.noContent") }}</span>
        </template>
      </div>
    </ElDrawer>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { ElAlert, ElButton, ElDrawer, ElTable, ElTableColumn } from "element-plus";
import { vLoading as ElLoadingDirective } from "element-plus/es/components/loading/index";
// v-loading 指令样式：unplugin-element-plus 不映射深路径导入，此处显式引入
import "element-plus/es/components/loading/style/css";
import { OVBrowseAPI, type BrowseSkillDetail, type BrowseSkillItem } from "@/api/ov/browse";
import { fmtDateTime } from "@utils/ov/datetime";
import { useUserStore } from "@stores";
import { extractBrowseErrorMessage } from "../components/browse-error";
import AsUserBar from "../components/AsUserBar.vue";

defineOptions({ name: "OvBrowseSkills" });

const vLoading = ElLoadingDirective;

const { t } = useI18n();

const userStore = useUserStore();

// ---- 代看视角 ----
const asUserId = ref<number | null>(null);

function handleViewChange(id: number | null) {
  asUserId.value = id;
}

// ---- 技能列表（真机 v0.5.5 形状：{root_uris, skills:[...], total}；数组形态亦兼容） ----
const skills = ref<BrowseSkillItem[]>([]);
const listLoading = ref(false);
const listError = ref<string | null>(null);

/** 真机形状解包：数组直取；对象包装 skills/items/data 依次回退。 */
function normalizeSkills(data: unknown): BrowseSkillItem[] {
  if (Array.isArray(data)) return data as BrowseSkillItem[];
  if (data && typeof data === "object") {
    const wrapped = data as Record<string, unknown>;
    for (const key of ["skills", "items", "data"]) {
      const value = wrapped[key];
      if (Array.isArray(value)) return value as BrowseSkillItem[];
    }
  }
  return [];
}

async function loadSkills() {
  listLoading.value = true;
  listError.value = null;
  try {
    const response = await OVBrowseAPI.skills({ as_user_id: asUserId.value ?? undefined });
    skills.value = normalizeSkills(response.data.data);
  } catch (error) {
    listError.value = extractBrowseErrorMessage(error);
  } finally {
    listLoading.value = false;
  }
}

watch(asUserId, () => {
  void loadSkills();
});

onMounted(() => {
  void loadSkills();
});

// ---- 列容错取值（现网原文口径） ----

/** 从透传条目容错取展示名：name 优先，title 回退；两者皆缺显 —。 */
function skillName(item: BrowseSkillItem): string {
  if (typeof item["name"] === "string" && item["name"]) return item["name"];
  if (typeof item["title"] === "string" && item["title"]) return item["title"];
  return "—";
}

function skillDescription(item: BrowseSkillItem | BrowseSkillDetail): string {
  const value = item["description"];
  return typeof value === "string" && value ? value : "—";
}

function skillUpdatedAt(item: BrowseSkillItem): string {
  const value = item["updated_at"] ?? item["updated"] ?? item["modified_at"];
  if (typeof value !== "string" || !value) return "—";
  return fmtDateTime(value);
}

/** 详情透传对象容错取 SKILL.md 纯文本（content/text/body 依次回退）。 */
function skillContent(detail: BrowseSkillDetail): string | null {
  for (const key of ["content", "text", "body"]) {
    const value = detail[key];
    if (typeof value === "string" && value) return value;
  }
  return null;
}

function requestNameOf(item: BrowseSkillItem): string | null {
  return typeof item["name"] === "string" && item["name"] ? item["name"] : null;
}

// ---- 详情 Drawer（代看视角必须随详情请求透传：skills 属用户空间资源） ----
const drawerOpen = ref(false);
const detailName = ref<string | null>(null);
const detail = ref<BrowseSkillDetail | null>(null);
const detailLoading = ref(false);
const detailError = ref<string | null>(null);

const drawerTitle = computed(() =>
  detailName.value
    ? t("ovBrowseSkills.drawerTitleWithName", { name: detailName.value })
    : t("ovBrowseSkills.drawerTitle")
);

function openDetail(name: string | null) {
  if (name === null) return;
  detailName.value = name;
  drawerOpen.value = true;
}

async function loadDetail() {
  if (detailName.value === null) return;
  detailLoading.value = true;
  detailError.value = null;
  detail.value = null;
  try {
    const response = await OVBrowseAPI.skillDetail(detailName.value, {
      include_content: true,
      include_source: true,
      as_user_id: asUserId.value ?? undefined,
    });
    detail.value = response.data.data ?? null;
  } catch (error) {
    detailError.value = extractBrowseErrorMessage(error);
  } finally {
    detailLoading.value = false;
  }
}

// 视角入 key（现网 queryKey ["browseSkillDetail", name, asUserId] 口径）：打开、换条目、
// 切换代看视角均触发重查
watch([drawerOpen, detailName, asUserId], ([open]) => {
  if (open && detailName.value !== null) void loadDetail();
});
</script>

<style scoped>
.skills-table {
  width: 100%;
}

.detail-body {
  min-height: 80px;
}

.detail-description {
  margin: 0 0 12px;
}

.skill-content {
  white-space: pre-wrap;
  word-break: break-word;
  margin: 0;
}

.no-content {
  color: var(--el-text-color-secondary);
}
</style>
