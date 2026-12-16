<!-- OV 健康卡：连接状态由 ov_error 驱动，字段容错读取（现网 HealthCard 移植） -->
<template>
  <ElCard shadow="never">
    <template #header>
      <div class="flex items-center justify-between">
        <span>{{ $t("ovOverview.healthTitle") }}</span>
        <!-- 连接状态仅由 ov_error 驱动：非空即「OV 未连接」（此时 ov_health/ov_summary 已降级为 null） -->
        <ElTag :type="connected ? 'success' : 'danger'">
          {{ connected ? $t("ovOverview.healthConnected") : $t("ovOverview.healthDisconnected") }}
        </ElTag>
      </div>
    </template>

    <ElRow :gutter="16">
      <ElCol :span="8">
        <StatisticCard :title="$t('ovOverview.healthStatus')" :value="healthText('status')" />
      </ElCol>
      <ElCol :span="8">
        <StatisticCard :title="$t('ovOverview.healthVersion')" :value="healthText('version')" />
      </ElCol>
      <ElCol :span="8">
        <StatisticCard :title="$t('ovOverview.healthLatency')" :value="healthText('latency_ms')" />
      </ElCol>
    </ElRow>

    <ElAlert
      v-if="!connected"
      type="error"
      show-icon
      :closable="false"
      class="mt-4!"
      :title="summary.ov_error || $t('ovOverview.healthDisconnected')"
    />
  </ElCard>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { ElAlert, ElCard, ElCol, ElRow, ElTag } from "element-plus";
import type { OverviewSummary } from "@/api/ov/overview";
import StatisticCard from "./StatisticCard.vue";

defineOptions({ name: "OvOverviewHealthCard" });

const props = defineProps<{ summary: OverviewSummary }>();

const connected = computed(() => !props.summary.ov_error);

/**
 * ov_health 字段容错读取：键可能缺失或类型漂移，缺失显「—」；latency_ms 数值补 ms 单位
 * （现网 healthText 语义原样移植）。
 */
function healthText(key: string): string {
  const value = props.summary.ov_health?.[key];
  if (value === null || value === undefined || value === "") return "—";
  if (key === "latency_ms" && typeof value === "number") return `${value} ms`;
  return String(value);
}
</script>
