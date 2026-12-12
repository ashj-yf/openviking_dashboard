<!-- 原始 JSON 抽屉（现网 JsonDrawer 移植，审计页私有） -->
<template>
  <ElDrawer v-model="open" :title="title" size="560" :close-on-click-modal="false">
    <pre class="json-pre">{{ formatJson(value) }}</pre>
  </ElDrawer>
</template>

<script setup lang="ts">
import { ElDrawer } from "element-plus";

defineProps<{
  title: string;
  value: unknown;
}>();

const open = defineModel<boolean>({ required: true });

function formatJson(value: unknown): string {
  return JSON.stringify(value, null, 2);
}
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
