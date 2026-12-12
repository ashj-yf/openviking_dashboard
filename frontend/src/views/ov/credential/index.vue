<!-- 我的凭证页（/credentials）：打码视图 + 显示 / 隐藏 / 复制 / 自助重签 + ovcli 配置指引（现网 CredentialsPage 移植） -->
<template>
  <div class="ov-credential-page p-4" v-loading="viewLoading">
    <h3 class="m-0 mb-4 text-lg font-semibold text-(--el-text-color-primary)">
      {{ $t("ovCredential.title") }}
    </h3>

    <ElAlert
      v-if="viewError"
      type="warning"
      show-icon
      :closable="false"
      :title="$t('ovCredential.viewLoadFailed')"
    />

    <template v-else-if="view">
      <ElCard shadow="never">
        <ElAlert
          v-if="!view.has_key"
          type="warning"
          show-icon
          :closable="false"
          :title="$t('ovCredential.noKeyWarning')"
        />
        <ElDescriptions v-else :column="1" border size="small">
          <ElDescriptionsItem :label="$t('ovCredential.endpointLabel')">
            {{ view.endpoint }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="$t('ovCredential.accountLabel')">
            {{ view.account_id }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="$t('ovCredential.ovUserIdLabel')">
            {{ view.ov_user_id }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="$t('ovCredential.userKeyLabel')">
            <div class="flex flex-wrap items-center gap-2">
              <code data-testid="key-text" class="key-text">{{ keyDisplay }}</code>
              <ElButton size="small" :loading="revealPending" @click="toggleRevealed">
                {{ revealed ? $t("ovCredential.hideKey") : $t("ovCredential.showKey") }}
              </ElButton>
              <ElButton size="small" :loading="clipboardBusy" @click="handleCopyKey">
                {{ $t("ovCredential.copyKey") }}
              </ElButton>
              <ElButton size="small" type="danger" @click="regenerateOpen = true">
                {{ $t("ovCredential.regenerateKey") }}
              </ElButton>
            </div>
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="$t('ovCredential.keyHintLabel')">
            {{ view.key_hint ?? "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="$t('ovCredential.seedUsedLabel')">
            <ElTag v-if="view.seed_used" type="warning">{{ $t("ovCredential.seedUsedYes") }}</ElTag>
            <ElTag v-else>{{ $t("ovCredential.seedUsedNo") }}</ElTag>
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="$t('ovCredential.lastIssuedLabel')">
            {{ fmtDateTime(view.key_synced_at) }}
          </ElDescriptionsItem>
        </ElDescriptions>
      </ElCard>

      <CliGuideCard :endpoint="view.endpoint" :has-key="view.has_key" />

      <RegenerateOwnKeyDialog
        v-model="regenerateOpen"
        :pending="!view.has_key"
        :loading="regenerating"
        @confirm="handleRegenerate"
      />
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import {
  ElAlert,
  ElButton,
  ElCard,
  ElDescriptions,
  ElDescriptionsItem,
  ElMessage,
  ElTag,
} from "element-plus";
import { vLoading as ElLoadingDirective } from "element-plus/es/components/loading/index";
// v-loading 指令样式：unplugin-element-plus 不映射深路径导入，此处显式引入
import "element-plus/es/components/loading/style/css";
import { useClipboard } from "@vueuse/core";
import { isHttpError } from "@utils";
import { OVCredentialAPI, type OVCredentialView } from "@/api/ov/credential";
import { fmtDateTime } from "@utils/ov/datetime";
import CliGuideCard from "./components/CliGuideCard.vue";
import RegenerateOwnKeyDialog from "./components/RegenerateOwnKeyDialog.vue";

defineOptions({ name: "OvCredential" });

const vLoading = ElLoadingDirective;

const { t } = useI18n();
/** 剪贴板写入经 @vueuse/core 的 useClipboard（已在工程依赖内），不新增依赖 */
const { copy: copyToClipboard } = useClipboard();

const viewLoading = ref(false);
const viewError = ref(false);
const view = ref<OVCredentialView | null>(null);

/**
 * 明文 key 的组件内状态（明文生命周期：仅存在于 reveal / copy / regenerate 成功响应之后；
 * 不进全局 store / localStorage / sessionStorage / URL / console，随组件卸载销毁）。
 */
const revealed = ref<string | null>(null);
const revealPending = ref(false);
const clipboardBusy = ref(false);
const regenerateOpen = ref(false);
const regenerating = ref(false);

const keyDisplay = computed(() => revealed.value ?? view.value?.key_masked ?? "—");

async function loadView(options?: { silent?: boolean }): Promise<void> {
  viewLoading.value = true;
  if (!options?.silent) viewError.value = false;
  try {
    const response = await OVCredentialAPI.getView();
    view.value = response.data.data;
  } catch {
    if (options?.silent) {
      // 重签成功后的静默刷新：失败保留当前视图（现网 react-query 保留旧数据的语义），
      // 页面不被告警态替换；错误详情由 HTTP 拦截器提示
      return;
    }
    // 首次加载失败按现网口径显示页内警告
    viewError.value = true;
    view.value = null;
  } finally {
    viewLoading.value = false;
  }
}

/** 显示 = 调 reveal 取明文并展示；隐藏 = 仅收起，不再发请求 */
async function toggleRevealed(): Promise<void> {
  if (revealed.value) {
    revealed.value = null;
    return;
  }
  revealPending.value = true;
  try {
    const response = await OVCredentialAPI.revealKey();
    revealed.value = response.data.data.key;
  } catch (error) {
    ElMessage.error(isHttpError(error) ? error.message : t("ovCredential.getPlaintextFailed"));
  } finally {
    revealPending.value = false;
  }
}

/**
 * 复制 Key：一律先调后端 copy 端点（后端借此落 key.copy 审计），成功后才写剪贴板；
 * 不拿本地已揭示的明文绕过它（明文纪律）。
 */
async function handleCopyKey(): Promise<void> {
  clipboardBusy.value = true;
  let key: string;
  try {
    const response = await OVCredentialAPI.copyKey();
    key = response.data.data.key;
  } catch (error) {
    ElMessage.error(isHttpError(error) ? error.message : t("ovCredential.getPlaintextFailed"));
    clipboardBusy.value = false;
    return;
  }
  try {
    await copyToClipboard(key);
    ElMessage.success(t("ovCredential.copied"));
  } catch {
    ElMessage.error(t("ovCredential.copyFailed"));
  } finally {
    clipboardBusy.value = false;
  }
}

/** 自助重签：成功后新明文直接展示、刷新打码视图并给出旧 key 失效告警；失败弹窗保持打开 */
async function handleRegenerate(seed: string): Promise<void> {
  regenerating.value = true;
  try {
    const response = await OVCredentialAPI.regenerateKey(seed || undefined);
    revealed.value = response.data.data.key;
    regenerateOpen.value = false;
    await loadView({ silent: true });
    ElMessage.warning({ message: t("ovCredential.regeneratedWarning"), duration: 6000 });
  } catch (error) {
    ElMessage.error(isHttpError(error) ? error.message : t("ovCredential.regenerateFailed"));
  } finally {
    regenerating.value = false;
  }
}

onMounted(() => {
  void loadView();
});
</script>

<style lang="scss" scoped>
.key-text {
  border-radius: 4px;
  background: var(--el-fill-color-light);
  padding: 1px 6px;
  font-family: var(--el-font-family, monospace);
  word-break: break-all;
}
</style>
