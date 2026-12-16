<!-- 操作审计页（/audit-logs）：本地审计 + OV 审计透传（现网 AuditListPage 移植） -->
<template>
  <div class="ov-audit-page p-4">
    <h3 class="m-0 mb-4 text-lg font-semibold text-(--el-text-color-primary)">
      {{ $t("ovAudit.title") }}
    </h3>

    <ElTabs v-model="activeTab">
      <!-- 本地审计：标签页按权限点 ov:audit:query 显示；标签文案按角色呈现（现网口径） -->
      <ElTabPane v-if="canQueryLocal" name="local" :label="localTabLabel">
        <LocalAuditSection />
      </ElTabPane>
      <!-- OV 审计：标签页按权限点 ov:audit:ov 显示（admin），懒渲染（激活才发起透传请求） -->
      <ElTabPane v-if="canQueryOv" name="ov" :label="$t('ovAudit.ovTab')" lazy>
        <OvAuditSection />
      </ElTabPane>
    </ElTabs>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { ElTabPane, ElTabs } from "element-plus";
import { checkPerm } from "@/utils/checkPerm";
import { useUserStore } from "@stores";
import LocalAuditSection from "./components/LocalAuditSection.vue";
import OvAuditSection from "./components/OvAuditSection.vue";

defineOptions({ name: "OvAudit" });

const { t } = useI18n();
const userStore = useUserStore();

const canQueryLocal = computed(() => checkPerm("ov:audit:query"));
const canQueryOv = computed(() => checkPerm("ov:audit:ov"));

// team_admin 的数据经后端强制收窄为本团队（DEC-038），标签按角色呈现避免「全平台」误判（现网口径）
const localTabLabel = computed(() =>
  userStore.ovMe?.role === "admin" ? t("ovAudit.localTabAdmin") : t("ovAudit.localTabTeam")
);

const activeTab = ref(canQueryLocal.value ? "local" : "ov");
</script>
