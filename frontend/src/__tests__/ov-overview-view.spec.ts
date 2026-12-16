/**
 * 系统总览页（ov/overview/index.vue）单元测试 —— 现网 OverviewPage.test.tsx 的逐条移植（M14a）
 *
 * 替身接口（DEC-052）：`/ov_overview/*` 后端 M11 才落地，接口模块以 vi.mock 替身；
 * 轮询用 Vitest 假定时器（真实推进 30s），不真实等待。
 *
 * 权限口径：observer 区与 OV 摘要卡按 checkPerm("ov:overview:observer") 渲染（超管直通；
 * 种子矩阵 admin 才有该权限点、team_admin 无）；KPI 卡形态由 useUserStore().ovMe.role 决定。
 *
 * 挂载约定（同 M13a/M13c spec）：attachTo 文档树 + 关闭 VTU 的 Transition stub，
 * 保证 Element Plus 抽屉 destroy-on-close 与关闭过渡在 jsdom 下的真实行为可达。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia, type Pinia } from "pinia";
import { createMemoryHistory, createRouter, type Router } from "vue-router";
import { createI18n } from "vue-i18n";
import zh from "@/locales/langs/zh.json";
import zhOvOverview from "@/locales/langs/ov/overview.zh.json";
import { HttpError } from "@utils";
import { useUserStore } from "@stores";
import { OVERVIEW_REFRESH_INTERVAL_MS } from "@/views/ov/overview/constants";
import { extractOverviewErrorMessage } from "@/views/ov/overview/overview-error";
import type { ObserverAggregate, ObserverComponent, OverviewSummary } from "@/api/ov/overview";
import FaJsonPretty from "@/components/display/fa-json-pretty/index.vue";

const mocks = vi.hoisted(() => ({
  summary: vi.fn(),
  observer: vi.fn(),
  observerOne: vi.fn(),
}));

vi.mock("@/api/ov/overview", () => ({
  OVOverviewAPI: {
    summary: mocks.summary,
    observer: mocks.observer,
    observerOne: mocks.observerOne,
  },
  default: {
    summary: mocks.summary,
    observer: mocks.observer,
    observerOne: mocks.observerOne,
  },
}));

import OverviewPage from "@/views/ov/overview/index.vue";

// ---- 夹具（同现网 @mocks/domains/overview 语义） ----

function makeSummary(overrides: Partial<OverviewSummary> = {}): OverviewSummary {
  return {
    tenant_count: 3,
    users_total: 12,
    users_active: 10,
    users_disabled: 2,
    ov_summary: { tenants: 3, users: 12 },
    ov_health: { status: "ok", version: "v1.2.3", latency_ms: 42 },
    ov_error: null,
    ...overrides,
  };
}

function makeComponent(component: string, overrides: Partial<ObserverComponent> = {}): ObserverComponent {
  return { data: { component }, error: null, ...overrides };
}

/** observer 七组件全绿夹具；overrides 覆盖个别组件（如 lock 异常） */
function makeObserver(
  overrides: Record<string, ObserverComponent> = {}
): ObserverAggregate {
  return {
    components: {
      queue: makeComponent("queue"),
      models: makeComponent("models"),
      retrieval: makeComponent("retrieval"),
      system: makeComponent("system"),
      vikingdb: makeComponent("vikingdb"),
      filesystem: makeComponent("filesystem"),
      lock: makeComponent("lock"),
      ...overrides,
    },
  };
}

function envelope(data: unknown) {
  return { data: { code: 0, msg: "成功", data, status_code: 200, success: true } };
}

/** 测试用消息与 `@/locales` 的加载结果一致：两个大文件 + OV 总览域分域文案 */
const zhMessages = { ...zh, ...zhOvOverview };

// ---- 挂载基建 ----

const OV_ME_BASE = {
  id: 1,
  username: "admin",
  role: "admin" as const,
  is_active: true,
  tenant_id: null,
  account_id: null,
  ov_user_id: null,
  ov_role: null,
  has_ov_key: false,
  key_synced_at: null,
  must_change_password: false,
  is_env_admin: false,
};

function setupPinia(role: "admin" | "team_admin"): Pinia {
  const pinia = createPinia();
  setActivePinia(pinia);
  const userStore = useUserStore(pinia);
  // checkPerm 依据：非超管 + 显式权限点集合（对账表 §3.2 第 17–18 行：observer 权限点仅 admin）
  userStore.info = {
    id: role === "admin" ? 1 : 5,
    username: role === "admin" ? "admin" : "boss",
    roles: [],
  };
  userStore.prems =
    role === "admin" ? ["ov:overview:summary", "ov:overview:observer"] : ["ov:overview:summary"];
  userStore.ovMe = { ...OV_ME_BASE, role, id: role === "admin" ? 1 : 5, tenant_id: role === "admin" ? null : 1 };
  return pinia;
}

async function createTestRouter(): Promise<Router> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: ["/overview", "/browse/resources", "/browse/skills", "/browse/sessions", "/browse/search"].map(
      (path) => ({ path, component: { template: "<div />" } })
    ),
  });
  // isReady() 只在首次导航完成后 resolve，须先 push 初始路由（同 M13a/M13c spec 口径）
  router.push("/overview");
  await router.isReady();
  return router;
}

/** 挂载总览页（不在此处 flush：真实时钟用例跟 flushAll()，假定时器用例跟 advanceTimersByTimeAsync） */
async function mountOverview(
  role: "admin" | "team_admin" = "admin"
): Promise<{ wrapper: VueWrapper; router: Router }> {
  const pinia = setupPinia(role);
  const router = await createTestRouter();
  const i18n = createI18n({
    legacy: false,
    locale: "zh",
    fallbackLocale: "zh",
    messages: { zh: zhMessages },
  });
  const wrapper = mount(OverviewPage, {
    global: { plugins: [pinia, i18n, router], stubs: { transition: false } },
    attachTo: document.body,
  });
  mounted.push(wrapper);
  return { wrapper, router };
}

/** 真实时钟下的异步刷新（flushPromises 以 setTimeout(0) 驱动） */
async function flushAll(): Promise<void> {
  await flushPromises();
  await flushPromises();
}

/** attachTo 挂载的 wrapper 须显式卸载，避免 DOM 在用例间残留 */
const mounted: VueWrapper[] = [];
afterEach(() => {
  while (mounted.length) mounted.pop()?.unmount();
  document.body.innerHTML = "";
  vi.useRealTimers();
});

beforeEach(() => {
  mocks.summary.mockReset();
  mocks.observer.mockReset();
  mocks.observerOne.mockReset();
  localStorage.clear();
  sessionStorage.clear();
  // 默认替身响应（各用例可覆写）；observerOne 回显组件名。
  // 契约 #34：信封 data 为 ObserverComponentOut 包装（{ data, error }），内层 data 才是原始 JSON，
  // 与 ov-overview-api.spec.ts 的夹具口径一致。
  mocks.summary.mockResolvedValue(envelope(makeSummary()));
  mocks.observer.mockResolvedValue(envelope(makeObserver()));
  mocks.observerOne.mockImplementation((component: string) =>
    Promise.resolve(envelope({ data: { component, status: "ok" }, error: null }))
  );
});

// ---- 定位辅助 ----

/** 按可见文案定位按钮（现网以可访问名定位，意图不变） */
function findButton(wrapper: VueWrapper, text: string) {
  const button = wrapper.findAll("button").find((b) => b.text().trim() === text);
  expect(button, `找不到按钮「${text}」`).toBeDefined();
  return button!;
}

/** 文本精确等于的元素集合（现网 getByText 全字匹配语义；父元素拼接文本不算）。
 *  EP 组件（ElTag / ElAlert 等）包裹层与内容层同文，仅保留最内层计数。 */
function findExactTexts(wrapper: VueWrapper, text: string) {
  const all = wrapper.findAll("*").filter((el) => el.text().trim() === text);
  return all.filter((el) => el.findAll("*").filter((c) => c.text().trim() === text).length === 0);
}

function expectExactText(wrapper: VueWrapper, text: string, count = 1) {
  const found = findExactTexts(wrapper, text);
  expect(found, `文本「${text}」应出现 ${count} 次，实为 ${found.length}`).toHaveLength(count);
}

/** KPI / 健康统计卡的数值集合（StatisticCard 的 .stat-value） */
function statValues(wrapper: VueWrapper): string[] {
  return wrapper.findAll(".stat-value").map((el) => el.text().trim());
}

function statTitles(wrapper: VueWrapper): string[] {
  return wrapper.findAll(".stat-title").map((el) => el.text().trim());
}

function tagsOf(wrapper: VueWrapper, text: string) {
  return wrapper.findAll(".el-tag").filter((t) => t.text().trim() === text);
}

/** 当前打开（可见）的抽屉：关闭的抽屉 overlay 为 display:none，仍挂载但不可见 */
function openDrawers(wrapper: VueWrapper) {
  return wrapper.findAll(".el-drawer").filter((d) => d.isVisible());
}

// ---- 用例 ----

describe("总览页（/overview）", () => {
  it("admin 四张 KPI 卡数值正确，健康卡「已连接」且字段齐备，observer 七卡全绿", async () => {
    mocks.summary.mockResolvedValue(
      envelope(
        makeSummary({
          tenant_count: 7,
          users_total: 30,
          users_active: 24,
          users_disabled: 6,
          ov_health: { status: "ok", version: "v9.9.9", latency_ms: 88 },
        })
      )
    );
    const { wrapper } = await mountOverview("admin");
    await flushAll();

    expect(statTitles(wrapper)).toEqual(
      expect.arrayContaining(["团队数", "用户总数", "启用", "禁用"])
    );
    expect(statValues(wrapper)).toEqual(expect.arrayContaining(["7", "30", "24", "6"]));

    expectExactText(wrapper, "已连接");
    expect(statTitles(wrapper)).toEqual(expect.arrayContaining(["状态", "版本", "延迟"]));
    expect(statValues(wrapper)).toEqual(expect.arrayContaining(["ok", "v9.9.9", "88 ms"]));

    // 七组件卡：中文名 + 原始 key，全部「正常」
    for (const label of ["队列", "模型", "检索", "系统", "VikingDB", "文件系统", "锁"]) {
      expectExactText(wrapper, label);
    }
    expectExactText(wrapper, "vikingdb");
    expect(tagsOf(wrapper, "正常")).toHaveLength(7);
    expectExactText(wrapper, "数据每 30 秒自动刷新");
    findButton(wrapper, "刷新");
    // KPI 四卡由 summary 接口驱动，observer 聚合接口各一次
    expect(mocks.summary).toHaveBeenCalledTimes(1);
    expect(mocks.observer).toHaveBeenCalledTimes(1);
  });

  it("observer 卡点击打开 JSON 抽屉：调 observerOne 展示该组件原始 JSON", async () => {
    // 契约 #34 信封：data 为 ObserverComponentOut 包装，抽屉展示内层 data
    mocks.observerOne.mockResolvedValue(
      envelope({ data: { component: "queue", status: "ok" }, error: null })
    );
    const { wrapper } = await mountOverview("admin");
    await flushAll();

    const card = wrapper.find('[data-testid="observer-card-queue"]');
    expect(card.exists()).toBe(true);
    await card.trigger("click");
    await flushAll();

    expect(mocks.observerOne).toHaveBeenCalledTimes(1);
    expect(mocks.observerOne).toHaveBeenCalledWith("queue");

    const drawers = openDrawers(wrapper);
    expect(drawers).toHaveLength(1);
    const drawer = drawers[0]!;
    expect(drawer.find(".el-drawer__header").text()).toContain("Observer · queue");

    const jsonPretty = wrapper.findComponent(FaJsonPretty);
    expect(jsonPretty.exists()).toBe(true);
    expect(jsonPretty.props("value")).toEqual({ component: "queue", status: "ok" });
    expect(drawer.text()).toContain("queue");
  });

  it("observer 单组件请求失败（error 非空）→ 抽屉内呈错误 Alert，不渲染原始 JSON", async () => {
    mocks.observerOne.mockResolvedValue(
      envelope({ data: null, error: "锁服务超时" })
    );
    const { wrapper } = await mountOverview("admin");
    await flushAll();

    await wrapper.find('[data-testid="observer-card-lock"]').trigger("click");
    await flushAll();

    expect(mocks.observerOne).toHaveBeenCalledTimes(1);
    expect(mocks.observerOne).toHaveBeenCalledWith("lock");

    const drawers = openDrawers(wrapper);
    expect(drawers).toHaveLength(1);
    const alert = drawers[0]!.find(".el-alert");
    expect(alert.exists()).toBe(true);
    expect(alert.text()).toContain("锁服务超时");
    // 错误分支不渲染 FaJsonPretty 原文
    expect(drawers[0]!.findComponent(FaJsonPretty).exists()).toBe(false);
  });

  it("OV 摘要卡「原始 JSON」按钮打开抽屉展示 ov_summary", async () => {
    const { wrapper } = await mountOverview("admin");
    await flushAll();

    await findButton(wrapper, "原始 JSON").trigger("click");
    await flushAll();

    const drawers = openDrawers(wrapper);
    expect(drawers).toHaveLength(1);
    const drawer = drawers[0]!;
    expect(drawer.find(".el-drawer__header").text()).toContain("OV 摘要原始 JSON");

    const jsonPretty = wrapper.findComponent(FaJsonPretty);
    expect(jsonPretty.exists()).toBe(true);
    expect(jsonPretty.props("value")).toEqual({ tenants: 3, users: 12 });
    // 现网断言 `"tenants": 3` 的意图：摘要原文可见
    expect(drawer.text()).toContain("tenants");
    expect(drawer.text()).toContain("3");
  });

  it("observer 单组件异常：红「异常」Tag + Tooltip 错误信息，其余六卡正常", async () => {
    mocks.observer.mockResolvedValue(
      envelope(makeObserver({ lock: makeComponent("lock", { data: null, error: "锁服务超时" }) }))
    );
    const { wrapper } = await mountOverview("admin");
    await flushAll();

    expectExactText(wrapper, "队列");
    expectExactText(wrapper, "异常");
    expect(tagsOf(wrapper, "正常")).toHaveLength(6);

    // Tooltip：锁卡内的「异常」Tag 由 ElTooltip 包裹，content 即单组件错误信息。
    // 注：jsdom 下 EP Tooltip 的真实悬停展开不稳定（4 次运行 1 次不展开，悬浮打开属
    // EP 自身机制），故按页面职责断言接线：tooltip 包裹 + content 指向错误原文。
    const lockCard = wrapper.find('[data-testid="observer-card-lock"]');
    expect(lockCard.exists()).toBe(true);
    const tooltip = lockCard.findComponent({ name: "ElTooltip" });
    expect(tooltip.exists()).toBe(true);
    expect(tooltip.props("content")).toBe("锁服务超时");
  });

  it("OV 分节降级（ov_error 非空）：KPI 照常渲染，「OV 未连接」+ 错误文案，健康字段显 —，不白屏", async () => {
    mocks.summary.mockResolvedValue(
      envelope(
        makeSummary({
          ov_summary: null,
          ov_health: null,
          ov_error: "OpenViking 连接失败（503）",
        })
      )
    );
    const { wrapper } = await mountOverview("admin");
    await flushAll();

    expectExactText(wrapper, "OV 未连接");
    expectExactText(wrapper, "OpenViking 连接失败（503）");
    // 本地 KPI 不受 OV 故障影响
    expect(statTitles(wrapper)).toEqual(expect.arrayContaining(["团队数"]));
    expect(statValues(wrapper)).toEqual(expect.arrayContaining(["3", "12"]));
    // ov_health null → 状态/版本/延迟全部占位
    expect(statValues(wrapper).filter((v) => v === "—")).toHaveLength(3);
    // OV 摘要降级为不可用占位
    expectExactText(wrapper, "OV 摘要暂不可用");
    expect(wrapper.findAll("button").some((b) => b.text().trim() === "原始 JSON")).toBe(false);
    // 页面不白屏：标题仍在
    expectExactText(wrapper, "总览看板");
  });

  it("summary 端点 502：显式错误 Alert + 重试，页面壳不白屏，observer 查询独立不受影响", async () => {
    // 注入须晚于 beforeEach 的默认替身（默认替身会清掉本用例的错误注入，同现网先例）
    mocks.summary.mockRejectedValue(new HttpError("OV 网关错误", 502));
    const { wrapper } = await mountOverview("admin");
    await flushAll();

    expectExactText(wrapper, "OV 网关错误");
    expect(wrapper.find('[data-testid="summary-retry"]').exists()).toBe(true);
    // 页面壳未白屏：页标题仍在
    expectExactText(wrapper, "总览看板");
    // observer 是独立接口，照常渲染
    expectExactText(wrapper, "队列");
    expect(tagsOf(wrapper, "正常")).toHaveLength(7);
    expect(mocks.observer).toHaveBeenCalledTimes(1);

    // 重试后恢复
    mocks.summary.mockResolvedValue(envelope(makeSummary()));
    await wrapper.find('[data-testid="summary-retry"]').trigger("click");
    await flushAll();
    expect(wrapper.findAll(".el-alert").length).toBe(0);
    expect(statTitles(wrapper)).toEqual(expect.arrayContaining(["团队数"]));
  });

  it("team_admin 三卡（无团队数卡）、无 OV 摘要卡与 observer 区，且不发起 observer 请求", async () => {
    mocks.summary.mockResolvedValue(envelope(makeSummary({ tenant_count: null, ov_summary: null })));
    const { wrapper } = await mountOverview("team_admin");
    await flushAll();

    expectExactText(wrapper, "本团队用户总数");
    expect(statValues(wrapper)).toEqual(expect.arrayContaining(["12", "10", "2"]));

    expectExactText(wrapper, "团队数", 0);
    expectExactText(wrapper, "OV 摘要", 0);
    expectExactText(wrapper, "OV Observer 组件", 0);

    // enabled=false 语义：聚合请求从未发出（权限收窄是后端职责，前端不发起是双保险）
    expect(mocks.summary).toHaveBeenCalledTimes(1);
    expect(mocks.observer).not.toHaveBeenCalled();
    expect(mocks.observerOne).not.toHaveBeenCalled();
  });

  it("自动刷新：30s 轮询使 summary 与 observer 各发出第二次请求", async () => {
    // 钉法说明：以 Vitest 假定时器真实推进 30s 验证轮询生效（比断言常量存在更强——
    // 直接证明第二次网络请求发生）。推进量用字面量 31_000（同现网），把「30s」这一
    // 行为契约钉死，不随页面常量变化而自证。
    vi.useFakeTimers();
    expect(OVERVIEW_REFRESH_INTERVAL_MS).toBe(30_000);
    const { wrapper } = await mountOverview("admin");

    // 初始请求经两轮假时钟推进刷出（flushPromises 在假时钟下不推进）
    await vi.advanceTimersByTimeAsync(0);
    await vi.advanceTimersByTimeAsync(50);
    expect(mocks.summary).toHaveBeenCalledTimes(1);
    expect(mocks.observer).toHaveBeenCalledTimes(1);

    await vi.advanceTimersByTimeAsync(31_000);
    expect(mocks.summary).toHaveBeenCalledTimes(2);
    expect(mocks.observer).toHaveBeenCalledTimes(2);
    wrapper.unmount();
    mounted.length = 0;
  });
});

describe("总览页 · BRW 数据看板入口", () => {
  it.each([
    ["资源浏览", "/browse/resources"],
    ["Skills", "/browse/skills"],
    ["会话记录", "/browse/sessions"],
    ["数据检索", "/browse/search"],
  ])("admin 快捷入口「%s」SPA 跳转到 %s", async (label, path) => {
    const { wrapper, router } = await mountOverview("admin");
    await flushAll();

    expectExactText(wrapper, "数据看板入口");
    await findButton(wrapper, label).trigger("click");
    await flushAll();

    expect(router.currentRoute.value.path).toBe(path);
  });

  it("observer 七卡与 OV 摘要卡各带「查看资源」入口，点击跳转资源浏览页且不打开 JSON 抽屉", async () => {
    const { wrapper, router } = await mountOverview("admin");
    await flushAll();

    // OV 摘要卡 1 + observer 七卡 7。
    const viewButtons = wrapper.findAll("button").filter((b) => b.text().trim() === "查看资源");
    expect(viewButtons).toHaveLength(8);

    // 点击 observer 卡的入口（阻止冒泡生效：不触发整卡的原始 JSON 抽屉，也不发单组件请求）
    await wrapper.find('[data-testid="observer-browse-lock"]').trigger("click");
    await flushAll();

    expect(router.currentRoute.value.path).toBe("/browse/resources");
    expect(mocks.observerOne).not.toHaveBeenCalled();
    expect(openDrawers(wrapper)).toHaveLength(0);
  });

  it("team_admin 可见四个快捷入口，但不渲染 observer/OV 摘要「查看资源」入口", async () => {
    const { wrapper } = await mountOverview("team_admin");
    await flushAll();

    expectExactText(wrapper, "数据看板入口");
    for (const label of ["资源浏览", "Skills", "会话记录", "数据检索"]) {
      findButton(wrapper, label);
    }
    // 无 observer 聚合区与 OV 摘要卡 → 无「查看资源」按钮。
    expect(wrapper.findAll("button").filter((b) => b.text().trim() === "查看资源")).toHaveLength(0);
  });
});

describe("总览页 · 加载分支与错误提取", () => {
  it("summary 首次加载中呈 v-loading 遮罩且不渲染 KPI，数据到达后恢复", async () => {
    // 假时钟推进：EP v-loading 关闭走 Transition afterLeave + 400ms 兜底定时器，
    // flushPromises（setTimeout 0）推不动，须用假时钟真实推进（同轮询用例口径）
    vi.useFakeTimers();
    let resolveSummary!: (value: unknown) => void;
    mocks.summary.mockReturnValue(
      new Promise((resolve) => {
        resolveSummary = resolve;
      })
    );
    const { wrapper } = await mountOverview("admin");
    // 一轮假时钟：v-loading 遮罩创建（service 在 nextTick 置 visible）；summary 仍挂起
    await vi.advanceTimersByTimeAsync(0);

    // 请求在途：loading 遮罩可见、无 KPI 内容（同 react-query 首次 isLoading 语义）
    const mask = wrapper.find(".el-loading-mask");
    expect(mask.exists()).toBe(true);
    expect(mask.isVisible()).toBe(true);
    expect(wrapper.findAll(".stat-title")).toHaveLength(0);

    resolveSummary(envelope(makeSummary()));
    // 关闭路径：Transition leave 的 after-leave 兜底 + close() 的 400ms afterLeaveTimer
    await vi.advanceTimersByTimeAsync(0);
    await vi.advanceTimersByTimeAsync(400);
    expect(wrapper.find(".el-loading-mask").exists()).toBe(false);
    expect(statTitles(wrapper)).toEqual(expect.arrayContaining(["团队数"]));
  });

  it("extractOverviewErrorMessage：HttpError / Error / 信封形状 / 其他值 四类出口", () => {
    // HTTP 层错误：HttpError.message 即后端 msg 原文
    expect(extractOverviewErrorMessage(new HttpError("OV 网关错误", 502))).toBe("OV 网关错误");
    // 普通 Error 兜底
    expect(extractOverviewErrorMessage(new Error("boom"))).toBe("boom");
    // 信封形状拒绝值（HTTP 200 业务错误分支，信封在 error.data）
    expect(
      extractOverviewErrorMessage({
        data: { code: 1, msg: "业务失败", data: null, status_code: 200, success: false },
      })
    ).toBe("业务失败");
    // 其他值 → String(error)，避免 [object Object]
    expect(extractOverviewErrorMessage("weird")).toBe("weird");
    expect(extractOverviewErrorMessage(null)).toBe("null");
  });
});
