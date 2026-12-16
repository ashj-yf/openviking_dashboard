<!-- ovcli 配置指引卡片（现网 CliGuideCard 移植）：两种配置方式、验证命令与常见错误 -->
<template>
  <ElCard class="mt-4!" shadow="never">
    <template #header>
      <span class="font-medium">{{ $t("ovCredential.guideTitle") }}</span>
    </template>

    <p class="m-0 mb-3">
      <strong>{{ $t("ovCredential.guideMethodALabel") }}</strong>
      <I18nT keypath="ovCredential.guideMethodAText" tag="span" scope="global">
        <template #code>
          <code class="guide-code">ov config</code>
        </template>
      </I18nT>
    </p>

    <p class="m-0 mb-3">
      <strong>{{ $t("ovCredential.guideMethodBLabel") }}</strong>
      <I18nT keypath="ovCredential.guideMethodBText" tag="span" scope="global">
        <template #conf>
          <code class="guide-code">~/.openviking/ovcli.conf</code>
        </template>
      </I18nT>
    </p>

    <div class="m-0 mb-3">
      <pre class="config-template">{{ CONFIG_TEMPLATE }}</pre>
    </div>

    <p class="m-0 mb-3">
      <ElButton :loading="busy" :disabled="!hasKey" @click="copyFullConfig">
        {{ $t("ovCredential.guideCopyFullConfig") }}
      </ElButton>
    </p>

    <p class="m-0 mb-3">
      <strong>{{ $t("ovCredential.guideVerifyLabel") }}</strong>
      <I18nT keypath="ovCredential.guideVerifyText" tag="span" scope="global">
        <template #cmd>
          <code class="guide-code">ov health</code>
        </template>
      </I18nT>
    </p>

    <ElAlert type="info" show-icon :closable="false">
      <template #title>
        <ul class="m-0 list-disc pl-5">
          <li>{{ $t("ovCredential.guideErrorRootKey") }}</li>
          <li>{{ $t("ovCredential.guideErrorEndpoint", { endpoint }) }}</li>
        </ul>
      </template>
    </ElAlert>
  </ElCard>
</template>

<script setup lang="ts">
import { ref } from "vue";
import { useI18n } from "vue-i18n";
import { I18nT } from "vue-i18n";
import { ElAlert, ElButton, ElCard, ElMessage } from "element-plus";
import { useClipboard } from "@vueuse/core";
import { isHttpError } from "@utils";
import { OVCredentialAPI } from "@/api/ov/credential";

const props = defineProps<{
  /** 看板后端的 OV 端点地址 */
  endpoint: string;
  /** 无留存 key 时「复制完整配置」不可用 */
  hasKey: boolean;
}>();

const { t } = useI18n();
const { copy: copyToClipboard } = useClipboard();
const busy = ref(false);

/** 配置模板（现网原文，占位符为中文提示） */
const CONFIG_TEMPLATE = `{
  "url": "<端点地址>",
  "api_key": "<你的 User Key>"
}`;

/**
 * 复制完整配置：先调后端 copy 端点（落 key.copy 审计），成功后把含端点与明文 key 的
 * JSON 写入剪贴板；后端业务错误时展示后端返回的原文，而不是本地兜底文案。
 */
async function copyFullConfig(): Promise<void> {
  busy.value = true;
  try {
    const response = await OVCredentialAPI.copyKey();
    const config = JSON.stringify(
      { url: props.endpoint, api_key: response.data.data.key },
      null,
      2
    );
    try {
      await copyToClipboard(config);
      ElMessage.success(t("ovCredential.copyFullConfigSuccess"));
    } catch {
      ElMessage.error(t("ovCredential.copyFailed"));
    }
  } catch (error) {
    // 业务错误文案来自后端：msg 原样展示（同「复制 Key」范式）
    ElMessage.error(isHttpError(error) ? error.message : t("ovCredential.getPlaintextFailed"));
  } finally {
    busy.value = false;
  }
}
</script>

<style lang="scss" scoped>
.guide-code {
  border-radius: 4px;
  background: var(--el-fill-color-light);
  padding: 1px 6px;
}

.config-template {
  margin: 0;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
  background: var(--el-fill-color-lighter);
  padding: 12px;
  overflow: auto;
}
</style>
