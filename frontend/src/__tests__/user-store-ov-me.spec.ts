/**
 * 用户 store 的 OV 身份加载单元测试
 *
 * `must_change_password` 的唯一来源是 `GET /ov_user/me`：
 * - `loadOvMe()` 用 `data.must_change_password === true`（严格布尔）置位；
 * - `login()` 在 FA 用户信息之后加载 OV 身份；
 * - 登出 / 清空用户信息时一并重置。
 */
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  login: vi.fn(),
  getMe: vi.fn(),
  getCurrentUserInfo: vi.fn(),
  getInitConfig: vi.fn(),
  logout: vi.fn(),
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
    login: mocks.login,
    logout: mocks.logout,
    refreshToken: vi.fn(),
  },
}));

vi.mock("@/api/module_system/user", () => ({
  default: {
    getCurrentUserInfo: mocks.getCurrentUserInfo,
  },
}));

vi.mock("@/api/module_system/params", () => ({
  default: {
    getInitConfig: mocks.getInitConfig,
  },
}));

vi.mock("@/api/ov/user", () => ({
  default: {
    getMe: mocks.getMe,
    changePassword: vi.fn(),
  },
}));

import { useUserStore } from "@stores";

const OV_ME = {
  id: 7,
  username: "ov_member",
  role: "user",
  is_active: true,
  tenant_id: 3,
  account_id: "team-a",
  ov_user_id: "u-1",
  ov_role: "member",
  has_ov_key: true,
  key_synced_at: null,
  must_change_password: false,
  is_env_admin: false,
};

function meResponse(data: unknown) {
  return { data: { code: 0, msg: "获取成功", data, status_code: 200, success: true } };
}

describe("userStore — OV 身份（/ov_user/me）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    sessionStorage.clear();
    setActivePinia(createPinia());
    mocks.getMe.mockResolvedValue(meResponse(OV_ME));
    mocks.login.mockResolvedValue({
      data: {
        code: 0,
        msg: "登录成功",
        data: { access_token: "at", refresh_token: "rt", token_type: "bearer", expires_in: 3600 },
      },
    });
    mocks.getCurrentUserInfo.mockResolvedValue({
      data: { code: 0, msg: "ok", data: { id: 7, username: "ov_member", menus: [] } },
    });
    mocks.getInitConfig.mockResolvedValue({ data: { code: 0, msg: "ok", data: [] } });
  });

  it("初始状态：OV 身份未加载，门禁关闭", () => {
    const userStore = useUserStore();

    expect(userStore.ovMe).toBeNull();
    expect(userStore.ovMeLoaded).toBe(false);
    expect(userStore.mustChangePassword).toBe(false);
  });

  it("loadOvMe 写入 ovMe，并以严格布尔 must_change_password === true 置位", async () => {
    const userStore = useUserStore();
    mocks.getMe.mockResolvedValue(meResponse({ ...OV_ME, must_change_password: true }));

    await userStore.loadOvMe();

    expect(mocks.getMe).toHaveBeenCalledTimes(1);
    expect(userStore.ovMe).toMatchObject({ id: 7, username: "ov_member", role: "user" });
    expect(userStore.ovMeLoaded).toBe(true);
    expect(userStore.mustChangePassword).toBe(true);
  });

  it("must_change_password 为 false 或非布尔真值时门禁保持关闭", async () => {
    const userStore = useUserStore();

    mocks.getMe.mockResolvedValue(meResponse({ ...OV_ME, must_change_password: false }));
    await userStore.loadOvMe();
    expect(userStore.mustChangePassword).toBe(false);

    mocks.getMe.mockResolvedValue(meResponse({ ...OV_ME, must_change_password: "true" }));
    await userStore.loadOvMe();
    expect(userStore.mustChangePassword).toBe(false);
  });

  it("login() 在 FA 用户信息之后加载 /ov_user/me，且门禁标记随之生效", async () => {
    const userStore = useUserStore();
    mocks.getMe.mockResolvedValue(meResponse({ ...OV_ME, must_change_password: true }));

    await userStore.login({ username: "ov_member", password: "Secret123!" });

    expect(mocks.login).toHaveBeenCalledTimes(1);
    expect(mocks.getCurrentUserInfo).toHaveBeenCalledTimes(1);
    expect(mocks.getMe).toHaveBeenCalledTimes(1);
    expect(userStore.isLogin).toBe(true);
    expect(userStore.ovMeLoaded).toBe(true);
    expect(userStore.mustChangePassword).toBe(true);
  });

  it("M15a.4 login() 在 /ov_user/me 非 401/403 失败时回滚已存 token（resetAllState）", async () => {
    const userStore = useUserStore();
    const { HttpError } = await import("@utils/http");
    mocks.getMe.mockRejectedValue(new HttpError("服务端异常", 500));

    await expect(userStore.login({ username: "ov_member", password: "Secret123!" })).rejects.toThrow(
      "服务端异常"
    );

    // 已存 token 回滚：内存态清空，Auth.clearAuth 同步清 localStorage
    expect(userStore.accessToken).toBe("");
    expect(localStorage.getItem("accessToken")).toBeNull();
    // OV 身份与登录态一并重置
    expect(userStore.ovMeLoaded).toBe(false);
    expect(userStore.isLogin).toBe(false);
  });

  it("M15a.4 login() 在 /ov_user/me 401/403 失败时保留 token（守卫走登录页落点）", async () => {
    const userStore = useUserStore();
    const { HttpError } = await import("@utils/http");
    mocks.getMe.mockRejectedValue(new HttpError("登录已失效", 401));

    await expect(userStore.login({ username: "ov_member", password: "Secret123!" })).rejects.toThrow(
      "登录已失效"
    );

    // 401/403 不回滚：token 保留，由守卫的 ovMeLoadFailed 机制承接
    expect(userStore.accessToken).toBe("at");
    expect(userStore.isLogin).toBe(false);
  });

  it("login() 在 /ov_user/me 失败时抛出（不静默吞错）", async () => {
    const userStore = useUserStore();
    mocks.getMe.mockRejectedValue(new Error("ov_user/me unavailable"));

    await expect(userStore.login({ username: "ov_member", password: "Secret123!" })).rejects.toThrow(
      "ov_user/me unavailable"
    );
    expect(userStore.ovMeLoaded).toBe(false);
    expect(userStore.mustChangePassword).toBe(false);
  });

  it("setMustChangePassword(false) 清除门禁标记并同步 ovMe", async () => {
    const userStore = useUserStore();
    mocks.getMe.mockResolvedValue(meResponse({ ...OV_ME, must_change_password: true }));
    await userStore.loadOvMe();

    userStore.setMustChangePassword(false);

    expect(userStore.mustChangePassword).toBe(false);
    expect(userStore.ovMe?.must_change_password).toBe(false);
    expect(userStore.ovMeLoaded).toBe(true);
  });

  it("resetAllState 清空 OV 身份与门禁标记", async () => {
    const userStore = useUserStore();
    mocks.getMe.mockResolvedValue(meResponse({ ...OV_ME, must_change_password: true }));
    await userStore.loadOvMe();

    userStore.resetAllState();

    expect(userStore.ovMe).toBeNull();
    expect(userStore.ovMeLoaded).toBe(false);
    expect(userStore.mustChangePassword).toBe(false);
  });
});
