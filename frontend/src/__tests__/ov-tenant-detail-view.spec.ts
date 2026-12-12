/**
 * 团队详情页（/tenants/:id）单元测试 —— 移植现网 TenantDetailPage.test.tsx 的 7 个用例
 *
 * 接口模块用 `vi.mock` 替身（DEC-052），断言渲染内容、请求参数、弹窗开关、提示文案与错误展示。
 */
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { createI18n } from "vue-i18n";
import { createMemoryHistory, createRouter, type Router } from "vue-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ElLoadingDirective } from "element-plus";
import zh from "@/locales/langs/zh.json";
import zhOvTenant from "@/locales/langs/ov/tenant.zh.json";
import { HttpError } from "@utils/http";

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  update: vi.fn(),
  useWorktabStore: vi.fn(),
  updateTabTitle: vi.fn(),
}));

vi.mock("@/api/ov/tenant", () => ({
  default: {
    get: mocks.get,
    update: mocks.update,
  },
}));

// 详情页通过 worktab store 的 updateTabTitle 把标签页标题改成团队显示名或 ID
vi.mock("@stores", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@stores")>();
  return {
    ...actual,
    useWorktabStore: mocks.useWorktabStore,
  };
});

vi.mock("@/router", () => ({
  router: {
    currentRoute: { value: { path: "/tenants/1", fullPath: "/tenants/1" } },
    push: vi.fn(),
    replace: vi.fn(),
    resolve: vi.fn((p: string) => ({ path: p, query: {} })),
  },
  IframeRouteManager: { getInstance: () => ({ save: vi.fn(), clear: vi.fn() }) },
}));

vi.mock("@/router/routes", () => ({
  ROOT_LAYOUT_ROUTE_NAME: "RootLayout",
  CHANGE_PASSWORD_PATH: "/change-password",
  CHANGE_PASSWORD_ROUTE_NAME: "ChangePassword",
  ROUTE_PATH_LOGIN_ALT: "/auth/login",
  HOME_MENU_META: { title: "menus.home.title" },
  ROUTE_COMPONENT_LAYOUT: "/index/index",
  IframeRouteManager: { getInstance: () => ({ save: vi.fn(), clear: vi.fn() }) },
  staticRoutes: [],
}));

vi.mock("element-plus", async (importOriginal) => {
  const actual = await importOriginal<typeof import("element-plus")>();
  return {
    ...actual,
    ElMessage: {
      ...actual.ElMessage,
      success: vi.fn(),
      warning: vi.fn(),
      error: vi.fn(),
    },
  };
});

import TenantDetailView from "@/views/ov/tenant/detail.vue";
import { useUserStore } from "@stores";
import type { OVTenantDetail, OVTenantListItem } from "@/api/ov/tenant";

// ────────────── 夹具（照现网 mocks/domains/tenants.ts 的形状） ──────────────

function makeTenant(overrides: Partial<OVTenantListItem> = {}): OVTenantListItem {
  return {
    id: 1,
    account_id: "acme",
    display_name: "Acme 团队",
    remark: null,
    admin_user_id: "boss",
    user_count: 3,
    synced_at: "2026-10-29T08:00:00Z",
    created_at: "2026-10-20T03:24:15Z",
    ...overrides,
  };
}

function makeTenantDetail(overrides: Partial<OVTenantDetail> = {}): OVTenantDetail {
  return {
    ...makeTenant(),
    ov_account: { account_id: "acme", users_count: 3, status: "active" },
    configuration: { memory: { enabled: true }, version: 9 },
    settings: { theme: "default" },
    ov_error: null,
    ...overrides,
  };
}

function detailResponse(detail: OVTenantDetail) {
  return { data: { code: 0, msg: "成功", data: detail, status_code: 200, success: true } };
}

const ALL_TENANT_PREMS = ["ov:tenant:query", "ov:tenant:create", "ov:tenant:update", "ov:tenant:delete", "ov:tenant:sync"];

const zhMessages = { ...zh, ...zhOvTenant };

async function mountDetail(
  path = "/tenants/1",
  prems: string[] = ALL_TENANT_PREMS
): Promise<{ wrapper: VueWrapper; router: Router }> {
  const pinia = createPinia();
  setActivePinia(pinia);
  const userStore = useUserStore(pinia);
  userStore.info = { username: "boss", is_superuser: false } as never;
  userStore.prems = prems;

  mocks.useWorktabStore.mockReset();
  mocks.useWorktabStore.mockImplementation(() => ({ updateTabTitle: mocks.updateTabTitle }));

  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/tenants", component: { template: "<div />" } },
      { path: "/tenants/:id", component: { template: "<div />" } },
      { path: "/users", component: { template: "<div />" } },
    ],
  });
  router.push(path);
  await router.isReady();

  const i18n = createI18n({
    legacy: false,
    locale: "zh",
    fallbackLocale: "zh",
    messages: { zh: zhMessages },
  });

  const wrapper = mount(TenantDetailView, {
    attachTo: document.body,
    global: {
      plugins: [pinia, i18n, router],
      directives: { loading: ElLoadingDirective },
      stubs: { transition: false },
    },
  });
  await flushPromises();
  return { wrapper, router };
}

type DetailViewWrapper = Awaited<ReturnType<typeof mountDetail>>["wrapper"];

beforeEach(() => {
  mocks.get.mockReset();
  mocks.update.mockReset();
  mocks.updateTabTitle.mockClear();
});

describe("团队详情页（/tenants/:id）", () => {
  it("渲染本地字段与三个 OV 信息区", async () => {
    mocks.get.mockResolvedValue(detailResponse(makeTenantDetail({ remark: "重点客户" })));
    const { wrapper } = await mountDetail();

    expect(wrapper.text()).toContain("acme");
    expect(wrapper.text()).toContain("Acme 团队");
    expect(wrapper.text()).toContain("重点客户");
    expect(wrapper.text()).toContain("账户信息");
    expect(wrapper.text()).toContain("账户配置");
    expect(wrapper.text()).toContain("账户设置");
    expect(wrapper.text()).not.toContain("OpenViking 信息获取失败");
    // 本地字段与时间
    expect(wrapper.text()).toContain("2026-10-20 03:24");
    expect(wrapper.text()).toContain("2026-10-29 08:00");
    // 标签页标题更新为团队显示名
    expect(mocks.updateTabTitle).toHaveBeenCalledWith("/tenants/1", "Acme 团队");
    // 面包屑 / 浏览器标题取自匹配记录的 meta.title（下一次导航生效）
    expect((wrapper.vm.$route as { matched: { meta: { title?: string } }[] }).matched.at(-1)!.meta.title).toBe("Acme 团队");
  });

  it("显示名为空时标签页标题回退为本地数字 ID，不落 OV account_id", async () => {
    // worktab store 整体持久化到 localStorage，account_id 是硬约束禁止落盘的敏感字段
    mocks.get.mockResolvedValue(
      detailResponse(makeTenantDetail({ id: 2, account_id: "globex", display_name: null }))
    );
    await mountDetail("/tenants/2");

    expect(mocks.updateTabTitle).toHaveBeenCalledWith("/tenants/2", "2");
  });

  it("查看原始 JSON 抽屉展示后端对象原文", async () => {
    mocks.get.mockResolvedValue(detailResponse(makeTenantDetail()));
    const { wrapper } = await mountDetail();

    const buttons = wrapper
      .findAll("button")
      .filter((b) => b.text().includes("查看原始 JSON"));
    expect(buttons.length).toBe(3);
    // 点第二个区块（账户配置）的按钮
    await buttons[1]!.trigger("click");
    await flushPromises();

    const drawer = wrapper.find(".el-drawer");
    expect(drawer.exists()).toBe(true);
    expect(drawer.text()).toContain('"enabled": true');
    expect(drawer.text()).toContain('"version": 9');
  });

  it("OV 部分失败时 200 降级：横幅 + null 区占位，其余区域照常", async () => {
    mocks.get.mockResolvedValue(
      detailResponse(makeTenantDetail({ ov_error: "upstream down", configuration: null, settings: null }))
    );
    const { wrapper } = await mountDetail();

    expect(wrapper.text()).toContain("OpenViking 信息获取失败：upstream down");
    const empties = wrapper.findAll(".el-empty__description").filter((e) =>
      e.text().includes("OpenViking 信息暂不可用")
    );
    expect(empties).toHaveLength(2);
    expect(wrapper.text()).toContain("账户信息");
    // 失败区块不提供查看原始 JSON 入口，正常区块保留
    const buttons = wrapper
      .findAll("button")
      .filter((b) => b.text().includes("查看原始 JSON"));
    expect(buttons.length).toBe(1);
  });

  it("团队不存在时显示 404 结果", async () => {
    mocks.get.mockRejectedValue(new HttpError("团队不存在", 404));
    const { wrapper } = await mountDetail("/tenants/999");

    await vi.waitFor(() => {
      expect(wrapper.text()).toContain("团队不存在");
    });
    expect(wrapper.text()).toContain("该团队可能已被删除");
    const backButton = wrapper.findAll("button").find((b) => b.text().includes("返回团队列表"));
    expect(backButton, "应存在返回团队列表按钮").toBeDefined();
  });

  it("编辑显示名与备注提交 PATCH，成功后页面刷新", async () => {
    mocks.get
      .mockResolvedValueOnce(detailResponse(makeTenantDetail({ remark: "重点客户" })))
      .mockResolvedValueOnce(
        detailResponse(makeTenantDetail({ remark: "重点客户", display_name: "Acme 中国" }))
      );
    mocks.update.mockResolvedValue({ data: { code: 0, msg: "成功", data: {}, status_code: 200, success: true } });
    const { wrapper } = await mountDetail();

    const editButton = wrapper.findAll("button").find((b) => b.text().includes("编辑"));
    expect(editButton, "应存在编辑按钮").toBeDefined();
    await editButton!.trigger("click");
    await flushPromises();

    expect(wrapper.text()).toContain("编辑团队 · acme");
    const nameInput = wrapper.find("input[data-testid='edit-display-name']");
    expect((nameInput.element as HTMLInputElement).value).toBe("Acme 团队");
    await nameInput.setValue("Acme 中国");
    const saveButton = wrapper.findAll("button").find((b) => b.text() === "保存");
    expect(saveButton, "应存在保存按钮").toBeDefined();
    await saveButton!.trigger("click");
    await flushPromises();

    expect(mocks.update).toHaveBeenCalledTimes(1);
    expect(mocks.update).toHaveBeenCalledWith(1, { display_name: "Acme 中国", remark: "重点客户" });
    // 弹窗关闭且页面重新拉取详情，展示新显示名
    await vi.waitFor(() => {
      expect(wrapper.find("input[data-testid='edit-display-name']").exists()).toBe(false);
    });
    expect(mocks.get).toHaveBeenCalledTimes(2);
    expect(wrapper.text()).toContain("Acme 中国");
  });

  it("备注留空时不发送该字段（后端 null 语义为不变）", async () => {
    mocks.get
      .mockResolvedValueOnce(detailResponse(makeTenantDetail({ remark: "重点客户" })))
      .mockResolvedValueOnce(detailResponse(makeTenantDetail({ remark: null })));
    mocks.update.mockResolvedValue({ data: { code: 0, msg: "成功", data: {}, status_code: 200, success: true } });
    const { wrapper } = await mountDetail();

    const editButton = wrapper.findAll("button").find((b) => b.text().includes("编辑"));
    await editButton!.trigger("click");
    await flushPromises();

    const remarkInput = wrapper.find("textarea[data-testid='edit-remark']");
    expect((remarkInput.element as HTMLTextAreaElement).value).toBe("重点客户");
    await remarkInput.setValue("");
    const saveButton = wrapper.findAll("button").find((b) => b.text() === "保存");
    await saveButton!.trigger("click");
    await flushPromises();

    expect(mocks.update).toHaveBeenCalledTimes(1);
    const body = mocks.update.mock.calls[0]![1] as Record<string, unknown>;
    expect(body).not.toHaveProperty("remark");
    expect(body).toEqual({ display_name: "Acme 团队" });
  });

  it("提供跳转到本团队用户列表的入口", async () => {
    mocks.get.mockResolvedValue(detailResponse(makeTenantDetail()));
    const { wrapper } = await mountDetail();

    const link = wrapper.findAll("a").find((a) => a.text().includes("查看团队用户"));
    expect(link, "应存在查看团队用户链接").toBeDefined();
    expect(link!.attributes("href")).toBe("/users?tenant_id=1");
  });
});
