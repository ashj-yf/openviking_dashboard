<!-- 全局健康指示器（M15a.1）：布局壳顶栏圆点，现网 HealthDot 的逐条 parity 移植 -->
<template>
  <ElTooltip :content="label" placement="bottom" :show-after="200">
    <span
      class="ov-health-dot inline-block shrink-0 mx-1"
      role="img"
      :aria-label="label"
      :style="{ background: TONE_COLOR[tone] }"
    ></span>
  </ElTooltip>
</template>

<script setup lang="ts">
/**
 * 三态判定与文案（逐字对照现网 HealthDot.tsx）：
 * - 请求失败 / 无数据        → 红「无法连接服务器」
 * - db 为假                  → 红「本地数据库异常」
 * - openviking 为假          → 金「OpenViking 连接异常（本地功能可用）」
 * - 否则                     → 绿「系统正常（版本 {data.version ?? "未知"}）」
 *
 * 轮询：每 30 秒拉一次 `GET /healthz`；请求失败不立即重试（现网 retry: false 语义），
 * 红点停留到下一个轮询周期。数据层为组件内定时器（FA 无 react-query，不新增依赖）。
 */
import { computed, onMounted, onUnmounted, ref } from "vue";
import { ElTooltip } from "element-plus";
import { getHealth, type OVHealthStatus } from "@/api/ov/health";

defineOptions({ name: "OvHealthDot" });

type Tone = "green" | "gold" | "red";

/** 现网取色：antd palette green/gold/red */
const TONE_COLOR: Record<Tone, string> = {
  green: "#52c41a",
  gold: "#faad14",
  red: "#ff4d4f",
};

const HEALTH_POLL_INTERVAL_MS = 30_000;

const health = ref<OVHealthStatus | null>(null);
const requestFailed = ref(false);
let pollTimer: ReturnType<typeof setInterval> | undefined;

const tone = computed<Tone>(() => {
  if (requestFailed.value || !health.value) return "red";
  if (!health.value.db) return "red";
  if (!health.value.openviking) return "gold";
  return "green";
});

const label = computed(() => {
  if (requestFailed.value || !health.value) return "无法连接服务器";
  if (!health.value.db) return "本地数据库异常";
  if (!health.value.openviking) return "OpenViking 连接异常（本地功能可用）";
  return `系统正常（版本 ${health.value.version ?? "未知"}）`;
});

async function poll(): Promise<void> {
  try {
    health.value = await getHealth();
    requestFailed.value = false;
  } catch {
    // 失败不重试：保持红点，等下一个轮询周期
    health.value = null;
    requestFailed.value = true;
  }
}

onMounted(() => {
  void poll();
  pollTimer = setInterval(() => void poll(), HEALTH_POLL_INTERVAL_MS);
});

onUnmounted(() => {
  if (pollTimer) clearInterval(pollTimer);
});
</script>

<style scoped lang="scss">
.ov-health-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}
</style>
