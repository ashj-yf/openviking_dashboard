<!-- JSON 原文抽屉：展示后端对象格式化原文（现网 JsonDrawer.tsx 移植，M13b 用户页可复用） -->
<template>
  <ElDrawer :model-value="modelValue" :title="title" size="560px" @update:model-value="handleVisibleChange">
    <pre class="ov-tenant-json-pre">{{ jsonText }}</pre>
  </ElDrawer>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { ElDrawer } from "element-plus";

defineOptions({ name: "JsonDrawer" });

const props = defineProps<{
  modelValue: boolean;
  title: string;
  value: unknown;
}>();

const emit = defineEmits<{
  (e: "update:modelValue", value: boolean): void;
}>();

const jsonText = computed(() => JSON.stringify(props.value ?? null, null, 2));

function handleVisibleChange(value: boolean): void {
  emit("update:modelValue", value);
}
</script>

<style scoped>
.ov-tenant-json-pre {
  margin: 0;
  padding: 12px;
  overflow: auto;
  background: var(--el-fill-color-light);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
  font-size: 12px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
