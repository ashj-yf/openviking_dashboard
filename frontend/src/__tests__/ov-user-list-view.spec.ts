/**
 * OV 用户列表页（/users）单元测试 —— 移植现网 UserListPage.test.tsx 的用例（M13b）
 *
 * 接口模块用 `vi.mock` 替身（DEC-052），断言调用参数、弹窗开关、提示文案与错误展示；
 * 文案与现网原文逐字一致（ovUser 命名空间）。挂载约定照 M13a/M13c：attachTo 文档树 +
 * 关闭 VTU 的 Transition stub（EP 弹窗 destroy-on-close 依赖真实过渡钩子）。
 *
 * D6（首期无 LDAP）：现网依赖「LDAP 启用」的用例跳过（见报告对照表）；
 * 「本地模式下可见」的断言保留为常态断言。
 */
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { createI18n } from "vue-i18n";
import { createMemoryHistory, createRouter, type Router } from "vue-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ElLoadingDirective } from "element-plus/es/components/loading/index";
import zh from "@/locales/langs/zh.json";
import zhOvUser from "@/locales/langs/ov/user.zh.json";
import { HttpError } from "@utils/http";

const mocks = vi.hoisted(() => ({
  list: vi.fn(),
  create: vi.fn(),
  provision: vi.fn(),
  setRole: vi.fn(),
  resetPassword: vi.fn(),
  setEnabled: vi.fn(),
  disable: vi.fn(),
  enable: vi.fn(),
  regenerateKey: vi.fn(),
  remove: vi.fn(),
  sync: vi.fn(),
  tenantList: vi.fn(),
  messageSuccess: vi.fn(),
  messageWarning: vi.fn(),
  messageError: vi.fn(),
}));

vi.mock("@/api/ov/user", () => ({
  OVUserAPI: {
    list: mocks.list,
    create: mocks.create,
    provision: mocks.provision,
    setRole: mocks.setRole,
    resetPassword: mocks.resetPassword,
    setEnabled: mocks.setEnabled,
    disable: mocks.disable,
    enable: mocks.enable,
    regenerateKey: mocks.regenerateKey,
    remove: mocks.remove,
    sync: mocks.sync,
  },
  default: {
    list: mocks.list,
    create: mocks.create,
    provision: mocks.provision,
    setRole: mocks.setRole,
    resetPassword: mocks.resetPassword,
    setEnabled: mocks.setEnabled,
    disable: mocks.disable,
    enable: mocks.enable,
    regenerateKey: mocks.regenerateKey,
    remove: mocks.remove,
    sync: mocks.sync,
  },
}));

vi.mock("@/api/ov/tenant", () => ({
  OVTenantAPI: { list: mocks.tenantList },
  default: { list: mocks.tenantList },
}));

vi.mock("@/router", () => ({
  router: {
    currentRoute: { value: { path: "/users", fullPath: "/users" } },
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

import UserListView from "@/views/ov/user/index.vue";
import { useUserStore } from "@stores";
import type { OVMeOut, OVUserListItem } from "@/api/ov/user";

// ────────────── 夹具（照现网 mocks/domains/users.ts / auth.ts 的形状） ──────────────

function makeUser(overrides: Partial<OVUserListItem> = {}): OVUserListItem {
  return {
    id: 3,
    username: "alice",
    role: "user",
    auth_source: "local",
    is_active: true,
    tenant_id: 1,
    account_id: "acme",
    ov_user_id: "alice",
    ov_role: "user",
    has_key: true,
    key_state: "current",
    key_synced_at: "2026-10-29T08:00:00Z",
    is_env_admin: false,
    must_change_password: true,
    last_login_at: null,
    created_at: "2026-10-21T01:00:00Z",
    ...overrides,
  };
}

function makeAdminMe(overrides: Partial<OVMeOut> = {}): OVMeOut {
  return {
    id: 1,
    username: "admin",
    role: "admin",
    is_active: true,
    tenant_id: null,
    account_id: null,
    ov_user_id: null,
    ov_role: null,
    has_ov_key: true,
    key_synced_at: null,
    must_change_password: false,
    is_env_admin: false,
    ...overrides,
  };
}

function makeTeamAdminMe(overrides: Partial<OVMeOut> = {}): OVMeOut {
  return {
    id: 5,
    username: "boss",
    role: "team_admin",
    is_active: true,
    tenant_id: 1,
    account_id: "acme",
    ov_user_id: "boss",
    ov_role: "admin",
    has_ov_key: true,
    key_synced_at: null,
    must_change_password: false,
    is_env_admin: false,
    ...overrides,
  };
}

function listResponse(rows: OVUserListItem[]) {
  return { data: { code: 0, msg: "成功", data: rows, status_code: 200, success: true } };
}

function createdResponse(row: OVUserListItem) {
  return { data: { code: 0, msg: "成功", data: row, status_code: 201, success: true } };
}

/** 平台管理员的用户域权限点（对账表 §3.2 第 6–13 条全集） */
const ALL_USER_PREMS = [
  "ov:user:query",
  "ov:user:create",
  "ov:user:provision",
  "ov:user:role",
  "ov:user:reset_password",
  "ov:user:status",
  "ov:user:regenerate_key",
  "ov:user:delete",
];

/** 团队管理员的用户域权限点（对账表 §3.2：provision/role 禁止） */
const TEAM_ADMIN_USER_PREMS = [
  "ov:user:query",
  "ov:user:create",
  "ov:user:reset_password",
  "ov:user:status",
  "ov:user:regenerate_key",
  "ov:user:delete",
];

const zhMessages = { ...zh, ...zhOvUser };

const mounted: VueWrapper[] = [];

async function mountList(options: {
  role: "admin" | "team_admin";
  route?: string;
  prems?: string[];
}): Promise<{ wrapper: VueWrapper; router: Router }> {
  const { role, route = "/users", prems } = options;
  const pinia = createPinia();
  setActivePinia(pinia);
  const userStore = useUserStore(pinia);
  userStore.info = { username: role === "admin" ? "admin" : "boss", is_superuser: false } as never;
  userStore.prems = prems ?? (role === "admin" ? ALL_USER_PREMS : TEAM_ADMIN_USER_PREMS);
  userStore.ovMe = role === "admin" ? makeAdminMe() : makeTeamAdminMe();

  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/users", component: { template: "<div />" } },
      { path: "/tenants", component: { template: "<div />" } },
    ],
  });
  router.push(route);
  await router.isReady();

  const i18n = createI18n({
    legacy: false,
    locale: "zh",
    fallbackLocale: "zh",
    messages: { zh: zhMessages },
  });

  const wrapper = mount(UserListView, {
    // attachTo 让 jsdom 把组件挂进真实文档树：脱离文档树时 VTU isVisible 与
    // Element Plus 的过渡钩子（destroy-on-close 等）行为不可靠
    attachTo: document.body,
    global: {
      plugins: [pinia, i18n, router],
      directives: { loading: ElLoadingDirective },
      // 不 stub transition：EP 弹窗的 destroy-on-close 依赖 after-leave 钩子；
      // 也不 stub teleport（EP 下拉/气泡默认 teleport 到 body，stub 会打断过渡钩子）
      stubs: { transition: false },
    },
  });
  mounted.push(wrapper);
  await flushPromises();
  return { wrapper, router };
}

async function mountAs(
  role: "admin" | "team_admin",
  route = "/users",
  prems?: string[],
): Promise<{ wrapper: VueWrapper; router: Router }> {
  return mountList({ role, route, prems });
}

/** attachTo 挂载的 wrapper 须显式卸载，避免 DOM（含 teleport 内容）在用例间残留 */
afterEach(() => {
  while (mounted.length) mounted.pop()?.unmount();
  document.body.innerHTML = "";
});

beforeEach(() => {
  mocks.list.mockReset();
  mocks.create.mockReset();
  mocks.provision.mockReset();
  mocks.setRole.mockReset();
  mocks.resetPassword.mockReset();
  mocks.setEnabled.mockReset();
  mocks.disable.mockReset();
  mocks.enable.mockReset();
  mocks.regenerateKey.mockReset();
  mocks.remove.mockReset();
  mocks.tenantList.mockReset();
  mocks.messageSuccess.mockClear();
  mocks.messageWarning.mockClear();
  mocks.messageError.mockClear();
  mocks.list.mockResolvedValue(listResponse([makeUser()]));
  mocks.tenantList.mockResolvedValue({
    data: {
      code: 0,
      msg: "成功",
      data: [
        {
          id: 1,
          account_id: "acme",
          display_name: "Acme 团队",
          remark: null,
          admin_user_id: "boss",
          user_count: 3,
          synced_at: null,
          created_at: null,
        },
      ],
      status_code: 200,
      success: true,
    },
  });
});

/** 找到文本包含指定内容的表格行 */
function findRow(wrapper: VueWrapper, text: string) {
  const row = wrapper.findAll(".el-table__row").find((r) => r.text().includes(text));
  expect(row, `应存在包含 ${text} 的表格行`).toBeDefined();
  return row!;
}

/** 表头文案 → 列序号（照现网「按 td 收窄」的定位意图） */
function columnIndex(wrapper: VueWrapper, headerText: string): number {
  const headers = wrapper.findAll(".el-table__header th");
  const index = headers.findIndex((th) => th.text().includes(headerText));
  expect(index, `应存在表头 ${headerText}`).toBeGreaterThanOrEqual(0);
  return index;
}

/** 点击行内指定文案的按钮 */
async function clickRowButton(wrapper: VueWrapper, rowText: string, buttonText: string) {
  const row = findRow(wrapper, rowText);
  const button = row.findAll("button").find((b) => b.text().includes(buttonText));
  expect(button, `行内应存在按钮 ${buttonText}`).toBeDefined();
  await button!.trigger("click");
  await flushPromises();
}

/** 点击页面工具栏里指定文案的按钮 */
async function clickToolbarButton(wrapper: VueWrapper, buttonText: string) {
  const button = wrapper.findAll("button").find((b) => b.text().includes(buttonText));
  expect(button, `应存在按钮 ${buttonText}`).toBeDefined();
  await button!.trigger("click");
  await flushPromises();
}

/** 点击开通弹窗的「开通」提交按钮（data-testid 定位，避免误中工具栏的「开通用户」入口） */
async function clickProvisionOk(wrapper: VueWrapper) {
  const button = wrapper.find("[data-testid='provision-ok']");
  expect(button.exists(), "应存在开通弹窗提交按钮").toBe(true);
  await button.trigger("click");
  await flushPromises();
}

/** 操作 ElSelect（页面与弹窗通用，组件挂在文档树上）：点开下拉 → 在 body 中点选目标选项。
 *  只在「当前可见的 popper」里找选项：未打开过的下拉内容也会留在 DOM（display:none），必须排除。 */
async function pickSelectOption(triggerSelector: string, optionText: string): Promise<void> {
  const host = document.querySelector(triggerSelector);
  expect(host, `应存在下拉触发器 ${triggerSelector}`).toBeTruthy();
  const trigger = host!.querySelector(".el-select__wrapper") ?? host!;
  trigger.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  await flushPromises();
  const items = [...document.querySelectorAll<HTMLElement>(".el-select-dropdown__item")].filter(
    (item) => {
      const popper = item.closest<HTMLElement>(".el-popper");
      return !!popper && popper.style.display !== "none";
    },
  );
  const target = items.find((item) => item.textContent?.trim() === optionText);
  expect(target, `下拉中应存在选项 ${optionText}（当前打开的下拉内）`).toBeTruthy();
  target!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  await flushPromises();
}

/** 读取最后一次全局消息的内容（ElMessage 以 { message, duration } 对象调用，现网 duration 6s/8s） */
function lastMessageText(mock: { mock: { calls: unknown[][] } }): string {
  const arg = mock.mock.calls.at(-1)?.[0];
  if (typeof arg === "string") return arg;
  return String((arg as { message?: unknown } | undefined)?.message ?? "");
}

describe("OV 用户列表页（/users）", () => {
  it("渲染用户名、OV 角色、密钥托管状态、账号状态与最近登录", async () => {
    mocks.list.mockResolvedValue(
      listResponse([makeUser({ last_login_at: "2026-10-28T10:00:00Z" })]),
    );
    const { wrapper } = await mountAs("admin");

    const row = findRow(wrapper, "alice");
    expect(row.text()).toContain("alice");
    // 操作列的行内角色选择同样显示「普通用户」，按列收窄到 OV 角色列（现网 T1 口径）
    const roleCol = columnIndex(wrapper, "OV 角色");
    expect(row.findAll("td")[roleCol]!.text()).toContain("普通用户");
    expect(row.text()).toContain("已托管");
    expect(row.text()).toContain("启用");
    expect(row.text()).toContain("2026-10-28 10:00");
  });

  it("admin 可见团队列；team_admin 视角不显示团队列", async () => {
    const { wrapper } = await mountAs("admin");
    expect(findRow(wrapper, "alice").text()).toContain("acme");
    expect(columnIndex(wrapper, "团队")).toBeGreaterThanOrEqual(0);
    mounted.pop()?.unmount();

    const second = await mountAs("team_admin");
    expect(findRow(second.wrapper, "alice").text()).not.toContain("acme");
    const headers = second.wrapper.findAll(".el-table__header th").map((th) => th.text());
    expect(headers.some((h) => h.includes("团队"))).toBe(false);
  });

  it("按团队与关键字筛选，请求携带 tenant_id 与 keyword", async () => {
    const { wrapper, router } = await mountAs("admin");
    await flushPromises();
    mocks.list.mockClear();

    // 选定团队 → URL 携带 tenant_id → 触发携带该参数的重新查询
    await pickSelectOption("[data-testid='user-tenant-filter']", "acme");
    expect(router.currentRoute.value.query.tenant_id).toBe("1");
    expect(mocks.list.mock.calls.at(-1)![0]).toMatchObject({ tenant_id: 1 });

    // 关键字 300ms 防抖后发携带 keyword 的查询（真实时钟，同现网 T3 口径）
    await wrapper.find("input[data-testid='user-search']").setValue("alice");
    await new Promise((resolve) => setTimeout(resolve, 400));
    await flushPromises();

    expect(mocks.list.mock.calls.at(-1)![0]).toMatchObject({ tenant_id: 1, keyword: "alice" });
  });

  it("从团队详情跳入时按 URL tenant_id 预置筛选", async () => {
    await mountAs("admin", "/users?tenant_id=1");

    expect(mocks.list.mock.calls[0]![0]).toMatchObject({ tenant_id: 1 });
  });

  it("待签发用户显示待签发标记且无已托管", async () => {
    mocks.list.mockResolvedValue(
      listResponse([makeUser({ has_key: false, key_state: "pending", is_active: false })]),
    );
    const { wrapper } = await mountAs("admin");

    const row = findRow(wrapper, "alice");
    expect(row.text()).toContain("待签发");
    expect(row.text()).not.toContain("已托管");
  });

  it("列表查询失败时展示后端错误原文并可重试，重试成功后恢复列表", async () => {
    mocks.list.mockRejectedValue(new HttpError("数据库暂时不可用", 500));
    const { wrapper } = await mountAs("admin");

    expect(wrapper.find("[data-testid='user-load-error']").text()).toContain("数据库暂时不可用");
    expect(wrapper.text()).not.toContain("alice");

    mocks.list.mockResolvedValue(listResponse([makeUser({ username: "alice" })]));
    await clickToolbarButton(wrapper, "重试");

    expect(findRow(wrapper, "alice").text()).toContain("alice");
    expect(wrapper.find("[data-testid='user-load-error']").exists()).toBe(false);
  });

  it("team_admin 开通弹窗锁定团队与角色：无选择器、显示团队名", async () => {
    const { wrapper } = await mountAs("team_admin");
    await clickToolbarButton(wrapper, "开通用户");

    const dialog = wrapper.find(".el-dialog");
    expect(dialog.exists()).toBe(true);
    expect(dialog.text()).toContain("归属团队");
    expect(dialog.text()).toContain("acme");
    // 团队与角色被锁定：弹窗内无选择器、无角色单选
    expect(dialog.findAll(".el-select").length).toBe(0);
    expect(dialog.findAll(".el-radio").length).toBe(0);
  });

  it("admin 开通弹窗含团队选择与角色单选，seed 在高级折叠中", async () => {
    const { wrapper } = await mountAs("admin");
    await clickToolbarButton(wrapper, "开通用户");

    const dialog = () => wrapper.find(".el-dialog");
    expect(dialog().exists()).toBe(true);
    // 未选团队：角色锁普通用户，OV 专属字段（含 seed）隐藏；先选定团队解锁
    expect(dialog().findAll(".el-radio").length).toBe(2);
    await pickSelectOption(".el-dialog [data-testid='provision-tenant']", "acme");
    await flushPromises();

    const radios = dialog().findAll(".el-radio");
    expect(radios.length).toBe(2);
    expect(radios.map((r) => r.text())).toEqual(expect.arrayContaining(["普通用户", "团队管理员"]));
    // seed 折叠在高级选项里：折叠时输入框存在但不可见，展开后才可见（EP 折叠内容常驻 DOM 以 v-show 隐藏）
    const seedInput = () => dialog().find("input[data-testid='provision-seed']");
    expect(seedInput().exists()).toBe(true);
    expect(seedInput().isVisible()).toBe(false);
    const collapseHeader = dialog()
      .findAll(".el-collapse-item__header")
      .find((h) => h.text().includes("高级选项"));
    expect(collapseHeader, "应存在高级选项折叠头").toBeDefined();
    await collapseHeader!.trigger("click");
    await flushPromises();
    expect(seedInput().isVisible()).toBe(true);
  });

  it("OV 用户 ID 默认跟随登录名", async () => {
    const { wrapper } = await mountAs("admin");
    await clickToolbarButton(wrapper, "开通用户");

    // OV 字段在未选团队时隐藏：先选定团队
    await pickSelectOption(".el-dialog [data-testid='provision-tenant']", "acme");
    await wrapper.find("input[data-testid='provision-username']").setValue("carol");

    expect(
      (wrapper.find("input[data-testid='provision-ov-user-id']").element as HTMLInputElement)
        .value,
    ).toBe("carol");
  });

  it("手动修改过 OV 用户 ID 后不再被登录名覆盖", async () => {
    const { wrapper } = await mountAs("admin");
    await clickToolbarButton(wrapper, "开通用户");

    await pickSelectOption(".el-dialog [data-testid='provision-tenant']", "acme");
    const usernameInput = wrapper.find("input[data-testid='provision-username']");
    await usernameInput.setValue("carol");
    const ovInput = wrapper.find("input[data-testid='provision-ov-user-id']");
    await ovInput.setValue("carol-dev");
    await usernameInput.setValue("carolx");

    expect(
      (wrapper.find("input[data-testid='provision-ov-user-id']").element as HTMLInputElement)
        .value,
    ).toBe("carol-dev");
  });

  it("开通成功：发送完整请求体、提示线下交付流程、列表里出现新用户", async () => {
    const { wrapper } = await mountAs("admin");
    await clickToolbarButton(wrapper, "开通用户");

    mocks.create.mockResolvedValue(createdResponse(makeUser({ id: 77, username: "dave" })));
    await wrapper.find("input[data-testid='provision-username']").setValue("dave");
    await wrapper.find("input[data-testid='provision-password']").setValue("Dave#202600");
    await pickSelectOption(".el-dialog [data-testid='provision-tenant']", "acme");
    await clickProvisionOk(wrapper);

    expect(mocks.create).toHaveBeenCalledTimes(1);
    expect(mocks.create.mock.calls[0]![0]).toEqual({
      username: "dave",
      password: "Dave#202600",
      tenant_id: 1,
      ov_user_id: "dave",
      role: "user",
    });
    const successText = lastMessageText(mocks.messageSuccess);
    expect(successText).toContain("用户 dave 开通成功");
    expect(successText).toContain("首次登录将被要求修改密码");
    // 弹窗关闭（destroy-on-close 在关闭动画完成后卸载内容）、列表刷新出现新用户
    await vi.waitFor(() => {
      expect(wrapper.find("input[data-testid='provision-username']").exists()).toBe(false);
    });
    expect(mocks.list.mock.calls.length).toBeGreaterThanOrEqual(2);
  });

  it("不选团队就提交时，角色强制为普通用户，且不发送 tenant_id", async () => {
    const { wrapper } = await mountAs("admin");
    await clickToolbarButton(wrapper, "开通用户");

    await wrapper.find("input[data-testid='provision-username']").setValue("orphan");
    await wrapper.find("input[data-testid='provision-password']").setValue("Orphan#2026");
    // 无团队：角色组整体禁用且强制选中普通用户，OV 专属字段隐藏
    const radios = wrapper.find(".el-dialog").findAll(".el-radio");
    const userRadio = radios.find((r) => r.text().includes("普通用户"));
    const teamAdminRadio = radios.find((r) => r.text().includes("团队管理员"));
    expect((userRadio!.find("input[type='radio']").element as HTMLInputElement).checked).toBe(true);
    expect(teamAdminRadio!.classes()).toContain("is-disabled");
    expect(wrapper.find("input[data-testid='provision-ov-user-id']").exists()).toBe(false);

    await clickProvisionOk(wrapper);

    expect(mocks.create).toHaveBeenCalledTimes(1);
    const body = mocks.create.mock.calls[0]![0] as Record<string, unknown>;
    expect(body.role).toBe("user");
    expect("tenant_id" in body).toBe(false);
  });

  it("不选团队提交成功时，成功文案含「未开通」提示", async () => {
    mocks.create.mockResolvedValue(
      createdResponse(
        makeUser({
          id: 78,
          username: "orphan",
          tenant_id: null,
          account_id: null,
          ov_user_id: null,
          ov_role: null,
          has_key: false,
          key_state: "pending",
        }),
      ),
    );
    const { wrapper } = await mountAs("admin");
    await clickToolbarButton(wrapper, "开通用户");

    await wrapper.find("input[data-testid='provision-username']").setValue("orphan");
    await wrapper.find("input[data-testid='provision-password']").setValue("Orphan#2026");
    await clickProvisionOk(wrapper);

    const successText = lastMessageText(mocks.messageSuccess);
    expect(successText).toContain("orphan 已创建（未开通）");
    expect(successText).toContain("请稍后在列表执行开通补全团队与密钥");
  });

  it("团队管理员提交时不发送 tenant_id 与 role（后端按身份强制）", async () => {
    const { wrapper } = await mountAs("team_admin");
    await clickToolbarButton(wrapper, "开通用户");

    await wrapper.find("input[data-testid='provision-username']").setValue("frank");
    await wrapper.find("input[data-testid='provision-password']").setValue("Frank#202600");
    await clickProvisionOk(wrapper);

    expect(mocks.create).toHaveBeenCalledTimes(1);
    const body = mocks.create.mock.calls[0]![0] as Record<string, unknown>;
    expect("tenant_id" in body).toBe(false);
    expect("role" in body).toBe(false);
    expect(body).toMatchObject({ username: "frank", password: "Frank#202600" });
  });

  it("开通时签发失败（HTTP 502）：提示半成品待补发、关闭弹窗，列表里显示待签发行", async () => {
    mocks.create.mockRejectedValue(
      new HttpError("OpenViking 用户已创建但密钥签发失败，请稍后重试签发", 502),
    );
    const { wrapper } = await mountAs("admin");
    await clickToolbarButton(wrapper, "开通用户");

    await wrapper.find("input[data-testid='provision-username']").setValue("grace");
    await wrapper.find("input[data-testid='provision-password']").setValue("Grace#202600");
    await pickSelectOption(".el-dialog [data-testid='provision-tenant']", "acme");
    mocks.list.mockResolvedValue(
      listResponse([
        makeUser(),
        makeUser({
          id: 88,
          username: "grace",
          has_key: false,
          key_state: "pending",
          is_active: false,
        }),
      ]),
    );
    await clickProvisionOk(wrapper);

    const warningText = lastMessageText(mocks.messageWarning);
    expect(warningText).toContain("OpenViking 用户已创建但密钥签发失败，请稍后重试签发");
    // 弹窗关闭，列表里出现待签发行
    await vi.waitFor(() => {
      expect(wrapper.find("input[data-testid='provision-username']").exists()).toBe(false);
    });
    expect(findRow(wrapper, "grace").text()).toContain("待签发");
  });

  it("409（用户名冲突等）：展示后端文案，弹窗不关闭", async () => {
    mocks.create.mockRejectedValue(new HttpError("用户名已存在", 409));
    const { wrapper } = await mountAs("admin");
    await clickToolbarButton(wrapper, "开通用户");

    await wrapper.find("input[data-testid='provision-username']").setValue("alice");
    await wrapper.find("input[data-testid='provision-password']").setValue("Alice#202600");
    await pickSelectOption(".el-dialog [data-testid='provision-tenant']", "acme");
    await clickProvisionOk(wrapper);

    expect(wrapper.find("[data-testid='provision-top-error']").text()).toContain("用户名已存在");
    // 弹窗不关闭
    expect(wrapper.find("input[data-testid='provision-username']").exists()).toBe(true);
  });

  it("403（越权）：以消息提示，不假装成功", async () => {
    mocks.create.mockRejectedValue(new HttpError("只能管理本团队成员", 403));
    const { wrapper } = await mountAs("team_admin");
    await clickToolbarButton(wrapper, "开通用户");

    await wrapper.find("input[data-testid='provision-username']").setValue("outsider");
    await wrapper.find("input[data-testid='provision-password']").setValue("Outsider#2026");
    await clickProvisionOk(wrapper);

    const errorText = lastMessageText(mocks.messageError);
    expect(errorText).toContain("只能管理本团队成员");
    // 不假装成功：弹窗仍开着，且没有成功提示
    expect(wrapper.find("input[data-testid='provision-username']").exists()).toBe(true);
    expect(mocks.messageSuccess).not.toHaveBeenCalled();
  });

  // D6 跳过：现网 test_create_button_hidden_when_ldap_enabled 依赖 me.ldap_enabled，
  // 首期无 LDAP（OVMeOut 无该字段），见报告对照表。

  it("本地模式下开通入口可见（admin 与 team_admin 一致）", async () => {
    const { wrapper } = await mountAs("admin");
    const button = wrapper.findAll("button").find((b) => b.text().includes("开通用户"));
    expect(button).toBeDefined();
    mounted.pop()?.unmount();

    const second = await mountAs("team_admin");
    const teamAdminButton = second.wrapper
      .findAll("button")
      .find((b) => b.text().includes("开通用户"));
    expect(teamAdminButton).toBeDefined();
  });

  it("未开通行以「未开通」标签标识，且不显示启用/停用（D6：LDAP 来源行改为本地两段式未开通行）", async () => {
    mocks.list.mockResolvedValue(
      listResponse([
        makeUser({
          username: "jitguy",
          auth_source: "local",
          tenant_id: null,
          account_id: null,
          ov_user_id: null,
          ov_role: null,
          has_key: false,
          key_state: "pending",
          is_active: true,
        }),
      ]),
    );
    const { wrapper } = await mountAs("admin");

    const row = findRow(wrapper, "jitguy");
    expect(row.text()).toContain("未开通");
    expect(row.text()).not.toContain("启用");
    expect(row.text()).not.toContain("停用");
    mounted.pop()?.unmount();

    // 已开通行不受影响（回归：本地行仍显示启用）
    mocks.list.mockResolvedValue(listResponse([makeUser({ username: "alice", is_active: true })]));
    const second = await mountAs("admin");
    const aliceRow = findRow(second.wrapper, "alice");
    expect(aliceRow.text()).toContain("启用");
    expect(aliceRow.text()).not.toContain("未开通");
  });

  it("本地未开通行显示「未开通」标签与「开通」按钮", async () => {
    mocks.list.mockResolvedValue(
      listResponse([
        makeUser({
          username: "orphan",
          auth_source: "local",
          tenant_id: null,
          account_id: null,
          ov_user_id: null,
          ov_role: null,
          has_key: false,
          key_state: "pending",
          is_active: true,
        }),
      ]),
    );
    const { wrapper } = await mountAs("admin");

    const row = findRow(wrapper, "orphan");
    expect(row.text()).toContain("未开通");
    const provisionButton = row.findAll("button").find((b) => b.text().includes("开通账号"));
    expect(provisionButton, "未开通行应存在开通账号按钮").toBeDefined();
  });

  it(".env 超管行虽然没有团队，但不标「未开通」、也没有开通按钮", async () => {
    mocks.list.mockResolvedValue(
      listResponse([
        makeUser({
          username: "rootadmin",
          is_env_admin: true,
          tenant_id: null,
          account_id: null,
          is_active: true,
        }),
      ]),
    );
    const { wrapper } = await mountAs("admin");

    const row = findRow(wrapper, "rootadmin");
    expect(row.text()).toContain("启用");
    expect(row.text()).not.toContain("未开通");
    expect(
      row.findAll("button").find((b) => b.text().includes("开通账号")),
    ).toBeUndefined();
  });
});
