/**
 * 强制改密页（/change-password）单元测试
 *
 * 改密只调用 `POST /ov_user/change-password`（请求体仅 old_password / new_password）；
 * 覆盖：强制改密态渲染、空表单校验、密码强度校验、两次密码不一致校验、合法提交、失败留页。
 */
import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { createI18n } from "vue-i18n";
import { beforeEach, describe, expect, it, vi } from "vitest";
import zh from "@/locales/langs/zh.json";
import zhOvChangePassword from "@/locales/langs/ov/change-password.zh.json";

const mocks = vi.hoisted(() => ({
  changePassword: vi.fn(),
  getMe: vi.fn(),
  logout: vi.fn(),
  redirectToLogin: vi.fn(),
  messageSuccess: vi.fn(),
  messageWarning: vi.fn(),
}));

vi.mock("@/router", () => ({
  HOME_PAGE_PATH: "/home",
  router: {
    currentRoute: { value: { path: "/change-password", fullPath: "/change-password" } },
    push: vi.fn(),
    replace: vi.fn(),
    resolve: vi.fn((p: string) => ({ path: p, query: {} })),
  },
}));

vi.mock("@/router/routes", () => ({
  CHANGE_PASSWORD_PATH: "/change-password",
  CHANGE_PASSWORD_ROUTE_NAME: "ChangePassword",
  ROUTE_PATH_LOGIN_ALT: "/auth/login",
  IframeRouteManager: {
    getInstance: () => ({ save: vi.fn(), clear: vi.fn() }),
  },
}));

vi.mock("@/api/ov/user", () => ({
  default: {
    changePassword: mocks.changePassword,
    getMe: mocks.getMe,
  },
}));

vi.mock("@/api/module_system/auth", () => ({
  default: {
    login: vi.fn(),
    logout: mocks.logout,
    refreshToken: vi.fn(),
  },
}));

vi.mock("@/api/module_system/user", () => ({
  default: {
    getCurrentUserInfo: vi.fn(),
  },
}));

vi.mock("@utils", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@utils")>();
  return {
    ...actual,
    redirectToLogin: mocks.redirectToLogin,
  };
});

vi.mock("element-plus", async (importOriginal) => {
  const actual = await importOriginal<typeof import("element-plus")>();
  return {
    ...actual,
    ElMessage: {
      ...actual.ElMessage,
      success: mocks.messageSuccess,
      warning: mocks.messageWarning,
    },
  };
});

import ChangePasswordView from "@/views/ov/change-password/index.vue";
import { Auth } from "@utils/auth";
import { useUserStore } from "@stores";

const OV_ME = {
  id: 1,
  username: "cc_admin",
  role: "admin",
  is_active: true,
  tenant_id: null,
  account_id: null,
  ov_user_id: null,
  ov_role: null,
  has_ov_key: false,
  key_synced_at: null,
  must_change_password: true,
  is_env_admin: false,
};

function meResponse(mustChangePassword: boolean, isEnvAdmin = false) {
  return {
    data: {
      code: 0,
      msg: "获取成功",
      data: { ...OV_ME, must_change_password: mustChangePassword, is_env_admin: isEnvAdmin },
      status_code: 200,
      success: true,
    },
  };
}

/** 测试用消息与 `@/locales` 的加载结果一致：两个大文件 + OV 域分域文案（`changePassword.*` 在后者） */
const zhMessages = { ...zh, ...zhOvChangePassword };

/** 模拟「登录流程已加载 OV 身份」后进入改密页；isEnvAdmin=true 模拟 .env 超管身份 */
async function mountChangePassword(mustChangePassword = true, isEnvAdmin = false) {
  const pinia = createPinia();
  setActivePinia(pinia);
  const userStore = useUserStore(pinia);
  mocks.getMe.mockResolvedValue(meResponse(mustChangePassword, isEnvAdmin));
  await userStore.loadOvMe();

  const i18n = createI18n({
    legacy: false,
    locale: "zh",
    fallbackLocale: "zh",
    messages: { zh: zhMessages },
  });

  const wrapper = mount(ChangePasswordView, {
    global: {
      plugins: [pinia, i18n],
    },
  });
  await flushPromises();
  return { wrapper, userStore };
}

const OLD_PASSWORD = "input[data-testid='old-password']";
const NEW_PASSWORD = "input[data-testid='new-password']";
const CONFIRM_PASSWORD = "input[data-testid='confirm-password']";

type ChangePasswordWrapper = Awaited<ReturnType<typeof mountChangePassword>>["wrapper"];

async function fillForm(
  wrapper: ChangePasswordWrapper,
  oldPassword: string,
  newPassword: string,
  confirmPassword: string
) {
  await wrapper.find(OLD_PASSWORD).setValue(oldPassword);
  await wrapper.find(NEW_PASSWORD).setValue(newPassword);
  await wrapper.find(CONFIRM_PASSWORD).setValue(confirmPassword);
}

describe("强制改密页 (/change-password)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    sessionStorage.clear();
    mocks.changePassword.mockResolvedValue({
      data: { code: 0, msg: "修改密码成功", data: null, status_code: 200, success: true },
    });
    mocks.redirectToLogin.mockResolvedValue(undefined);
  });

  it("强制改密态渲染品牌、告警与三个密码字段", async () => {
    const { wrapper } = await mountChangePassword(true);

    expect(wrapper.text()).toContain("OpenViking Dashboard");
    expect(wrapper.find("[role='alert']").text()).toContain("首次登录或密码已重置，请修改密码");
    expect(wrapper.find(OLD_PASSWORD).exists()).toBe(true);
    expect(wrapper.find(NEW_PASSWORD).exists()).toBe(true);
    expect(wrapper.find(CONFIRM_PASSWORD).exists()).toBe(true);
    expect(wrapper.find("button[data-testid='change-password-submit']").exists()).toBe(true);
    expect(wrapper.find("button[data-testid='change-password-logout']").exists()).toBe(true);
    // D6：首期仅本地认证，不出现 LDAP 入口
    expect(wrapper.html()).not.toMatch(/ldap/i);
  });

  it("非强制改密态（must_change_password=false）不渲染告警", async () => {
    const { wrapper } = await mountChangePassword(false);

    expect(wrapper.find("[role='alert']").exists()).toBe(false);
    expect(wrapper.text()).toContain("修改密码");
    // M17 定向小修轮 M2（评审收紧）：非强制且非超管形态下表单照常渲染
    // （现网「test_change_password_form_still_renders_for_local_user」的直接断言落点）
    expect(wrapper.find(OLD_PASSWORD).exists()).toBe(true);
    expect(wrapper.find(NEW_PASSWORD).exists()).toBe(true);
    expect(wrapper.find(CONFIRM_PASSWORD).exists()).toBe(true);
    expect(wrapper.find("[data-testid='change-password-submit']").exists()).toBe(true);
  });

  it("直接刷新进入时（OV 身份未加载且带 token）由页面补拉 /ov_user/me 还原强制改密态", async () => {
    localStorage.clear();
    sessionStorage.clear();
    Auth.setTokens("test-access-token", "test-refresh-token", true);
    const pinia = createPinia();
    setActivePinia(pinia);
    mocks.getMe.mockResolvedValue(meResponse(true));

    const wrapper = mount(ChangePasswordView, {
      global: {
        plugins: [
          pinia,
          createI18n({
            legacy: false,
            locale: "zh",
            fallbackLocale: "zh",
            messages: { zh: zhMessages },
          }),
        ],
      },
    });
    await flushPromises();

    expect(mocks.getMe).toHaveBeenCalledTimes(1);
    expect(wrapper.find("[role='alert']").exists()).toBe(true);
    expect(useUserStore(pinia).mustChangePassword).toBe(true);
  });

  it("空表单提交被校验拦截，不调用改密 API", async () => {
    const { wrapper } = await mountChangePassword(true);

    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(mocks.changePassword).not.toHaveBeenCalled();
    await vi.waitFor(() => expect(wrapper.text()).toContain("请输入原密码"));
    await vi.waitFor(() => expect(wrapper.text()).toContain("请输入新密码"));
    await vi.waitFor(() => expect(wrapper.text()).toContain("请再次输入新密码"));
  });

  it("新密码长度不足 8 位时被拦截，不调用改密 API", async () => {
    const { wrapper } = await mountChangePassword(true);

    await fillForm(wrapper, "OldPass123", "Ab1", "Ab1");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(mocks.changePassword).not.toHaveBeenCalled();
    await vi.waitFor(() => expect(wrapper.text()).toContain("新密码长度不能少于 8 位"));
  });

  it("新密码仅含单一字符类别时不满足强度要求，不调用改密 API", async () => {
    const { wrapper } = await mountChangePassword(true);

    await fillForm(wrapper, "OldPass123", "abcdefgh", "abcdefgh");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(mocks.changePassword).not.toHaveBeenCalled();
    await vi.waitFor(() =>
      expect(wrapper.text()).toContain("密码需包含字母、数字、符号中的至少两类")
    );
  });

  it("两次新密码不一致时校验失败，不调用改密 API", async () => {
    const { wrapper } = await mountChangePassword(true);

    await fillForm(wrapper, "OldPass123", "NewPass2026!", "Different2026!");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(mocks.changePassword).not.toHaveBeenCalled();
    await vi.waitFor(() => expect(wrapper.text()).toContain("两次输入的新密码不一致"));
  });

  it("合法提交只向 /ov_user/change-password 提交 old_password / new_password，清除门禁并回登录页", async () => {
    const { wrapper, userStore } = await mountChangePassword(true);

    await fillForm(wrapper, "OldPass123", "NewPass2026!", "NewPass2026!");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(mocks.changePassword).toHaveBeenCalledTimes(1);
    // 契约：请求体仅两个字段，confirm_password 只做前端一致性校验
    expect(mocks.changePassword).toHaveBeenCalledWith({
      old_password: "OldPass123",
      new_password: "NewPass2026!",
    });
    expect(userStore.mustChangePassword).toBe(false);
    expect(mocks.messageSuccess).toHaveBeenCalledWith("修改密码成功");
    expect(mocks.redirectToLogin.mock.calls).toEqual([[]]);
  });

  it("改密接口失败时保留强制改密状态且不跳转（错误由 HTTP 拦截器提示）", async () => {
    const { wrapper, userStore } = await mountChangePassword(true);
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    mocks.changePassword.mockRejectedValue(new Error("原密码输入错误"));

    await fillForm(wrapper, "WrongOld123", "NewPass2026!", "NewPass2026!");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(mocks.changePassword).toHaveBeenCalledTimes(1);
    expect(userStore.mustChangePassword).toBe(true);
    expect(mocks.redirectToLogin).not.toHaveBeenCalled();
    expect(mocks.messageSuccess).not.toHaveBeenCalled();
  });

  it("点击退出登录清理会话并回登录页（不携带 redirect 回跳改密页）", async () => {
    const { wrapper, userStore } = await mountChangePassword(true);
    const logoutSpy = vi.spyOn(userStore, "logout").mockResolvedValue(undefined);
    const { router } = await import("@/router");

    await wrapper.find("button[data-testid='change-password-logout']").trigger("click");
    await flushPromises();

    expect(logoutSpy).toHaveBeenCalledTimes(1);
    expect(logoutSpy).toHaveBeenCalledWith({ navigate: false });
    expect(router.replace).toHaveBeenCalledTimes(1);
    expect(router.replace).toHaveBeenCalledWith({ name: "Login" });
  });

  it("退出接口失败时仍回登录页", async () => {
    const { wrapper, userStore } = await mountChangePassword(true);
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    vi.spyOn(userStore, "logout").mockRejectedValue(new Error("logout failed"));
    const { router } = await import("@/router");

    await wrapper.find("button[data-testid='change-password-logout']").trigger("click");
    await flushPromises();

    expect(router.replace).toHaveBeenCalledWith({ name: "Login" });
  });

  it("超管账号（is_env_admin=true）仅显示 .env 提示，不渲染改密表单（现网 ChangePasswordPage.test「超管账号进入改密页仅显示 .env 提示」）", async () => {
    const { wrapper } = await mountChangePassword(false, true);

    // 标题为「修改密码」，提示文案逐字对照现网（01 AUTH-3）
    expect(wrapper.text()).toContain("OpenViking Dashboard");
    expect(wrapper.find("h1").text()).toBe("修改密码");
    expect(wrapper.find("[data-testid='env-admin-hint']").text()).toContain(
      "超管账号密码仅可通过 .env 配置修改，修改后重启服务生效"
    );

    // 不渲染表单与退出出口（现网超管卡片只有标题 + 提示）
    expect(wrapper.find(OLD_PASSWORD).exists()).toBe(false);
    expect(wrapper.find(NEW_PASSWORD).exists()).toBe(false);
    expect(wrapper.find(CONFIRM_PASSWORD).exists()).toBe(false);
    expect(wrapper.find("[data-testid='change-password-submit']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='change-password-logout']").exists()).toBe(false);
    expect(wrapper.text()).not.toContain("首次登录或密码已重置");
  });
});
