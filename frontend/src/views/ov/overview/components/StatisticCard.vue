<!-- 总览页 KPI / 健康字段统计卡：title + value 纯卡片布局（现网 antd Statistic 卡语义移植；
     Element Plus 的 ElStatistic value 仅收 number/Dayjs，本页大量字符串值（健康字段、占位符），
     故以私有轻量组件保持同构布局） -->
<template>
  <ElCard shadow="never" class="ov-overview-stat-card">
    <div class="stat-title">{{ title }}</div>
    <div class="stat-value">{{ displayValue }}</div>
  </ElCard>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { ElCard } from "element-plus";

defineOptions({ name: "OvOverviewStatisticCard" });

const props = defineProps<{
  title: string;
  value: string | number | null | undefined;
}>();

// null / undefined 显占位（现网 Statistic value ?? "—" 语义）；数值 0 为有效值照常显示
const displayValue = computed(() => props.value ?? "—");
</script>

<style scoped>
.stat-title {
  font-size: 14px;
  color: var(--el-text-color-secondary);
}

.stat-value {
  margin-top: 4px;
  font-size: 24px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
</style>
