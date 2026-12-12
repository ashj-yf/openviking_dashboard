<!-- 首页占位：总览页（KPI / 健康 / observer）随 M14 落地，此处仅保留壳层落点，不提前实现业务页面 -->
<template>
  <div class="ov-home h-full flex flex-col items-center justify-center gap-2 p-8 text-center">
    <h1 class="m-0 text-2xl font-semibold text-(--el-text-color-primary)">
      {{ AppConfig.systemInfo.name }}
    </h1>
    <p class="m-0 text-sm text-(--el-text-color-secondary)">
      总览功能建设中，请通过左侧菜单访问系统管理功能。
    </p>
  </div>
</template>

<script setup lang="ts">
import AppConfig from "@/config";

defineOptions({ name: "HomePage" });
</script>
