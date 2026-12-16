<!-- OV 摘要卡：原始 JSON 抽屉入口 + 全局「查看资源」入口（现网 OvSummaryCard 移植；
     查看资源不映射到具体组件资源，统一进资源浏览页） -->
<template>
  <ElCard shadow="never">
    <template #header>
      <span>{{ $t("ovOverview.ovSummaryTitle") }}</span>
    </template>
    <div class="flex flex-wrap items-center gap-3">
      <ElButton v-if="summary.ov_summary" data-testid="ov-summary-json" @click="emit('open-json')">
        {{ $t("ovOverview.ovSummaryRawJson") }}
      </ElButton>
      <span v-else class="text-sm text-(--el-text-color-secondary)">
        {{ $t("ovOverview.ovSummaryUnavailable") }}
      </span>
      <ElButton data-testid="ov-summary-browse" @click="goBrowse">
        {{ $t("ovOverview.viewResources") }}
      </ElButton>
    </div>
  </ElCard>
</template>

<script setup lang="ts">
import { ElButton, ElCard } from "element-plus";
import { useRouter } from "vue-router";
import type { OverviewSummary } from "@/api/ov/overview";

defineOptions({ name: "OvOverviewSummaryCard" });

defineProps<{ summary: OverviewSummary }>();

const emit = defineEmits<{ (e: "open-json"): void }>();

const router = useRouter();

function goBrowse(): void {
  void router.push("/browse/resources");
}
</script>
