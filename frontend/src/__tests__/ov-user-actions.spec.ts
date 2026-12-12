/**
 * OV 用户行内操作（UserActions）单元测试 —— 移植现网 UserActions.test.tsx 的用例（M13b）
 *
 * 组件直接挂载（现网 renderWithProviders(<UserActions user={user} />) 同构），接口模块用
 * vi.mock 替身（DEC-052），断言被调用的端点、请求体、提示文案与刷新事件（刷新事件对齐
 * 现网 invalidateQueries(["users"]) 的列表重拉）。
 *
 * D6（首期无 LDAP）：现网依赖「LDAP 来源行」的用例跳过（见报告对照表）；未开通行的夹具
 * 以本地两段式预建账号（auth_source=local）替代 LDAP JIT 行（行为同构）。
 *
 * 另含控制器移交项：现网 CredentialsPage.test.tsx 用例 11 的「/users 列表页不含明文 key」
 * 泄漏扫描断言（匹配口径照抄：document.body.textContent + localStorage 全键扫描）。
 */
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { createI18n } from "vue-i18n";
import { createMemoryHistory, createRouter } from "vue-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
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

import UserActions from "@/views/ov/user/components/UserActions.vue";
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

/** 未开通行工厂：无团队归属与 OV 身份（tenant_id==null），D6 后以本地两段式预建账号同构 */
function makeUnprovisionedUser(overrides: Partial<OVUserListItem> = {}): OVUserListItem {
  return makeUser({
    id: 21,
    username: "ldapguy",
    role: "user",
    auth_source: "local",
    tenant_id: null,
    account_id: null,
    ov_user_id: null,
    ov_role: null,
    has_key: false,
    key_state: "pending",
    key_synced_at: null,
    ...overrides,
  });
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

/** 挂载行内操作组件（现网 renderActions 同构：设置会话身份后直接挂载） */
async function renderActions(
  actor: "admin" | "team_admin",
  user: OVUserListItem
): Promise<VueWrapper> {
  const pinia = createPinia();
  setActivePinia(pinia);
  const userStore = useUserStore(pinia);
  userStore.info = { username: actor === "admin" ? "admin" : "boss", is_superuser: false } as never;
  userStore.prems = actor === "admin" ? ALL_USER_PREMS : TEAM_ADMIN_USER_PREMS;
  userStore.ovMe = actor === "admin" ? makeAdminMe() : makeTeamAdminMe();

  const i18n = createI18n({
    legacy: false,
    locale: "zh",
    fallbackLocale: "zh",
    messages: { zh: zhMessages },
  });

  const wrapper = mount(UserActions, {
    props: { user },
    attachTo: document.body,
    global: {
      plugins: [pinia, i18n],
      // 不 stub transition：EP 弹窗的 destroy-on-close 依赖 after-leave 钩子；
      // 也不 stub teleport（EP 下拉/气泡默认 teleport 到 body，stub 会打断过渡钩子）
      stubs: { transition: false },
    },
  });
  mounted.push(wrapper);
  await flushPromises();
  return wrapper;
}

/** 泄漏扫描用：挂载整页用户列表（现网 CredentialsPage 用例 11 的 /users 段同构） */
async function mountUserList(): Promise<VueWrapper> {
  const pinia = createPinia();
  setActivePinia(pinia);
  const userStore = useUserStore(pinia);
  userStore.info = { username: "admin", is_superuser: false } as never;
  userStore.prems = ALL_USER_PREMS;
  userStore.ovMe = makeAdminMe();

  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/users", component: { template: "<div />" } }],
  });
  await router.push("/users");
  await router.isReady();

  const i18n = createI18n({
    legacy: false,
    locale: "zh",
    fallbackLocale: "zh",
    messages: { zh: zhMessages },
  });

  const wrapper = mount(UserListView, {
    attachTo: document.body,
    global: { plugins: [pinia, i18n, router], stubs: { transition: false } },
  });
  mounted.push(wrapper);
  await flushPromises();
  return wrapper;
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
  mocks.sync.mockReset();
  mocks.tenantList.mockReset();
  mocks.messageSuccess.mockClear();
  mocks.messageWarning.mockClear();
  mocks.messageError.mockClear();
  mocks.setRole.mockResolvedValue({
    data: { code: 0, msg: "成功", data: makeUser(), status_code: 200, success: true },
  });
  mocks.disable.mockResolvedValue({
    data: { code: 0, msg: "成功", data: null, status_code: 200, success: true },
  });
  mocks.enable.mockResolvedValue({
    data: { code: 0, msg: "成功", data: null, status_code: 200, success: true },
  });
  mocks.regenerateKey.mockResolvedValue({
    data: { code: 0, msg: "成功", data: makeUser(), status_code: 200, success: true },
  });
  mocks.remove.mockResolvedValue({
    data: { code: 0, msg: "成功", data: null, status_code: 200, success: true },
  });
  mocks.resetPassword.mockResolvedValue({
    data: { code: 0, msg: "成功", data: null, status_code: 200, success: true },
  });
  mocks.sync.mockResolvedValue({
    data: {
      code: 0,
      msg: "成功",
      data: {
        account_id: "acme",
        ov_user_id: "alice",
        ov_exists: true,
        local_ov_role: "user",
        ov_role: "user",
        consistent: true,
      },
      status_code: 200,
      success: true,
    },
  });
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

/** 读取最后一次全局消息的内容（ElMessage 以 { message, duration } 对象调用） */
function lastMessageText(mock: { mock: { calls: unknown[][] } }): string {
  const arg = mock.mock.calls.at(-1)?.[0];
  if (typeof arg === "string") return arg;
  return String((arg as { message?: unknown } | undefined)?.message ?? "");
}

/** 当前打开（可见 popper）里的下拉选项：未打开过的下拉内容也会留在 DOM（display:none），必须排除 */
function visibleDropdownItems(): HTMLElement[] {
  return [...document.querySelectorAll<HTMLElement>(".el-select-dropdown__item")].filter((item) => {
    const popper = item.closest<HTMLElement>(".el-popper");
    return !!popper && popper.style.display !== "none";
  });
}

/** 操作 ElSelect：点开下拉（点中真正的触发器 .el-select__wrapper）→ 在可见 popper 中点选目标选项 */
async function pickSelectOption(triggerSelector: string, optionText: string): Promise<void> {
  const host = document.querySelector(triggerSelector);
  expect(host, `应存在下拉触发器 ${triggerSelector}`).toBeTruthy();
  const trigger = host!.querySelector(".el-select__wrapper") ?? host!;
  trigger.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  await flushPromises();
  await vi.waitFor(() => {
    const target = visibleDropdownItems().find((item) => item.textContent?.trim() === optionText);
    expect(target, `下拉中应存在选项 ${optionText}`).toBeTruthy();
  });
  const target = visibleDropdownItems().find((item) => item.textContent?.trim() === optionText)!;
  target.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  await flushPromises();
}

/** 点击组件内指定文案的按钮 */
async function clickButton(wrapper: VueWrapper, testId: string) {
  const button = wrapper.find(`[data-testid='${testId}']`);
  expect(button.exists(), `应存在按钮 ${testId}`).toBe(true);
  await button.trigger("click");
  await flushPromises();
}

describe("OV 用户行内操作（UserActions）", () => {
  it("admin 切换角色发送 PATCH role 并刷新行", async () => {
    const wrapper = await renderActions(
      "admin",
      makeUser({ id: 3, username: "alice", role: "user", ov_role: "user" })
    );

    await pickSelectOption("[data-testid='user-role-select']", "团队管理员");

    expect(mocks.setRole).toHaveBeenCalledTimes(1);
    expect(mocks.setRole.mock.calls[0]![0]).toBe(3);
    expect(mocks.setRole.mock.calls[0]![1]).toBe("team_admin");
    // 成功后刷新行（对齐现网 invalidateQueries(["users"])）
    expect(wrapper.emitted("refresh")).toHaveLength(1);
  });

  it("末位团队管理员降级被 409 拒绝时给出后端文案", async () => {
    mocks.setRole.mockRejectedValue(new HttpError("团队最后一个团队管理员不可降级", 409));
    const wrapper = await renderActions(
      "admin",
      makeUser({ id: 9, username: "soloboss", role: "team_admin", ov_role: "admin" })
    );

    await pickSelectOption("[data-testid='user-role-select']", "普通用户");

    expect(lastMessageText(mocks.messageError)).toContain("团队最后一个团队管理员不可降级");
    // 失败后同样刷新行（现网 onError 口径）
    expect(wrapper.emitted("refresh")).toHaveLength(1);
  });

  it("重置密码可勾选联动重签并展开 seed，请求体完整", async () => {
    const wrapper = await renderActions("admin", makeUser({ id: 3 }));

    await clickButton(wrapper, "user-reset-password");
    await wrapper.find("input[data-testid='reset-new-password']").setValue("Alice#202611");
    await wrapper.find("[data-testid='reset-regenerate'] input[type='checkbox']").setValue(true);
    const collapseHeader = wrapper
      .findAll(".el-collapse-item__header")
      .find((h) => h.text().includes("高级选项"));
    expect(collapseHeader, "联动重签后应出现高级选项折叠").toBeDefined();
    await collapseHeader!.trigger("click");
    await flushPromises();
    await wrapper.find("input[data-testid='reset-seed']").setValue("seed-1");
    await clickButton(wrapper, "reset-ok");

    expect(mocks.resetPassword).toHaveBeenCalledTimes(1);
    expect(mocks.resetPassword.mock.calls[0]![0]).toBe(3);
    expect(mocks.resetPassword.mock.calls[0]![1]).toEqual({
      new_password: "Alice#202611",
      regenerate_key: true,
      seed: "seed-1",
    });
  });

  it("重置失败转成功后关闭弹窗，重开不残留上次的错误横幅", async () => {
    mocks.resetPassword.mockRejectedValueOnce(new HttpError("重置服务暂不可用", 500));
    const wrapper = await renderActions("admin", makeUser({ id: 3 }));

    await clickButton(wrapper, "user-reset-password");
    await wrapper.find("input[data-testid='reset-new-password']").setValue("Alice#202611");
    await clickButton(wrapper, "reset-ok");
    expect(wrapper.find("[data-testid='reset-top-error']").text()).toContain("重置服务暂不可用");

    // 修复后原表单值重提成功，弹窗关闭；重开不得再渲染陈旧错误
    await clickButton(wrapper, "reset-ok");
    expect(lastMessageText(mocks.messageSuccess)).toContain("已重置 alice 的登录密码");
    await vi.waitFor(() => {
      expect(wrapper.find("input[data-testid='reset-new-password']").exists()).toBe(false);
    });

    await clickButton(wrapper, "user-reset-password");
    await vi.waitFor(() => {
      expect(wrapper.find("[data-testid='reset-ok']").exists()).toBe(true);
    });
    expect(wrapper.find("[data-testid='reset-top-error']").exists()).toBe(false);
  });

  it("停用需二次确认后发送 disable；启用直接发送 enable", async () => {
    const wrapper = await renderActions("admin", makeUser({ id: 3, is_active: true }));

    // 停用：点击开关 → 气泡确认 → 发送 disable
    const activeSwitch = wrapper.find("[data-testid='user-status-switch']");
    expect(activeSwitch.exists()).toBe(true);
    await activeSwitch.trigger("click");
    await flushPromises();
    await vi.waitFor(() => {
      expect(
        [...document.querySelectorAll<HTMLButtonElement>(".el-popconfirm__action button")].find(
          (b) => b.textContent?.trim() === "停用"
        ),
        "气泡中应存在「停用」确认按钮"
      ).toBeTruthy();
    });
    const confirmButton = [
      ...document.querySelectorAll<HTMLButtonElement>(".el-popconfirm__action button"),
    ].find((b) => b.textContent?.trim() === "停用")!;
    confirmButton.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    await flushPromises();
    expect(mocks.disable).toHaveBeenCalledTimes(1);
    expect(mocks.disable.mock.calls[0]![0]).toBe(3);
    expect(wrapper.emitted("refresh")).toHaveLength(1);
    mounted.pop()?.unmount();

    // 启用：直接发送 enable（无二次确认）
    mocks.disable.mockClear();
    const inactiveWrapper = await renderActions("admin", makeUser({ id: 3, is_active: false }));
    await clickButton(inactiveWrapper, "user-status-switch");
    expect(mocks.enable).toHaveBeenCalledTimes(1);
    expect(mocks.enable.mock.calls[0]![0]).toBe(3);
    expect(mocks.disable).not.toHaveBeenCalled();
  });

  it("自己的行不出现角色选择、启停开关与销户按钮", async () => {
    const me = makeAdminMe();
    const wrapper = await renderActions(
      "admin",
      makeUser({ id: me.id, username: "admin", role: "admin", account_id: null })
    );
    expect(wrapper.find("[data-testid='user-role-select']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='user-status-switch']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='user-delete']").exists()).toBe(false);
  });

  it("团队管理员面对「团队管理员」目标的行：所有操作控件禁用", async () => {
    const wrapper = await renderActions(
      "team_admin",
      makeUser({ id: 9, username: "soloboss", role: "team_admin", ov_role: "admin" })
    );
    const buttons = wrapper.findAll("button").filter((b) => b.text().length > 0);
    expect(buttons.length).toBeGreaterThan(0);
    for (const button of buttons) {
      const el = button.element as HTMLButtonElement;
      expect(el.disabled, `按钮「${button.text()}」应禁用`).toBe(true);
    }
    expect(wrapper.find("[data-testid='user-role-select']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='user-status-switch']").exists()).toBe(false);
  });

  it("重签密钥强提示旧 key 立即失效，成功后刷新", async () => {
    const wrapper = await renderActions(
      "admin",
      makeUser({ id: 3, has_key: true, key_state: "current" })
    );

    await clickButton(wrapper, "user-regenerate-key");
    expect(wrapper.text()).toContain("旧 key 立即失效，所有设备上的 ovcli 都需要重新配置。");
    await clickButton(wrapper, "regenerate-ok");

    expect(mocks.regenerateKey).toHaveBeenCalledTimes(1);
    expect(mocks.regenerateKey.mock.calls[0]![0]).toBe(3);
    expect(wrapper.emitted("refresh")).toHaveLength(1);
  });

  it("「待签发」行的主按钮是「补发密钥」，走同一个重签接口", async () => {
    const wrapper = await renderActions(
      "admin",
      makeUser({
        id: 41,
        username: "grace",
        has_key: false,
        key_state: "pending",
        is_active: false,
      })
    );

    const button = wrapper.find("[data-testid='user-regenerate-key']");
    expect(button.text()).toContain("补发密钥");
    await clickButton(wrapper, "user-regenerate-key");
    await clickButton(wrapper, "regenerate-ok");

    expect(mocks.regenerateKey).toHaveBeenCalledTimes(1);
    expect(mocks.regenerateKey.mock.calls[0]![0]).toBe(41);
  });

  it("销户：二次确认；账户初始管理员被销户时后端返回 409，提示且弹窗保留", async () => {
    mocks.remove.mockRejectedValue(new HttpError("账户初始管理员不可删除", 409));
    const wrapper = await renderActions(
      "admin",
      makeUser({ id: 8, username: "boss", ov_user_id: "boss" })
    );

    await clickButton(wrapper, "user-delete");
    await wrapper.find("[data-testid='delete-acknowledge'] input[type='checkbox']").setValue(true);
    await clickButton(wrapper, "delete-ok");

    expect(mocks.remove).toHaveBeenCalledTimes(1);
    expect(mocks.remove.mock.calls[0]![0]).toBe(8);
    expect(lastMessageText(mocks.messageError)).toContain("账户初始管理员不可删除");
    // 提示且行保留：弹窗未关闭（销户未成功），无成功提示
    expect(wrapper.find("[data-testid='delete-ok']").exists()).toBe(true);
    expect(mocks.messageSuccess).not.toHaveBeenCalled();
  });

  it("校准：弹窗展示一致性与 OV 侧是否存在", async () => {
    mocks.sync.mockResolvedValue({
      data: {
        code: 0,
        msg: "成功",
        data: {
          account_id: "acme",
          ov_user_id: "alice",
          ov_exists: false,
          local_ov_role: "user",
          ov_role: null,
          consistent: false,
        },
        status_code: 200,
        success: true,
      },
    });
    const wrapper = await renderActions("admin", makeUser({ id: 3 }));

    await clickButton(wrapper, "user-sync");

    const dialog = wrapper.find(".el-dialog");
    expect(dialog.exists()).toBe(true);
    expect(dialog.text()).toContain("OpenViking 侧存在");
    expect(dialog.text()).toContain("否");
    expect(dialog.text()).toContain("不一致");
    expect(dialog.text()).toContain("本地 OV 角色");
    expect(dialog.text()).toContain("OV 侧角色");
  });

  // D6 跳过：现网 test_reset_password_hidden_for_ldap_source_row 依赖 auth_source=ldap 的行，
  // 首期无 LDAP（见报告对照表）。

  it("本地来源行显示重置密码入口", async () => {
    const wrapper = await renderActions(
      "admin",
      makeUser({ id: 3, username: "alice", auth_source: "local" })
    );
    expect(wrapper.find("[data-testid='user-reset-password']").exists()).toBe(true);
  });

  it("「开通账号」按钮只对未开通行出现，且仅平台管理员可见（D6：本地两段式未开通行同构）", async () => {
    const jit = makeUnprovisionedUser();

    // admin：未开通行出现开通入口；重签密钥不适用（无 OV 身份）
    const adminWrapper = await renderActions("admin", jit);
    expect(adminWrapper.find("[data-testid='user-provision']").exists()).toBe(true);
    expect(adminWrapper.find("[data-testid='user-regenerate-key']").exists()).toBe(false);
    mounted.pop()?.unmount();

    // team_admin：开通仅平台 admin 可见（未开通行无团队归属，team_admin 视角无此入口）
    const teamAdminWrapper = await renderActions("team_admin", jit);
    expect(teamAdminWrapper.find("[data-testid='user-provision']").exists()).toBe(false);
  });

  it("team_admin 视角的本地未开通行同样没有「开通账号」按钮", async () => {
    const orphan = makeUnprovisionedUser({ id: 31, username: "orphan", auth_source: "local" });
    const wrapper = await renderActions("team_admin", orphan);
    expect(wrapper.find("[data-testid='user-provision']").exists()).toBe(false);
  });

  it(".env 超管行虽无团队但不在开通语义内：无「开通账号」按钮", async () => {
    const wrapper = await renderActions(
      "admin",
      makeUser({
        id: 2,
        username: "rootadmin",
        is_env_admin: true,
        tenant_id: null,
        account_id: null,
      })
    );
    expect(wrapper.find("[data-testid='user-provision']").exists()).toBe(false);
  });

  it("开通弹窗提交后关闭并刷新：发送 tenant_id/role/ov_user_id", async () => {
    const jit = makeUnprovisionedUser();
    mocks.provision.mockResolvedValue({
      data: {
        code: 0,
        msg: "成功",
        data: makeUser({ ...jit, username: "ldapguy", is_active: true }),
        status_code: 200,
        success: true,
      },
    });
    const wrapper = await renderActions("admin", jit);
    await clickButton(wrapper, "user-provision");

    const dialog = wrapper.find(".el-dialog");
    expect(dialog.exists()).toBe(true);
    expect(dialog.text()).toContain("ldapguy");

    // 选团队 acme（id=1），角色选团队管理员，OV 用户 ID 手动输入
    await pickSelectOption("[data-testid='jit-tenant']", "acme");

    const teamAdminRadio = dialog.findAll(".el-radio").find((r) => r.text().includes("团队管理员"));
    expect(teamAdminRadio).toBeDefined();
    await teamAdminRadio!.find("input[type='radio']").setValue(true);
    await wrapper.find("input[data-testid='jit-ov-user-id']").setValue("ldapguy-ov");
    await clickButton(wrapper, "jit-ok");

    expect(mocks.provision).toHaveBeenCalledTimes(1);
    expect(mocks.provision.mock.calls[0]![0]).toBe(21);
    expect(mocks.provision.mock.calls[0]![1]).toEqual({
      tenant_id: 1,
      role: "team_admin",
      ov_user_id: "ldapguy-ov",
    });
    expect(lastMessageText(mocks.messageSuccess)).toContain("ldapguy 开通成功");
    // 成功后弹窗关闭
    await vi.waitFor(() => {
      expect(wrapper.find("input[data-testid='jit-ov-user-id']").exists()).toBe(false);
    });
    expect(wrapper.emitted("refresh")).toHaveLength(1);
  });
});

// ────────────── 密钥泄漏扫描（控制器移交项：现网 CredentialsPage.test.tsx 用例 11 的 /users 段） ──────────────

describe("OV 用户列表页密钥泄漏扫描", () => {
  it("用户列表页任何位置都不含明文 key（页面正文与 localStorage 照现网口径扫描）", async () => {
    // 白盒固定明文（同现网 @mocks/domains/credentials 的泄漏扫描口径）；并把它注入替身列表行，
    // 若页面将来错误渲染未知字段或把 key 落盘，本用例即失败。
    const PLAIN_CREDENTIAL_KEY = "ovk-abcd-SECRET-1234567890-wxyz";
    const ROTATED_CREDENTIAL_KEY = "ovk-eeee-ROTATED-99998888-aaaa";
    mocks.list.mockResolvedValue({
      data: {
        code: 0,
        msg: "成功",
        data: [
          {
            ...makeUser({ username: "alice" }),
            // 模拟误返回 key 的后端响应：页面不得渲染、不得存储
            key: PLAIN_CREDENTIAL_KEY,
            rotated_key: ROTATED_CREDENTIAL_KEY,
          } as unknown as OVUserListItem,
        ],
        status_code: 200,
        success: true,
      },
    });

    const wrapper = await mountUserList();
    await vi.waitFor(() => {
      expect(wrapper.text()).toContain("alice");
    });
    expect(document.body.textContent).not.toContain(PLAIN_CREDENTIAL_KEY);
    expect(document.body.textContent).not.toContain(ROTATED_CREDENTIAL_KEY);
    for (let i = 0; i < localStorage.length; i += 1) {
      const storageKey = localStorage.key(i)!;
      expect(localStorage.getItem(storageKey)).not.toContain(PLAIN_CREDENTIAL_KEY);
    }
  });
});
