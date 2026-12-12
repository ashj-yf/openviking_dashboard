import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { createI18n } from "vue-i18n";
import { createMemoryHistory, createRouter } from "vue-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import zh from "@/locales/langs/zh.json";
import zhOvChangePassword from "@/locales/langs/ov/change-password.zh.json";

const authMocks = vi.hoisted(() => ({
  getCaptcha: vi.fn(),
  sliderComplete: vi.fn(),
  login: vi.fn(),
  getConfig: vi.fn(),
}));

vi.mock("@/router", () => ({
  HOME_PAGE_PATH: "/home",
  router: {
    currentRoute: { value: { path: "/login", fullPath: "/login" } },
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

vi.mock("@/api/module_system/auth", () => ({
  default: {
    getCaptcha: authMocks.getCaptcha,
    sliderComplete: authMocks.sliderComplete,
    login: authMocks.login,
    refreshToken: vi.fn(),
    logout: vi.fn(),
  },
}));

vi.mock("@/api/module_system/params", () => ({
  default: {
    getInitConfig: authMocks.getConfig,
  },
}));

vi.mock("@/api/ov/user", () => ({
  default: {
    getMe: vi.fn().mockResolvedValue({
      data: {
        code: 0,
        msg: "ok",
        data: {
          id: 1,
          username: "admin",
          role: "admin",
          is_active: true,
          tenant_id: null,
          account_id: null,
          ov_user_id: null,
          ov_role: null,
          has_ov_key: false,
          key_synced_at: null,
          must_change_password: false,
          is_env_admin: false,
        },
      },
    }),
    changePassword: vi.fn(),
  },
}));

vi.mock("@/api/module_system/user", () => ({
  default: {
    getCurrentUserInfo: vi.fn().mockResolvedValue({
      data: { code: 0, msg: "ok", data: { id: 1, username: "admin", menus: [] } },
    }),
  },
}));

// 仅替换 ElNotification 为探针：其余导出保持真实实现（ElForm 校验、ElMessage 等均按真实行为跑）
vi.mock("element-plus", async (importOriginal) => {
  const actual = await importOriginal<typeof import("element-plus")>();
  return {
    ...actual,
    ElNotification: Object.assign(vi.fn(), actual.ElNotification) as typeof actual.ElNotification,
  };
});

import { ElNotification } from "element-plus";
import LoginView from "@/views/module_system/auth/login/index.vue";
import { useConfigStore, useUserStore } from "@stores";

/** 测试用消息与 `@/locales` 的加载结果一致：两个大文件 + OV 域分域文案 */
function createTestI18n() {
  return createI18n({
    legacy: false,
    locale: "zh",
    fallbackLocale: "zh",
    messages: { zh: { ...zh, ...zhOvChangePassword } },
  });
}

async function mountLoginView() {
  const pinia = createPinia();
  setActivePinia(pinia);

  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/login", name: "Login", component: { template: "<div />" } },
      { path: "/change-password", name: "ChangePassword", component: { template: "<div />" } },
      { path: "/", name: "Root", component: { template: "<div />" } },
      { path: "/home", name: "Home", component: { template: "<div />" } },
    ],
  });
  await router.push("/login");
  await router.isReady();

  const configStore = useConfigStore(pinia);
  vi.spyOn(configStore, "getConfig").mockResolvedValue(undefined);

  const wrapper = mount(LoginView, {
    global: {
      plugins: [pinia, router, createTestI18n()],
      stubs: {
        FaAuthTopBar: { template: '<header data-testid="top-bar">OpenViking Dashboard</header>' },
        FaLoginLeftView: { template: '<div data-testid="left-view">OpenViking Dashboard</div>' },
        FaLoginCenterBackdrop: { template: "<div />" },
        FaSvgIcon: { template: "<span />" },
        FaPuzzleCaptcha: { template: '<div data-testid="puzzle-captcha" />' },
      },
    },
  });

  await flushPromises();
  return { wrapper, router, pinia };
}

describe("OpenViking Dashboard 登录页", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    sessionStorage.clear();
    authMocks.getCaptcha.mockResolvedValue({
      data: {
        code: 0,
        msg: "ok",
        data: { enable: false, key: "", img_base: "", piece_base: "" },
      },
    });
  });

  it("展示 OpenViking Dashboard 标题、账号/密码输入框与提交按钮，不含 LDAP 及演示账号入口", async () => {
    const { wrapper } = await mountLoginView();
    const text = wrapper.text();
    const html = wrapper.html();

    // 品牌标题
    expect(wrapper.find('[data-testid="login-title"]').text()).toContain("OpenViking Dashboard");

    // 账号、密码输入框与提交按钮存在且默认未自动填充演示账号
    const usernameInput = wrapper.find("input[data-testid='login-username']");
    const passwordInput = wrapper.find("input[data-testid='login-password']");
    const submitBtn = wrapper.find("button[data-testid='login-submit']");

    expect(usernameInput.exists()).toBe(true);
    expect(passwordInput.exists()).toBe(true);
    expect(submitBtn.exists()).toBe(true);
    expect((usernameInput.element as HTMLInputElement).value).toBe("");
    expect((passwordInput.element as HTMLInputElement).value).toBe("");

    // D6 裁决：严禁包含 LDAP 绑定/登录切换
    expect(html).not.toMatch(/ldap/i);

    // 严禁包含演示账号快捷按钮、注册/找回密码、第三方 OAuth 与 GitHub/Gitee 外链
    expect(text).not.toContain("快速选择账号");
    expect(text).not.toContain("超级管理员");
    expect(text).not.toContain("忘记密码");
    expect(text).not.toContain("手机号登录");
    expect(text).not.toContain("扫码登录");
    expect(text).not.toContain("注册");
    expect(html).not.toMatch(/github\.com|gitee\.com/i);
  });

  it("提交合法凭据且返回 must_change_password=true 时重定向至 /change-password", async () => {
    const { wrapper, router, pinia } = await mountLoginView();
    const userStore = useUserStore(pinia);
    const loginSpy = vi.spyOn(userStore, "login").mockImplementation(async () => {
      userStore.setMustChangePassword(true);
      userStore.setLoginStatus(true);
    });
    const replaceSpy = vi.spyOn(router, "replace");

    await wrapper.find("input[data-testid='login-username']").setValue("ov_admin");
    await wrapper.find("input[data-testid='login-password']").setValue("InitPass123!");
    await wrapper.find("button[data-testid='login-submit']").trigger("click");
    await flushPromises();

    expect(loginSpy).toHaveBeenCalledTimes(1);
    expect(loginSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        username: "ov_admin",
        password: "InitPass123!",
      })
    );
    expect(replaceSpy).toHaveBeenCalledWith({ path: "/change-password" });
  });

  it("空表单提交：校验失败走提前返回，不弹未知错误通知、不清字段错误、不多发验证码请求", async () => {
    const { wrapper } = await mountLoginView();
    const errorSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    const captchaCallsAfterMount = authMocks.getCaptcha.mock.calls.length;

    await wrapper.find("button[data-testid='login-submit']").trigger("click");
    await flushPromises();
    await vi.waitFor(() => expect(wrapper.text()).toContain("请输入账号"));

    // 回归：ElForm validate() 的 reject 若落入 handleSubmit 外层 catch，会走到这里
    const unexpectedErrors = errorSpy.mock.calls.filter((call) =>
      String(call[0]).includes("[Login] Unexpected error")
    );
    expect(unexpectedErrors).toHaveLength(0);
    expect(ElNotification).not.toHaveBeenCalled();
    expect((document.body.textContent ?? "")).not.toContain("[object Object]");

    // formKey++ 会重挂表单清掉字段错误；catch 分支还会多发一次验证码请求
    expect(wrapper.text()).toContain("请输入账号");
    expect(wrapper.text()).toContain("请输入密码");
    expect(authMocks.getCaptcha).toHaveBeenCalledTimes(captchaCallsAfterMount);
    expect(authMocks.login).not.toHaveBeenCalled();

    errorSpy.mockRestore();
  });

  it("M15a.4 登录回车防重入：密码框回车（双路径 submit）只并发提交一次", async () => {
    const { wrapper, pinia } = await mountLoginView();
    const userStore = useUserStore(pinia);
    const loginSpy = vi.spyOn(userStore, "login").mockImplementation(async () => {
      userStore.setLoginStatus(true);
    });

    await wrapper.find("input[data-testid='login-username']").setValue("ov_admin");
    const passwordInput = wrapper.find("input[data-testid='login-password']");
    await passwordInput.setValue("InitPass123!");

    // 密码框回车同时命中输入框 onPasswordKeyup 与表单 @keyup.enter 两条 submit 路径
    await passwordInput.trigger("keyup.enter");

    // 同一事件循环内的重复触发被 loading 标记挡下：login 只发起一次
    await flushPromises();
    expect(loginSpy).toHaveBeenCalledTimes(1);
  });

  it("账密错误时展示统一错误提示、保留用户名且不写入 token（现网 LoginPage 对应用例）", async () => {
    const { wrapper, pinia } = await mountLoginView();
    const userStore = useUserStore(pinia);
    const { HttpError } = await import("@utils");
    const errorSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);

    // 账密错误 → 真实 userStore.login 在 AuthAPI.login 即被拦截器拒绝（HttpError），
    // 后端 msg 的统一提示由 FA 系统域拦截器全局 toast 给出（http-error-message.spec
    // 「FA 系统域错误行为不变（仍弹全局 toast）」已钉住该通道）；本用例断言视图层
    // 不二次提示、输入保留、token 不落。
    authMocks.login.mockRejectedValue(new HttpError("用户名或密码错误", 400));

    await wrapper.find("input[data-testid='login-username']").setValue("ov_admin");
    await wrapper.find("input[data-testid='login-password']").setValue("WrongPass!");
    await wrapper.find("button[data-testid='login-submit']").trigger("click");
    await flushPromises();

    // HttpError 分支不触发视图兜底通知（无 [object Object]、无 Unexpected error）
    expect(ElNotification).not.toHaveBeenCalled();
    const unexpectedErrors = errorSpy.mock.calls.filter((call) =>
      String(call[0]).includes("[Login] Unexpected error")
    );
    expect(unexpectedErrors).toHaveLength(0);
    expect((document.body.textContent ?? "")).not.toContain("[object Object]");

    // 保留用户名（失败后表单重挂不清输入）
    await vi.waitFor(() => {
      const usernameInput = wrapper.find("input[data-testid='login-username']");
      expect((usernameInput.element as HTMLInputElement).value).toBe("ov_admin");
    });

    // 不写入 token、不置登录态与强制改密门禁（login 在 AuthAPI 即失败，未走 setTokens）
    expect(userStore.isLogin).toBe(false);
    expect(userStore.accessToken).toBe("");
    expect(localStorage.getItem("accessToken")).toBeNull();
    expect(userStore.mustChangePassword).toBe(false);

    // 登录页停留：未被导航走
    expect(wrapper.find("input[data-testid='login-username']").exists()).toBe(true);

    errorSpy.mockRestore();
  });
});
