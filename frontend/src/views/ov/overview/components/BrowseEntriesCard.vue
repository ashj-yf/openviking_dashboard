<!-- 数据看板快捷入口卡：总览页仅 admin/team_admin 可入，入口随页可见（现网 BrowseEntries 移植；
     跳转目标页由 M14c 交付，本组件只负责 SPA 跳转与参数） -->
<template>
  <ElCard shadow="never">
    <template #header>
      <span>{{ $t("ovOverview.browseEntriesTitle") }}</span>
    </template>
    <div class="flex flex-wrap gap-3">
      <ElButton v-for="entry in BROWSE_ENTRIES" :key="entry.to" @click="handleNavigate(entry.to)">
        {{ $t(entry.labelKey) }}
      </ElButton>
    </div>
  </ElCard>
</template>

<script setup lang="ts">
import { ElButton, ElCard } from "element-plus";
import { useRouter } from "vue-router";
import { BROWSE_ENTRIES } from "../constants";

defineOptions({ name: "OvOverviewBrowseEntries" });

const router = useRouter();

function handleNavigate(to: string): void {
  void router.push(to);
}
</script>
