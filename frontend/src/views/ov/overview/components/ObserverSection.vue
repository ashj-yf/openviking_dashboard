<!-- OV Observer 七组件区：聚合结果按原始 key 渲染卡片（现网 ObserverSection 移植）。
     点击整卡向父级发 open 事件（新契约下由父页调 observerOne 单组件接口取原始 JSON）；
     「查看资源」阻止冒泡，避免同时触发整卡的 JSON 抽屉。 -->
<template>
  <section class="ov-overview-observer">
    <h4 class="m-0 mb-4 text-base font-semibold text-(--el-text-color-primary)">
      {{ $t("ovOverview.observerSectionTitle") }}
    </h4>

    <!-- 聚合接口失败显式呈错，不能以空网格假装成功（同审计页 Alert 先例） -->
    <ElAlert v-if="error" type="error" show-icon :closable="false" class="mb-4!">
      <template #title>
        <span>{{ error }}</span>
      </template>
      <ElButton size="small" type="danger" @click="emit('retry')">
        {{ $t("ovOverview.retry") }}
      </ElButton>
    </ElAlert>

    <div v-loading="loading" class="min-h-16">
      <ElRow v-if="observer" :gutter="16">
        <ElCol v-for="(entry, key) in observer.components" :key="key" :span="6" class="mb-4">
          <ElCard
            size="small"
            shadow="hover"
            class="observer-card cursor-pointer"
            :data-testid="`observer-card-${key}`"
            @click="emit('open', String(key))"
          >
            <template #header>
              <div class="flex items-center justify-between">
                <span>{{ componentLabel(String(key)) }}</span>
                <span class="flex items-center gap-1">
                  <!-- 单组件异常：红「异常」Tag + Tooltip 错误信息（现网语义） -->
                  <ElTooltip v-if="entry.error" :content="entry.error" placement="top">
                    <ElTag type="danger">{{ $t("ovOverview.observerAbnormal") }}</ElTag>
                  </ElTooltip>
                  <ElTag v-else-if="entry.data" type="success">
                    {{ $t("ovOverview.observerNormal") }}
                  </ElTag>
                  <ElTag v-else>{{ $t("ovOverview.observerUnknown") }}</ElTag>
                  <ElButton
                    size="small"
                    link
                    type="primary"
                    :data-testid="`observer-browse-${key}`"
                    @click.stop="goBrowse"
                  >
                    {{ $t("ovOverview.viewResources") }}
                  </ElButton>
                </span>
              </div>
            </template>
            <span class="text-sm text-(--el-text-color-secondary)">{{ key }}</span>
          </ElCard>
        </ElCol>
      </ElRow>
    </div>
  </section>
</template>

<script setup lang="ts">
import { ElAlert, ElButton, ElCard, ElCol, ElRow, ElTag, ElTooltip } from "element-plus";
import { vLoading as ElLoadingDirective } from "element-plus/es/components/loading/index";
// v-loading 指令样式：unplugin-element-plus 不映射深路径导入，此处显式引入
import "element-plus/es/components/loading/style/css";
import { useRouter } from "vue-router";
import { useI18n } from "vue-i18n";
import type { ObserverAggregate } from "@/api/ov/overview";
import { OBSERVER_COMPONENT_KEYS } from "../constants";

defineOptions({ name: "OvOverviewObserverSection" });

const vLoading = ElLoadingDirective;

defineProps<{
  observer: ObserverAggregate | null;
  loading: boolean;
  error: string | null;
}>();

const emit = defineEmits<{
  (e: "retry"): void;
  (e: "open", key: string): void;
}>();

const { t } = useI18n();
const router = useRouter();

/** observer 组件中文名走 i18n；未知 key 兜底显示原值（现网 COMPONENT_LABELS 语义） */
function componentLabel(key: string): string {
  return (OBSERVER_COMPONENT_KEYS as readonly string[]).includes(key)
    ? t(`ovOverview.observerLabels.${key}`)
    : key;
}

function goBrowse(): void {
  void router.push("/browse/resources");
}
</script>
