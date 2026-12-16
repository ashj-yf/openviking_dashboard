/**
 * 全局健康指示器（OvHealthDot，M15a.1）——现网 HealthDot.test.tsx 的逐条移植 + 行为补全
 *
 * 替身接口：`@/api/ov/health`（/healthz 后端 M11 已落地但真实联调不在本任务范围，
 * M11 合入前用 vi.mock 替身证明行为，同 M12 spec 口径）。
 *
 * 轮询用 Vitest 假定时器（真实推进 30s），不真实等待；`retry: false` 语义以
 * 「失败后不立即重试，等下一个轮询周期」断言。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";

const mocks = vi.hoisted(() => ({
  getHealth: vi.fn(),
}));

vi.mock("@/api/ov/health", () => ({
  getHealth: mocks.getHealth,
}));

import OvHealthDot from "@/components/ov/OvHealthDot.vue";

const mounted: VueWrapper[] = [];
afterEach(() => {
  while (mounted.length) mounted.pop()?.unmount();
  document.body.innerHTML = "";
  vi.useRealTimers();
});

beforeEach(() => {
  mocks.getHealth.mockReset();
  vi.useFakeTimers();
});

async function mountDot(): Promise<VueWrapper> {
  const wrapper = mount(OvHealthDot, { attachTo: document.body });
  await flushPromises();
  mounted.push(wrapper);
  return wrapper;
}

/** 现网以可访问名（role=img + aria-label）定位三态 */
function findDot(wrapper: VueWrapper, label: string) {
  return wrapper.find(`span[role="img"][aria-label="${label}"]`);
}

describe("OvHealthDot（顶栏健康指示器）", () => {
  it("db 与 OpenViking 均正常时显示绿色与版本（现网用例 1）", async () => {
    mocks.getHealth.mockResolvedValue({ status: "ok", db: true, openviking: true, version: "v0.4.14" });
    const wrapper = await mountDot();
    expect(findDot(wrapper, "系统正常（版本 v0.4.14）").exists()).toBe(true);
  });

  it("version 缺失（null）时展示「未知」", async () => {
    mocks.getHealth.mockResolvedValue({ status: "ok", db: true, openviking: true, version: null });
    const wrapper = await mountDot();
    expect(findDot(wrapper, "系统正常（版本 未知）").exists()).toBe(true);
  });

  it("OpenViking 不通但 db 正常时显示金色降级提示（现网用例 2）", async () => {
    mocks.getHealth.mockResolvedValue({ status: "degraded", db: true, openviking: false });
    const wrapper = await mountDot();
    expect(findDot(wrapper, "OpenViking 连接异常（本地功能可用）").exists()).toBe(true);
  });

  it("db 不通时显示红色「本地数据库异常」", async () => {
    mocks.getHealth.mockResolvedValue({ status: "degraded", db: false, openviking: true });
    const wrapper = await mountDot();
    expect(findDot(wrapper, "本地数据库异常").exists()).toBe(true);
  });

  it("探针网络失败时显示红色且不白屏（现网用例 3）", async () => {
    mocks.getHealth.mockRejectedValue(new TypeError("fetch failed"));
    const wrapper = await mountDot();
    expect(findDot(wrapper, "无法连接服务器").exists()).toBe(true);
  });

  it("8px 圆点三态取色与现网一致（green #52c41a / gold #faad14 / red #ff4d4f）", async () => {
    mocks.getHealth.mockResolvedValue({ status: "ok", db: true, openviking: true, version: "v1" });
    const wrapper = await mountDot();
    const styleOf = () => wrapper.find('span[role="img"]').element.getAttribute("style") ?? "";
    // Vue 会把内联样式颜色规范化为 rgb() 形态
    expect(styleOf()).toContain("rgb(82, 196, 26)");

    // 三态切换经由下一个 30s 轮询周期生效
    mocks.getHealth.mockResolvedValue({ status: "degraded", db: true, openviking: false });
    await vi.advanceTimersByTimeAsync(30_000);
    expect(styleOf()).toContain("rgb(250, 173, 20)");

    mocks.getHealth.mockRejectedValue(new Error("down"));
    await vi.advanceTimersByTimeAsync(30_000);
    expect(styleOf()).toContain("rgb(255, 77, 79)");
  });

  it("每 30 秒轮询一次 /healthz；失败不立即重试（retry: false 语义），下一周期恢复", async () => {
    vi.useRealTimers();
    // 假定时器与 flushPromises 的 setTimeout(0) 冲突，先用真实时钟验证立即拉取
    mocks.getHealth.mockRejectedValue(new Error("down"));
    const wrapper = await mountDot();
    expect(mocks.getHealth).toHaveBeenCalledTimes(1);
    wrapper.unmount();
    mounted.pop();

    vi.useFakeTimers();
    mocks.getHealth.mockResolvedValue({ status: "ok", db: true, openviking: true, version: "v2" });
    const second = mount(OvHealthDot, { attachTo: document.body });
    mounted.push(second);
    await vi.advanceTimersByTimeAsync(0);
    expect(mocks.getHealth).toHaveBeenCalledTimes(2); // mount 后首次轮询

    await vi.advanceTimersByTimeAsync(29_999);
    expect(mocks.getHealth).toHaveBeenCalledTimes(2); // 30s 未到不拉取
    await vi.advanceTimersByTimeAsync(1);
    expect(mocks.getHealth).toHaveBeenCalledTimes(3); // 30s 整点轮询
    await vi.advanceTimersByTimeAsync(30_000);
    expect(mocks.getHealth).toHaveBeenCalledTimes(4);

    // 失败周期：不追加重试，仅等下一个 30s
    mocks.getHealth.mockRejectedValue(new Error("down"));
    await vi.advanceTimersByTimeAsync(30_000);
    expect(mocks.getHealth).toHaveBeenCalledTimes(5);
    await vi.advanceTimersByTimeAsync(15_000);
    expect(mocks.getHealth).toHaveBeenCalledTimes(5); // 失败后 15s 内无立即重试
    await vi.advanceTimersByTimeAsync(15_000);
    expect(mocks.getHealth).toHaveBeenCalledTimes(6); // 下一个轮询周期恢复
  });
});
