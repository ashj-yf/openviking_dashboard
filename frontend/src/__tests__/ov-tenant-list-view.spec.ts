/**
 * 团队列表页（/tenants）单元测试 —— 移植现网 TenantListPage.test.tsx 的 13 个用例
 *
 * 接口模块用 `vi.mock` 替身（DEC-052），断言调用参数、弹窗开关、提示文案与错误展示；
 * 文案与现网原文逐字一致（ovTenant 命名空间）。
 */
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { createI18n } from "vue-i18n";
import { createMemoryHistory, createRouter, type Router } from "vue-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ElLoadingDirective } from "element-plus";
import zh from "@/locales/langs/zh.json";
import zhOvTenant from "@/locales/langs/ov/tenant.zh.json";
import { HttpError } from "@utils/http";

const mocks = vi.hoisted(() => ({
  list: vi.fn(),
  create: vi.fn(),
  get: vi.fn(),
  update: vi.fn(),
  remove: vi.fn(),
  sync: vi.fn(),
  messageSuccess: vi.fn(),
  messageWarning: vi.fn(),
  messageError: vi.fn(),
}));

vi.mock("@/api/ov/tenant", () => ({
  default: {
    list: mocks.list,
    create: mocks.create,
    get: mocks.get,
    update: mocks.update,
    remove: mocks.remove,
    sync: mocks.sync,
  },
}));

vi.mock("@/router", () => ({
  router: {
    currentRoute: { value: { path: "/tenants", fullPath: "/tenants" } },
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
      success: mocks.messageSuccess,
      warning: mocks.messageWarning,
      error: mocks.messageError,
    },
  };
});

import TenantListView from "@/views/ov/tenant/index.vue";
import { useUserStore } from "@stores";
import type { OVTenantListItem, OVTenantCreated, OVTenantSyncReport } from "@/api/ov/tenant";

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

function makeCreated(overrides: Partial<OVTenantCreated> = {}): OVTenantCreated {
  return {
    id: 20,
    account_id: "newco",
    admin_user_id: "newboss",
    team_admin_id: 21,
    team_admin_username: "newboss",
    key_provisioned: true,
    ...overrides,
  };
}

function makeSyncReport(overrides: Partial<OVTenantSyncReport> = {}): OVTenantSyncReport {
  return {
    account_id: "acme",
    ov_user_count: 5,
    local_user_count: 3,
    matched: 3,
    missing_local: [{ ov_user_id: "carol", ov_role: "user", username: null }],
    extra_local: [],
    synced_at: "2026-10-29T09:00:00Z",
    ...overrides,
  };
}

function listResponse(rows: OVTenantListItem[]) {
  return { data: { code: 0, msg: "成功", data: rows, status_code: 200, success: true } };
}

function createdResponse(payload: OVTenantCreated) {
  return { data: { code: 0, msg: "成功", data: payload, status_code: 201, success: true } };
}

function reportResponse(report: OVTenantSyncReport) {
  return { data: { code: 0, msg: "成功", data: report, status_code: 200, success: true } };
}

function removeResponse() {
  return { data: { code: 0, msg: "成功", data: null, status_code: 200, success: true } };
}

/** 平台管理员的按钮级权限点（对账表 §3.2 第 1–5 条） */
const ALL_TENANT_PREMS = [
  "ov:tenant:query",
  "ov:tenant:create",
  "ov:tenant:update",
  "ov:tenant:delete",
  "ov:tenant:sync",
];

const zhMessages = { ...zh, ...zhOvTenant };

async function mountList(prems: string[] = ALL_TENANT_PREMS): Promise<{
  wrapper: VueWrapper;
  router: Router;
}> {
  const pinia = createPinia();
  setActivePinia(pinia);
  const userStore = useUserStore(pinia);
  userStore.info = { username: "boss", is_superuser: false } as never;
  userStore.prems = prems;

  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/tenants", component: { template: "<div />" } },
      { path: "/tenants/:id", component: { template: "<div />" } },
      { path: "/users", component: { template: "<div />" } },
    ],
  });
  router.push("/tenants");
  await router.isReady();

  const i18n = createI18n({
    legacy: false,
    locale: "zh",
    fallbackLocale: "zh",
    messages: { zh: zhMessages },
  });

  const wrapper = mount(TenantListView, {
    // attachTo 让 jsdom 把组件挂进真实文档树：脱离文档树时 VTU isVisible 与
    // Element Plus 的过渡钩子（destroy-on-close 等）行为不可靠
    attachTo: document.body,
    global: {
      plugins: [pinia, i18n, router],
      directives: { loading: ElLoadingDirective },
      // 不 stub transition：EP 弹窗的 destroy-on-close 依赖 after-leave 钩子；
      // 也不 stub teleport（stub 会打断过渡钩子，且 EP 弹窗默认不 appendToBody，本就内联渲染）
      stubs: { transition: false },
    },
  });
  await flushPromises();
  return { wrapper, router };
}

type ListViewWrapper = Awaited<ReturnType<typeof mountList>>["wrapper"];

/** 找到文本包含指定内容的表格行 */
function findRow(wrapper: ListViewWrapper, text: string) {
  const row = wrapper.findAll(".el-table__row").find((r) => r.text().includes(text));
  expect(row, `应存在包含 ${text} 的表格行`).toBeDefined();
  return row!;
}

/** 点击行内指定文案的按钮 */
async function clickRowButton(wrapper: ListViewWrapper, rowText: string, buttonText: string) {
  const row = findRow(wrapper, rowText);
  const button = row.findAll("button").find((b) => b.text().includes(buttonText));
  expect(button, `行内应存在按钮 ${buttonText}`).toBeDefined();
  await button!.trigger("click");
  await flushPromises();
}

/** 打开创建弹窗并返回弹窗查询域（已断言弹窗出现） */
async function openCreateModal(wrapper: ListViewWrapper) {
  const createButton = wrapper
    .findAll("button")
    .find((b) => b.text().includes("新建团队"));
  expect(createButton, "应存在新建团队按钮").toBeDefined();
  await createButton!.trigger("click");
  await flushPromises();
}

async function fillCreateForm(wrapper: ListViewWrapper, overrides: Record<string, string> = {}) {
  const values: Record<string, string> = {
    accountId: "newco",
    adminOvId: "newboss",
    adminUsername: "newboss",
    adminPassword: "Newboss#2026",
    ...overrides,
  };
  await wrapper.find("input[data-testid='create-account-id']").setValue(values.accountId!);
  await wrapper.find("input[data-testid='create-admin-ov-id']").setValue(values.adminOvId!);
  await wrapper.find("input[data-testid='create-admin-username']").setValue(values.adminUsername!);
  await wrapper
    .find("input[data-testid='create-admin-password']")
    .setValue(values.adminPassword!);
}

async function clickCreateOk(wrapper: ListViewWrapper) {
  const okButton = wrapper.findAll("button").find((b) => b.text() === "创建");
  expect(okButton, "应存在创建按钮").toBeDefined();
  await okButton!.trigger("click");
  await flushPromises();
}

beforeEach(() => {
  mocks.list.mockReset();
  mocks.create.mockReset();
  mocks.get.mockReset();
  mocks.update.mockReset();
  mocks.remove.mockReset();
  mocks.sync.mockReset();
  mocks.messageSuccess.mockClear();
  mocks.messageWarning.mockClear();
  mocks.messageError.mockClear();
});

// 防抖用例会临时开启 fake timers；无论用例成败都复位真实时钟，避免假时钟泄漏到后续用例。
afterEach(() => {
  vi.useRealTimers();
});

describe("团队列表页（/tenants）", () => {
  it("渲染团队列：账户 ID、显示名、初始管理员、用户数与创建时间", async () => {
    mocks.list.mockResolvedValue(
      listResponse([
        makeTenant({
          id: 1,
          account_id: "acme",
          display_name: "Acme 团队",
          admin_user_id: "boss",
          user_count: 3,
          created_at: "2026-10-20T03:24:15Z",
        }),
        makeTenant({
          id: 2,
          account_id: "globex",
          display_name: null,
          admin_user_id: "admin2",
          user_count: 0,
          created_at: null,
        }),
      ]),
    );
    const { wrapper } = await mountList();

    expect(wrapper.text()).toContain("团队管理");
    expect(wrapper.text()).toContain("acme");
    expect(wrapper.text()).toContain("Acme 团队");
    expect(wrapper.text()).toContain("boss");
    expect(wrapper.text()).toContain("2026-10-20 03:24");
    expect(wrapper.text()).toContain("globex");
    // 显示名为空显示占位符
    const globexRow = findRow(wrapper, "globex");
    expect(globexRow.text()).toContain("—");
    // 账户 ID 渲染为指向详情页的链接
    const link = wrapper.find("a[href='/tenants/1']");
    expect(link.exists()).toBe(true);
    expect(link.text()).toContain("acme");
  });

  it("无团队时显示空态", async () => {
    mocks.list.mockResolvedValue(listResponse([]));
    const { wrapper } = await mountList();

    expect(wrapper.find(".el-table__empty-text").text()).toBe("暂无数据");
  });

  it("列表查询失败时展示后端错误原文并可重试，重试成功后恢复列表", async () => {
    // 注入须晚于 mock reset：beforeEach 会清空所有 mock
    mocks.list.mockRejectedValue(new HttpError("数据库暂时不可用", 500));
    const { wrapper } = await mountList();

    await vi.waitFor(() => {
      const alert = wrapper.find("[data-testid='tenant-load-error']");
      expect(alert.exists()).toBe(true);
      expect(alert.text()).toContain("数据库暂时不可用");
    });

    mocks.list.mockResolvedValue(listResponse([makeTenant({ id: 1, account_id: "acme" })]));
    await wrapper.find("[data-testid='tenant-retry']").trigger("click");
    await flushPromises();

    expect(wrapper.text()).toContain("acme");
    expect(wrapper.find("[data-testid='tenant-load-error']").exists()).toBe(false);
  });

  it("搜索框输入后 300ms 防抖发 q 查询，不为每个字符发请求", async () => {
    // 首屏列表必须在真实时钟下 settle，待初始数据出现后再切 fake timers 专测 300ms 防抖
    mocks.list.mockResolvedValue(listResponse([makeTenant({ account_id: "acme" })]));
    const { wrapper } = await mountList();
    expect(wrapper.text()).toContain("acme");
    expect(mocks.list).toHaveBeenCalledTimes(1);

    vi.useFakeTimers();
    const input = wrapper.find("input[data-testid='tenant-search']");
    await input.setValue("a");
    await input.setValue("ac");
    // 防抖窗口内不发请求
    expect(mocks.list).toHaveBeenCalledTimes(1);

    await vi.advanceTimersByTimeAsync(300);
    await flushPromises();

    expect(mocks.list).toHaveBeenCalledTimes(2);
    expect(mocks.list.mock.calls[1]).toEqual(["ac"]);
    // 从未以单字符 "a" 查询
    expect(mocks.list.mock.calls.map((c) => c[0])).not.toContain("a");
    vi.useRealTimers();
  });

  it("创建弹窗字段齐全，seed 在折叠的高级选项中", async () => {
    mocks.list.mockResolvedValue(listResponse([makeTenant()]));
    const { wrapper } = await mountList();
    await openCreateModal(wrapper);

    expect(wrapper.text()).toContain("新建团队");
    expect(wrapper.text()).toContain("团队 ID（account_id）");
    expect(wrapper.text()).toContain("初始管理员 OV ID");
    expect(wrapper.text()).toContain("管理员登录名");
    expect(wrapper.text()).toContain("管理员初始密码");
    expect(wrapper.text()).toContain("显示名（可选）");
    expect(wrapper.text()).toContain("备注（可选）");

    const seedInput = wrapper.find("input[data-testid='create-seed']");
    expect(seedInput.exists()).toBe(true);
    // seed 在折叠的「高级选项」里：折叠时不可见，展开后可见
    expect(seedInput.isVisible()).toBe(false);
    const advancedHeader = wrapper
      .findAll(".el-collapse-item__header")
      .find((h) => h.text().includes("高级选项"));
    expect(advancedHeader, "应存在高级选项折叠头").toBeDefined();
    await advancedHeader!.trigger("click");
    // 展开动画完成后重新查询（避免持有过期元素引用）
    await vi.waitFor(() => {
      expect(wrapper.find("input[data-testid='create-seed']").isVisible()).toBe(true);
    });
    expect(wrapper.text()).toContain("Seed（可选）");
  });

  it("account_id 含非法字符时前端拦截且不发请求", async () => {
    mocks.list.mockResolvedValue(listResponse([makeTenant()]));
    const { wrapper } = await mountList();
    await openCreateModal(wrapper);

    await wrapper.find("input[data-testid='create-account-id']").setValue("bad id!");
    await clickCreateOk(wrapper);

    await vi.waitFor(() => {
      expect(wrapper.text()).toContain("仅允许字母、数字、下划线、连字符，长度 1-64");
    });
    expect(mocks.create).not.toHaveBeenCalled();
    // 弹窗未关闭
    expect(wrapper.find("input[data-testid='create-account-id']").exists()).toBe(true);
  });

  it("管理员初始密码不足强度时前端拦截：长度不足不发请求", async () => {
    mocks.list.mockResolvedValue(listResponse([makeTenant()]));
    const { wrapper } = await mountList();
    await openCreateModal(wrapper);

    await fillCreateForm(wrapper, { adminPassword: "short" });
    await clickCreateOk(wrapper);

    await vi.waitFor(() => {
      expect(wrapper.text()).toContain("新密码长度不能少于 8 位");
    });
    expect(mocks.create).not.toHaveBeenCalled();
  });

  it("管理员初始密码单一字符类别时不满足强度要求，不发请求", async () => {
    mocks.list.mockResolvedValue(listResponse([makeTenant()]));
    const { wrapper } = await mountList();
    await openCreateModal(wrapper);

    await fillCreateForm(wrapper, { adminPassword: "abcdefgh" });
    await clickCreateOk(wrapper);

    await vi.waitFor(() => {
      expect(wrapper.text()).toContain("密码需包含字母、数字、符号中的至少两类");
    });
    expect(mocks.create).not.toHaveBeenCalled();
  });

  it("创建成功：关闭弹窗、刷新列表并提示线下交付初始密码", async () => {
    mocks.list
      .mockResolvedValueOnce(listResponse([makeTenant()]))
      .mockResolvedValueOnce(listResponse([makeTenant(), makeTenant({ id: 20, account_id: "newco" })]));
    mocks.create.mockResolvedValue(
      createdResponse(makeCreated({ key_provisioned: true })),
    );
    const { wrapper } = await mountList();
    await openCreateModal(wrapper);
    await fillCreateForm(wrapper);
    await clickCreateOk(wrapper);

    await vi.waitFor(() => {
      expect(mocks.messageSuccess).toHaveBeenCalledWith(
        expect.stringContaining("团队 newco 创建成功"),
      );
    });
    expect(mocks.messageSuccess).toHaveBeenCalledWith(
      expect.stringContaining("请通过安全渠道交付初始密码"),
    );
    expect(mocks.messageWarning).not.toHaveBeenCalled();
    expect(mocks.create).toHaveBeenCalledTimes(1);
    expect(mocks.create.mock.calls[0]![0]).toEqual({
      account_id: "newco",
      admin_user_id: "newboss",
      admin_username: "newboss",
      admin_password: "Newboss#2026",
    });
    // 弹窗关闭（destroy-on-close 在关闭动画完成后卸载内容）且列表已刷新
    await vi.waitFor(() =>
      expect(wrapper.find("input[data-testid='create-account-id']").exists()).toBe(false)
    );
    expect(mocks.list).toHaveBeenCalledTimes(2);
    expect(wrapper.text()).toContain("newco");
  });

  it("创建响应 key_provisioned=false 时提示团队管理员去凭证页重签", async () => {
    mocks.list.mockResolvedValue(listResponse([makeTenant()]));
    mocks.create.mockResolvedValue(
      createdResponse(makeCreated({ key_provisioned: false })),
    );
    const { wrapper } = await mountList();
    await openCreateModal(wrapper);
    await fillCreateForm(wrapper);
    await clickCreateOk(wrapper);

    await vi.waitFor(() => {
      expect(mocks.messageWarning).toHaveBeenCalledWith(
        expect.stringContaining("初始团队管理员的 user key 未随创建返回，可在「我的凭证」自助重签"),
      );
    });
    expect(mocks.messageSuccess).toHaveBeenCalledWith(
      expect.stringContaining("团队 newco 创建成功"),
    );
  });

  it("409 冲突时显示后端文案且弹窗不关闭", async () => {
    mocks.list.mockResolvedValue(listResponse([makeTenant()]));
    mocks.create.mockRejectedValue(new HttpError("account_id 已存在", 409));
    const { wrapper } = await mountList();
    await openCreateModal(wrapper);
    await fillCreateForm(wrapper);
    await clickCreateOk(wrapper);

    await vi.waitFor(() => {
      expect(wrapper.find("[data-testid='create-top-error']").text()).toContain(
        "account_id 已存在",
      );
    });
    // 弹窗未关闭
    expect(wrapper.find("input[data-testid='create-account-id']").exists()).toBe(true);
    // 现网口径：创建失败不弹全局 toast，错误在弹窗内展示
    expect(mocks.messageError).not.toHaveBeenCalled();
  });

  it("422 字段错误按 loc 最后一个字段名挂到对应表单项", async () => {
    mocks.list.mockResolvedValue(listResponse([makeTenant()]));
    // FA 错误信封在 data 里带错误列表时（拦截器业务码错误分支以响应对象拒绝），
    // 页面按 loc 最后一个字段名挂载；前端强度校验须先放行，故用强密码触发服务端 422
    mocks.create.mockRejectedValue({
      data: {
        code: 422,
        msg: "密码长度需为 8-128 位",
        data: [{ loc: ["body", "admin_password"], msg: "密码长度需为 8-128 位", type: "value_error" }],
        status_code: 422,
        success: false,
      },
    });
    const { wrapper } = await mountList();
    await openCreateModal(wrapper);
    await fillCreateForm(wrapper);
    await clickCreateOk(wrapper);

    await vi.waitFor(() => {
      const errors = wrapper.findAll(".el-form-item__error");
      expect(errors.length).toBeGreaterThan(0);
      expect(errors.some((e) => e.text().includes("密码长度需为 8-128 位"))).toBe(true);
    });
    expect(mocks.create).toHaveBeenCalledTimes(1);
  });

  it("422 信封 data 为空时降级为整体展示 msg", async () => {
    mocks.list.mockResolvedValue(listResponse([makeTenant()]));
    mocks.create.mockRejectedValue({
      data: {
        code: 422,
        msg: "请求参数验证失败",
        data: null,
        status_code: 422,
        success: false,
      },
    });
    const { wrapper } = await mountList();
    await openCreateModal(wrapper);
    await fillCreateForm(wrapper);
    await clickCreateOk(wrapper);

    await vi.waitFor(() => {
      expect(wrapper.find("[data-testid='create-top-error']").text()).toContain(
        "请求参数验证失败",
      );
    });
    expect(wrapper.find("input[data-testid='create-account-id']").exists()).toBe(true);
  });

  it("422 为 HTTP 级错误（信封不可达）时降级为整体展示 msg", async () => {
    mocks.list.mockResolvedValue(listResponse([makeTenant()]));
    // FA 拦截器对 HTTP 级错误拒绝 HttpError：只有 message 可用，须整体展示而非假装成功
    mocks.create.mockRejectedValue(new HttpError("密码长度需为 8-128 位", 422));
    const { wrapper } = await mountList();
    await openCreateModal(wrapper);
    await fillCreateForm(wrapper);
    await clickCreateOk(wrapper);

    await vi.waitFor(() => {
      expect(wrapper.find("[data-testid='create-top-error']").text()).toContain(
        "密码长度需为 8-128 位",
      );
    });
    expect(wrapper.find("input[data-testid='create-account-id']").exists()).toBe(true);
  });

  it("删除二次确认：警示不可恢复、勾选后才允许确认，成功后刷新列表", async () => {
    mocks.list
      .mockResolvedValueOnce(listResponse([makeTenant({ id: 7, account_id: "doomed" })]))
      .mockResolvedValue(listResponse([]));
    mocks.remove.mockResolvedValue(removeResponse());
    const { wrapper } = await mountList();
    await clickRowButton(wrapper, "doomed", "删除");

    await vi.waitFor(() => {
      expect(wrapper.text()).toContain("删除团队 doomed");
    });
    expect(wrapper.text()).toContain(
      "删除后该团队在 OpenViking 的账户及其全部用户、数据将不可恢复，本地绑定记录同步删除。",
    );
    expect(wrapper.text()).toContain("我已知晓上述后果，确认删除");

    const confirmButton = wrapper
      .findAll("button")
      .find((b) => b.text().includes("确认删除"));
    expect(confirmButton, "应存在确认删除按钮").toBeDefined();
    // 未勾选确认前不允许提交
    expect(confirmButton!.attributes("disabled")).toBeDefined();
    expect(mocks.remove).not.toHaveBeenCalled();

    await wrapper.find("input[type='checkbox']").setValue(true);
    await flushPromises();
    expect(confirmButton!.attributes("disabled")).toBeUndefined();

    await confirmButton!.trigger("click");
    await flushPromises();

    expect(mocks.remove).toHaveBeenCalledTimes(1);
    expect(mocks.remove).toHaveBeenCalledWith(7);
    await vi.waitFor(() => {
      expect(mocks.messageSuccess).toHaveBeenCalledWith(
        expect.stringContaining("团队 doomed 已删除"),
      );
    });
    // 删除成功后弹窗关闭、列表刷新
    expect(wrapper.text()).not.toContain("删除团队 doomed");
    expect(mocks.list).toHaveBeenCalledTimes(2);
  });

  it("同步成功后弹窗展示计数与有差异的用户", async () => {
    mocks.list.mockResolvedValue(listResponse([makeTenant()]));
    mocks.sync.mockResolvedValue(
      reportResponse(
        makeSyncReport({
          ov_user_count: 5,
          local_user_count: 3,
          matched: 3,
          missing_local: [
            { ov_user_id: "carol", ov_role: "user", username: null },
            { ov_user_id: "dave", ov_role: "admin", username: null },
          ],
        }),
      ),
    );
    const { wrapper } = await mountList();
    await clickRowButton(wrapper, "acme", "同步");

    expect(mocks.sync).toHaveBeenCalledTimes(1);
    expect(mocks.sync).toHaveBeenCalledWith(1);
    await vi.waitFor(() => {
      expect(wrapper.text()).toContain("同步报告 · acme");
    });
    expect(wrapper.text()).toContain("OpenViking 用户数");
    expect(wrapper.text()).toContain("本地用户数");
    expect(wrapper.text()).toContain("已匹配");
    expect(wrapper.text()).toContain("carol");
    expect(wrapper.text()).toContain("dave");
    expect(wrapper.text()).toContain("本地缺失（OpenViking 已存在）");
    expect(wrapper.text()).toContain("本地多余（OpenViking 不存在）");
  });

  it("无 ov:tenant:create / sync / delete 权限时隐藏对应按钮，保留详情入口", async () => {
    mocks.list.mockResolvedValue(listResponse([makeTenant()]));
    const { wrapper } = await mountList(["ov:tenant:query"]);

    expect(wrapper.text()).not.toContain("新建团队");
    const row = findRow(wrapper, "acme");
    expect(row.text()).toContain("详情");
    expect(row.text()).not.toContain("同步");
    expect(row.text()).not.toContain("删除");
  });

  it("持有按钮级权限点时展示新建 / 同步 / 删除按钮", async () => {
    mocks.list.mockResolvedValue(listResponse([makeTenant()]));
    const { wrapper } = await mountList();

    expect(wrapper.text()).toContain("新建团队");
    const row = findRow(wrapper, "acme");
    expect(row.text()).toContain("同步");
    expect(row.text()).toContain("删除");
  });
});
