<!-- 资源页私有子组件：极简嵌套树（现网 ResourcesPage.TreeNav 逐语义移植）。
     无拖拽/无虚拟滚动；节点标题点击即选中导航（右侧列表由页面 fsLs 承担）；
     递归自引用：SFC 以文件名隐式自引用（Vue 官方支持）。 -->
<script lang="ts">
import type { BrowseFsNode } from "@/api/ov/browse";

/** 树形结构（OV 透传字段容错：name 缺失退回 uri 尾段）——现网 TreeItem 同形状。 */
export interface TreeItem {
  key: string;
  title: string;
  node: BrowseFsNode;
  children?: TreeItem[];
}
</script>

<script setup lang="ts">
import type { PropType } from "vue";

defineProps({
  items: { type: Array as PropType<TreeItem[]>, required: true },
  currentUri: { type: String, required: true },
  depth: { type: Number, default: 0 },
});

const emit = defineEmits<{ select: [uri: string] }>();
</script>

<template>
  <ul class="tree-nav" :class="{ 'tree-nested': depth > 0 }">
    <li v-for="item in items" :key="item.key">
      <button
        type="button"
        class="tree-node"
        :class="{ active: item.key === currentUri }"
        @click="emit('select', item.key)"
      >
        {{ item.title }}
      </button>
      <TreeNav
        v-if="item.children && item.children.length > 0"
        :items="item.children"
        :current-uri="currentUri"
        :depth="depth + 1"
        @select="emit('select', $event)"
      />
    </li>
  </ul>
</template>

<style scoped>
.tree-nav {
  list-style: none;
  margin: 0;
  padding: 0;
}

.tree-nav.tree-nested {
  padding-inline-start: 16px;
}

.tree-node {
  display: block;
  width: 100%;
  padding: 4px 8px;
  border: none;
  background: transparent;
  border-radius: 4px;
  text-align: left;
  cursor: pointer;
  color: var(--el-text-color-primary);
  font-size: 14px;
  line-height: 20px;
}

.tree-node:hover {
  background: var(--el-fill-color-light);
}

.tree-node.active {
  color: var(--el-color-primary);
  font-weight: 600;
}
</style>
