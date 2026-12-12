<!-- OV 审计透传分区：唯一数据源即 OV，失败为非 200 直接呈错并可重试（现网 OvAuditSection 移植） -->
<template>
  <ElCard shadow="never">
    <ElAlert type="info" show-icon :closable="false" class="mb-4!" :title="$t('ovAudit.ovInfo')" />

    <ElAlert v-if="errorMsg" type="error" show-icon :closable="false" class="mb-4!">
      <template #title>
        <span>{{ errorMsg }}</span>
      </template>
      <ElButton size="small" type="danger" @click="load">{{ $t("ovAudit.retry") }}</ElButton>
    </ElAlert>

    <div v-loading="loading" class="min-h-16">
      <pre v-if="!loading && !errorMsg" class="json-pre">{{ formatJson(data) }}</pre>
      <ElButton v-if="!loading && !errorMsg" class="mt-3!" @click="jsonOpen = true">
        {{ $t("ovAudit.ovViewFullJson") }}
      </ElButton>
    </div>

    <JsonPreDrawer v-model="jsonOpen" :title="$t('ovAudit.ovJsonDrawerTitle')" :value="data" />
  </ElCard>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { ElAlert, ElButton, ElCard } from "element-plus";
import { vLoading as ElLoadingDirective } from "element-plus/es/components/loading/index";
// v-loading 指令样式：unplugin-element-plus 不映射深路径导入，此处显式引入
import "element-plus/es/components/loading/style/css";
import { OVAuditAPI } from "@/api/ov/audit";
import { extractErrorMessage } from "../audit-error";
import JsonPreDrawer from "./JsonPreDrawer.vue";

const vLoading = ElLoadingDirective;

const data = ref<Record<string, unknown> | null>(null);
const loading = ref(false);
const errorMsg = ref<string | null>(null);
const jsonOpen = ref(false);

function formatJson(value: unknown): string {
  return JSON.stringify(value, null, 2);
}

async function load(): Promise<void> {
  loading.value = true;
  errorMsg.value = null;
  try {
    const response = await OVAuditAPI.listOvLogs();
    data.value = response.data.data;
  } catch (error) {
    errorMsg.value = extractErrorMessage(error);
    data.value = null;
  } finally {
    loading.value = false;
  }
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
