/**
 * 我的凭证页（ov/credential/index.vue）单元测试 —— 现网 CredentialsPage.test.tsx 的逐条移植（M13c）
 *
 * 明文纪律：明文 key（PLAIN_KEY / ROTATED_KEY）只允许出现在 reveal/copy/regenerate 的替身响应与
 * 用户主动复制的剪贴板桩里；未揭示状态的渲染文本 / HTML / localStorage 一律断言不含明文。
 *
 * 替身接口（DEC-052）：`/ov_credential/*` 后端 M7 落地，接口模块以 vi.mock 替身；
 * 剪贴板以 vi.mock 的 useClipboard 桩替身分别模拟成功与失败（现网以 navigator.clipboard.writeText 桩）。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createI18n } from "vue-i18n";
import zh from "@/locales/langs/zh.json";
import zhOvCredential from "@/locales/langs/ov/credential.zh.json";
import { HttpError } from "@utils";

const mocks = vi.hoisted(() => ({
  getView: vi.fn(),
  revealKey: vi.fn(),
  copyKey: vi.fn(),
  regenerateKey: vi.fn(),
  clipboardCopy: vi.fn(),
  messageSuccess: vi.fn(),
  messageError: vi.fn(),
  messageWarning: vi.fn(),
}));

vi.mock("@/api/ov/credential", () => ({
  OVCredentialAPI: {
    getView: mocks.getView,
    revealKey: mocks.revealKey,
    copyKey: mocks.copyKey,
    regenerateKey: mocks.regenerateKey,
  },
  default: {
    getView: mocks.getView,
    revealKey: mocks.revealKey,
    copyKey: mocks.copyKey,
    regenerateKey: mocks.regenerateKey,
  },
}));

// 剪贴板桩替身：页面经 @vueuse/core 的 useClipboard 写剪贴板，测试桩替换该入口，
// 分别模拟成功（resolve）与失败（reject）。
vi.mock("@vueuse/core", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@vueuse/core")>();
  return {
    ...actual,
    useClipboard: () => ({ copy: mocks.clipboardCopy }),
  };
});

vi.mock("element-plus", async (importOriginal) => {
  const actual = await importOriginal<typeof import("element-plus")>();
  return {
    ...actual,
    ElMessage: {
      ...actual.ElMessage,
      success: mocks.messageSuccess,
      error: mocks.messageError,
      warning: mocks.messageWarning,
    },
  };
});

import CredentialViewPage from "@/views/ov/credential/index.vue";
import RegenerateOwnKeyDialog from "@/views/ov/credential/components/RegenerateOwnKeyDialog.vue";
import type { OVCredentialView } from "@/api/ov/credential";

// 白盒固定明文（同现网 @mocks/domains/credentials）：只允许出现在替身响应与剪贴板桩里，泄漏扫描据此断言。
const PLAIN_KEY = "ovk-abcd-SECRET-1234567890-wxyz";
const ROTATED_KEY = "ovk-eeee-ROTATED-99998888-aaaa";

const VIEW: OVCredentialView = {
  endpoint: "https://ov.example.com",
  account_id: "acme",
  ov_user_id: "alice",
  has_key: true,
  key_masked: "ovk-a************wxyz",
  key_hint: "ovk-abcd",
  seed_used: false,
  key_synced_at: "2026-10-29T08:00:00Z",
};

// 现网 regenerate 夹具：重签后打码视图随之变化（key_masked / hint / 签发时间 / seed_used）
const ROTATED_VIEW: OVCredentialView = {
  ...VIEW,
  key_masked: "ovk-e************aaaa",
  key_hint: "ovk-eeee",
  seed_used: true,
  key_synced_at: "2026-10-29T10:00:00Z",
};

const NO_KEY_VIEW: OVCredentialView = {
  ...VIEW,
  has_key: false,
  key_masked: null,
  key_hint: null,
  key_synced_at: null,
};

function envelope(data: unknown) {
  return { data: { code: 0, msg: "成功", data, status_code: 200, success: true } };
}

/** 测试用消息与 `@/locales` 的加载结果一致：两个大文件 + OV 凭证域分域文案 */
const zhMessages = { ...zh, ...zhOvCredential };

/** 挂载约定（同 M13a tenant 页 spec）：attachTo 文档树 + 关闭 VTU 的 Transition stub，
 *  保证 Element Plus 弹窗 destroy-on-close 与关闭过渡在 jsdom 下的真实行为可达 */
async function mountCredentialPage(viewFixture: OVCredentialView = VIEW) {
  mocks.getView.mockResolvedValue(envelope(viewFixture));
  const i18n = createI18n({
    legacy: false,
    locale: "zh",
    fallbackLocale: "zh",
    messages: { zh: zhMessages },
  });
  const wrapper = mount(CredentialViewPage, {
    global: { plugins: [i18n], stubs: { transition: false } },
    attachTo: document.body,
  });
  await flushPromises();
  mounted.push(wrapper);
  return wrapper;
}

/** attachTo 挂载的 wrapper 须显式卸载，避免 DOM 在用例间残留 */
const mounted: VueWrapper[] = [];
afterEach(() => {
  while (mounted.length) mounted.pop()?.unmount();
  document.body.innerHTML = "";
});

/** 按可见文案定位按钮（现网以可访问名定位，意图不变） */
function findButton(wrapper: Awaited<ReturnType<typeof mountCredentialPage>>, text: string) {
  const button = wrapper.findAll("button").find((b) => b.text().includes(text));
  expect(button, `找不到按钮「${text}」`).toBeDefined();
  return button!;
}

describe("我的凭证页（/credentials）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    sessionStorage.clear();
    mocks.clipboardCopy.mockResolvedValue(undefined);
    mocks.messageSuccess.mockClear();
    mocks.messageError.mockClear();
    mocks.messageWarning.mockClear();
  });

  it("1. 默认展示打码视图：端点/账户/OV ID/提示位可见，明文不出现", async () => {
    const wrapper = await mountCredentialPage();

    expect(wrapper.text()).toContain("https://ov.example.com");
    expect(wrapper.text()).toContain("acme");
    expect(wrapper.text()).toContain("alice");
    expect(wrapper.text()).toContain("ovk-a************wxyz");
    expect(wrapper.text()).toContain("ovk-abcd");
    // 时间按 UTC 渲染（fmtDateTime，输入为带时区偏移的 ISO 串）
    expect(wrapper.text()).toContain("2026-10-29 08:00");
    expect(wrapper.text()).not.toContain(PLAIN_KEY);
    expect(wrapper.html()).not.toContain(PLAIN_KEY);
  });

  it("2. 点「显示明文」调用 reveal 取明文并展示；「隐藏明文」只是收起，不再发请求", async () => {
    mocks.revealKey.mockResolvedValue(envelope({ ...VIEW, key: PLAIN_KEY }));
    const wrapper = await mountCredentialPage();
    expect(wrapper.text()).toContain("ovk-a************wxyz");

    await findButton(wrapper, "显示明文").trigger("click");
    await flushPromises();

    expect(mocks.revealKey).toHaveBeenCalledTimes(1);
    expect(wrapper.text()).toContain(PLAIN_KEY);

    await findButton(wrapper, "隐藏明文").trigger("click");
    await flushPromises();

    expect(wrapper.text()).toContain("ovk-a************wxyz");
    expect(wrapper.text()).not.toContain(PLAIN_KEY);
    // 隐藏只是收起：不再发请求
    expect(mocks.revealKey).toHaveBeenCalledTimes(1);
  });

  it("3. 「复制 Key」调用 copy 端点，成功后把明文写入剪贴板", async () => {
    mocks.copyKey.mockResolvedValue(envelope({ ...VIEW, key: PLAIN_KEY }));
    const wrapper = await mountCredentialPage();

    await findButton(wrapper, "复制 Key").trigger("click");
    await flushPromises();

    // 复制动作先调后端 copy 端点（后端落审计），成功后才写剪贴板
    expect(mocks.copyKey).toHaveBeenCalledTimes(1);
    expect(mocks.clipboardCopy).toHaveBeenCalledTimes(1);
    expect(mocks.clipboardCopy).toHaveBeenCalledWith(PLAIN_KEY);
    expect(mocks.messageSuccess).toHaveBeenCalledWith("已复制");
  });

  it("4. 剪贴板写入失败时给出错误提示，不假装成功", async () => {
    mocks.copyKey.mockResolvedValue(envelope({ ...VIEW, key: PLAIN_KEY }));
    mocks.clipboardCopy.mockRejectedValue(new Error("denied"));
    const wrapper = await mountCredentialPage();

    await findButton(wrapper, "复制 Key").trigger("click");
    await flushPromises();

    expect(mocks.messageError).toHaveBeenCalledWith("复制失败，请手动选择文本复制");
    expect(mocks.messageSuccess).not.toHaveBeenCalled();
  });

  it("5. 自助重签：强提示后请求 regenerate，新的明文直接展示，并给出旧 key 失效告警", async () => {
    mocks.getView
      .mockResolvedValueOnce(envelope(VIEW))
      .mockResolvedValueOnce(envelope(ROTATED_VIEW));
    mocks.regenerateKey.mockResolvedValue(envelope({ ...VIEW, key: ROTATED_KEY }));
    const wrapper = await mountCredentialPage();
    expect(wrapper.text()).toContain("ovk-a************wxyz");

    await findButton(wrapper, "重签 Key").trigger("click");
    await flushPromises();
    // 弹窗内的强提示（现网口径逐字保留）
    expect(wrapper.text()).toContain("旧 key 立即失效，所有设备上的 ovcli 都需要重新配置。");

    await findButton(wrapper, "确认重签").trigger("click");
    await flushPromises();

    expect(mocks.regenerateKey).toHaveBeenCalledTimes(1);
    // seed 留空 → 页面以空 seed 提交（请求体 {seed: null} 由接口模块测试钉住）
    expect(mocks.regenerateKey.mock.calls[0]![0]).toBeFalsy();
    // 新的明文直接展示（旧明文被替换为新明文；打码视图的后台刷新以 getView 调用数钉住）
    expect(wrapper.text()).toContain(ROTATED_KEY);
    expect(wrapper.text()).not.toContain(PLAIN_KEY);
    expect(mocks.getView).toHaveBeenCalledTimes(2);
    // 旧 key 失效告警（现网为 6 秒时长的 warning）
    expect(mocks.messageWarning).toHaveBeenCalledWith(
      expect.objectContaining({ message: "旧 key 已失效，请重新配置所有设备" })
    );
    // 弹窗关闭：jsdom 下 destroy-on-close 的卸载要等关闭过渡结束（不随 flushPromises 完成），
    // DOM 仍在；以弹窗 model 值断言页面行为（同 M13a 挂载约定下 isVisible 口径）
    expect(wrapper.findComponent(RegenerateOwnKeyDialog).props("modelValue")).toBe(false);
  });

  it("6. 重签取消后重新打开，不残留上一次输入的 seed；不填 seed 时以空 seed 提交", async () => {
    mocks.regenerateKey.mockResolvedValue(envelope({ ...VIEW, key: ROTATED_KEY }));
    const wrapper = await mountCredentialPage();

    // 第一次打开，展开高级选项并输入 seed
    await findButton(wrapper, "重签 Key").trigger("click");
    await flushPromises();
    await wrapper.find(".el-collapse-item__header").trigger("click");
    await flushPromises();
    const seedInput = wrapper.find("input[data-testid='regenerate-seed']");
    expect(seedInput.exists()).toBe(true);
    await seedInput.setValue("stale-seed");

    // 取消：清空输入并关闭
    await findButton(wrapper, "取消").trigger("click");
    await flushPromises();

    // 重新打开：Collapse 默认折叠，上次输入的 seed 若残留则会隐形地随确认提交
    await findButton(wrapper, "重签 Key").trigger("click");
    await flushPromises();
    await wrapper.find(".el-collapse-item__header").trigger("click");
    await flushPromises();
    expect(
      (wrapper.find("input[data-testid='regenerate-seed']").element as HTMLInputElement).value
    ).toBe("");

    await findButton(wrapper, "确认重签").trigger("click");
    await flushPromises();

    expect(mocks.regenerateKey).toHaveBeenCalledTimes(1);
    expect(mocks.regenerateKey.mock.calls[0]![0]).toBeFalsy();
  });

  it("7. 没有留存 key 时显示「请联系管理员」空态，不出现显示/复制/重签按钮", async () => {
    const wrapper = await mountCredentialPage(NO_KEY_VIEW);

    expect(wrapper.text()).toContain("尚未获取到 key，请联系管理员补发");
    expect(wrapper.findAll("button").find((b) => b.text().includes("显示明文"))).toBeUndefined();
    expect(wrapper.findAll("button").find((b) => b.text().includes("复制 Key"))).toBeUndefined();
    expect(wrapper.findAll("button").find((b) => b.text().includes("重签 Key"))).toBeUndefined();
    // CLI 指引仍在，但「复制完整配置」不可用（disabled={!hasKey}）
    const copyConfigButton = wrapper
      .findAll("button")
      .find((b) => b.text().includes("复制完整配置"));
    expect(copyConfigButton).toBeDefined();
    expect(copyConfigButton!.attributes("disabled")).toBeDefined();
  });

  it("8. CLI 指引卡片：含两种配置方式、验证命令与常见错误", async () => {
    const wrapper = await mountCredentialPage();

    expect(wrapper.text()).toContain("ovcli 配置指引");
    expect(wrapper.text()).toContain("方式 A：");
    expect(wrapper.text()).toContain("ov config");
    expect(wrapper.text()).toContain("方式 B：");
    expect(wrapper.text()).toContain("~/.openviking/ovcli.conf");
    // 配置模板
    expect(wrapper.text()).toContain('"url": "<端点地址>"');
    expect(wrapper.text()).toContain('"api_key": "<你的 User Key>"');
    expect(wrapper.text()).toContain("验证：");
    expect(wrapper.text()).toContain("ov health");
    expect(wrapper.text()).toContain("root key 访问数据面会返回 403");
    expect(wrapper.text()).toContain("端点末尾不要带");
    // 常见错误里包含当前端点
    expect(wrapper.text()).toContain("使用 https://ov.example.com，不要追加 /api 或 /");
  });

  it("9. 「复制完整配置」写入含端点与明文 key 的 JSON，且只调用 copy 端点", async () => {
    mocks.copyKey.mockResolvedValue(envelope({ ...VIEW, key: PLAIN_KEY }));
    const wrapper = await mountCredentialPage();

    await findButton(wrapper, "复制完整配置").trigger("click");
    await flushPromises();

    expect(mocks.clipboardCopy).toHaveBeenCalledTimes(1);
    const written = String(mocks.clipboardCopy.mock.calls[0]![0]);
    expect(JSON.parse(written)).toEqual({
      url: "https://ov.example.com",
      api_key: PLAIN_KEY,
    });
    // 只调用 copy 端点（不调 reveal）
    expect(mocks.copyKey).toHaveBeenCalledTimes(1);
    expect(mocks.revealKey).not.toHaveBeenCalled();
    expect(mocks.messageSuccess).toHaveBeenCalledWith(
      "已复制完整配置，粘贴到 ~/.openviking/ovcli.conf 即可"
    );
  });

  it("10. 复制完整配置遇到后端业务错误时，展示后端返回的原文，而不是本地兜底文案", async () => {
    mocks.copyKey.mockRejectedValue(new HttpError("key 已被重签，请刷新后重试", 409));
    const wrapper = await mountCredentialPage();

    await findButton(wrapper, "复制完整配置").trigger("click");
    await flushPromises();

    expect(mocks.messageError).toHaveBeenCalledWith("key 已被重签，请刷新后重试");
    expect(mocks.messageError).not.toHaveBeenCalledWith("复制失败，请手动选择文本复制");
    // 剪贴板未被写入（不假装成功）
    expect(mocks.clipboardCopy).not.toHaveBeenCalled();
    expect(mocks.messageSuccess).not.toHaveBeenCalled();
  });

  it("11. 密钥泄漏扫描：未揭示的凭证页任何位置都不含明文 key（渲染文本与 HTML），也不落 localStorage", async () => {
    const wrapper = await mountCredentialPage();

    expect(wrapper.text()).not.toContain(PLAIN_KEY);
    expect(wrapper.text()).not.toContain(ROTATED_KEY);
    expect(wrapper.html()).not.toContain(PLAIN_KEY);
    expect(wrapper.html()).not.toContain(ROTATED_KEY);
    for (let i = 0; i < localStorage.length; i += 1) {
      const storageKey = localStorage.key(i)!;
      expect(localStorage.getItem(storageKey)).not.toContain(PLAIN_KEY);
      expect(localStorage.getItem(storageKey)).not.toContain(ROTATED_KEY);
    }
  });

  it("12. 凭证视图加载失败时显示警告告警（无旧用例，现网行为随页面移植）", async () => {
    mocks.getView.mockRejectedValue(new HttpError("boom", 500));
    const i18n = createI18n({
      legacy: false,
      locale: "zh",
      fallbackLocale: "zh",
      messages: { zh: zhMessages },
    });
    const wrapper = mount(CredentialViewPage, { global: { plugins: [i18n] } });
    await flushPromises();

    expect(wrapper.text()).toContain("凭证信息加载失败，请稍后重试");
    // 失败时不渲染凭证卡片与指引卡片
    expect(wrapper.text()).not.toContain("ovcli 配置指引");
  });
});
