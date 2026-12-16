<!-- 总览页 JSON 原文抽屉：OV 摘要与 observer 单组件原始 JSON 共用（现网 JsonDrawer.tsx 移植，
     展示层照 M12 的 FaJsonPretty 用法）。observer 抽屉的数据来自 observerOne 单组件请求，
     故带 loading / error 呈现。 -->
<template>
  <ElDrawer
    :model-value="modelValue"
    :title="title"
    size="560px"
    destroy-on-close
    @update:model-value="handleVisibleChange"
  >
    <ElAlert v-if="error" type="error" show-icon :closable="false" :title="error" />
    <div v-else v-loading="loading" class="min-h-16">
      <!-- FaJsonPretty 的 value 不收 null；无数据（加载中）时传 undefined 呈空 -->
      <FaJsonPretty :value="value ?? undefined" height="60vh" />
    </div>
  </ElDrawer>
</template>

<script setup lang="ts">
import { ElAlert, ElDrawer } from "element-plus";
import { vLoading as ElLoadingDirective } from "element-plus/es/components/loading/index";
// v-loading 指令样式：unplugin-element-plus 不映射深路径导入，此处显式引入
import "element-plus/es/components/loading/style/css";
import FaJsonPretty from "@/components/display/fa-json-pretty/index.vue";

defineOptions({ name: "OvOverviewJsonDrawer" });

const vLoading = ElLoadingDirective;

withDefaults(
  defineProps<{
    modelValue: boolean;
    title: string;
    value: Record<string, unknown> | null;
    loading?: boolean;
    error?: string | null;
  }>(),
  { loading: false, error: null }
);

const emit = defineEmits<{
  (e: "update:modelValue", value: boolean): void;
}>();

function handleVisibleChange(value: boolean): void {
  emit("update:modelValue", value);
}
</script>
