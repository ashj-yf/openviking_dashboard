/**
 * 强制改密路由守卫（must_change_password 门禁）单元测试
 *
 * 门禁标记唯一来源：`GET /ov_user/me` 的 `data.must_change_password === true`。
 * - true：访问除 `/login`、`/change-password` 外的任意路由强制重定向至 `/change-password`
 * - false：正常放行
 * - `/ov_user/me` 加载失败：不循环重定向，走常规错误处理落点（401/403 → /login，其余 → /500）
 */
import { createPinia, setActivePinia } from "pinia";
import { createMemoryHistory, createRouter } from "vue-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  getMe: vi.fn(),
  consoleError: vi.fn(),
}));

vi.mock("@/router/routes", () => ({
  CHANGE_PASSWORD_PATH: "/change-password",
  ROUTE_PATH_LOGIN_ALT: "/auth/login",
  IframeRouteManager: {
    getInstance: () => ({
      save: vi.fn(),
      clear: vi.fn(),
    }),
  },
}));

vi.mock("@/router/index", () => ({
  HOME_PAGE_PATH: "/home",
}));

vi.mock("@utils/ui", () => ({
  NProgress: {
    start: vi.fn(),
    done: vi.fn(),
  },
}));

vi.mock("@utils/navigation", () => ({
  setPageTitle: vi.fn(),
  setWorktab: vi.fn(),
}));

vi.mock("@/api/ov/user", () => ({
  default: {
    getMe: mocks.getMe,
    changePassword: vi.fn(),
  },
}));

import { Auth } from "@utils/auth";
import { HttpError } from "@utils/http";
import { useUserStore } from "@stores";
import {
  checkMustChangePasswordRedirect,
  resolveOvMeLoadFailure,
  setupBeforeEachGuard,
} from "@/router/guards";
import { refreshState, resetRouteInitState } from "@/router/refresh";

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
  must_change_password: false,
  is_env_admin: false,
};

function meResponse(mustChangePassword: boolean) {
  return {
    data: { code: 0, msg: "获取成功", data: { ...OV_ME, must_change_password: mustChangePassword } },
  };
}

function createTestRouter() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/login", name: "Login", component: { template: "<div>login</div>" } },
      {
        path: "/change-password",
        name: "ChangePassword",
        component: { template: "<div>change-password</div>" },
      },
      { path: "/home", name: "Home", component: { template: "<div>home</div>" } },
      { path: "/system/user", name: "User", component: { template: "<div>user</div>" } },
      { path: "/404", name: "404", component: { template: "<div>404</div>" } },
      { path: "/500", name: "500", component: { template: "<div>500</div>" } },
    ],
  });
  setupBeforeEachGuard(router);
  return router;
}

describe("强制改密路由守卫（must_change_password 门禁）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    sessionStorage.clear();
    setActivePinia(createPinia());
    refreshState.pendingLoading = false;
    refreshState.routeInitFailed = false;
    refreshState.dynamicRoutesRegistered = true;
    refreshState.ovMeLoadFailed = false;
    mocks.getMe.mockResolvedValue(meResponse(false));
    vi.spyOn(console, "error").mockImplementation(() => undefined);
  });

  describe("纯判定函数", () => {
    it("must_change_password=true 拦截业务路由，放行 /change-password 与 /login", () => {
      expect(checkMustChangePasswordRedirect("/home", true)).toEqual({
        path: "/change-password",
        replace: true,
      });
      expect(checkMustChangePasswordRedirect("/system/user", true)).toEqual({
        path: "/change-password",
        replace: true,
      });
      expect(checkMustChangePasswordRedirect("/404", true)).toEqual({
        path: "/change-password",
        replace: true,
      });
      expect(checkMustChangePasswordRedirect("/change-password", true)).toBeUndefined();
      expect(checkMustChangePasswordRedirect("/login", true)).toBeUndefined();
    });

    it("must_change_password=false 时放行任意路由", () => {
      expect(checkMustChangePasswordRedirect("/home", false)).toBeUndefined();
      expect(checkMustChangePasswordRedirect("/system/user", false)).toBeUndefined();
    });

    it("/ov_user/me 加载失败的落点：401/403 → /login（置放行登录页标记），其余 → /500 并标记路由初始化失败", () => {
      expect(resolveOvMeLoadFailure(new HttpError("未认证", 401))).toBe("/login");
      expect(refreshState.routeInitFailed).toBe(false);
      expect(refreshState.ovMeLoadFailed).toBe(true);

      refreshState.ovMeLoadFailed = false;
      expect(resolveOvMeLoadFailure(new HttpError("无权限", 403))).toBe("/login");
      expect(refreshState.routeInitFailed).toBe(false);
      expect(refreshState.ovMeLoadFailed).toBe(true);

      refreshState.ovMeLoadFailed = false;

      expect(resolveOvMeLoadFailure(new HttpError("服务端异常", 500))).toBe("/500");
      expect(refreshState.routeInitFailed).toBe(true);

      refreshState.routeInitFailed = false;
      expect(resolveOvMeLoadFailure(new Error("Network Error"))).toBe("/500");
      expect(refreshState.routeInitFailed).toBe(true);
    });
  });

  describe("守卫集成", () => {
    it("带 token 启动时先加载 /ov_user/me；must_change_password=true 则业务路由重定向至 /change-password", async () => {
      Auth.setTokens("test-access-token", "test-refresh-token", true);
      mocks.getMe.mockResolvedValue(meResponse(true));

      const router = createTestRouter();
      await router.push("/system/user");
      await router.isReady();

      expect(mocks.getMe).toHaveBeenCalledTimes(1);
      expect(router.currentRoute.value.path).toBe("/change-password");
      expect(useUserStore().mustChangePassword).toBe(true);
    });

    it("OV 身份每次会话只加载一次：门禁拦截后的后续导航不再重复请求 /ov_user/me", async () => {
      Auth.setTokens("test-access-token", "test-refresh-token", true);
      mocks.getMe.mockResolvedValue(meResponse(true));

      const router = createTestRouter();
      await router.push("/system/user");
      await router.push("/home");
      await router.push("/404");

      expect(mocks.getMe).toHaveBeenCalledTimes(1);
      expect(router.currentRoute.value.path).toBe("/change-password");
    });

    it("must_change_password=true：/change-password 可正常访问；手动访问 /login 被送回 /change-password（登出走改密页入口）", async () => {
      Auth.setTokens("test-access-token", "test-refresh-token", true);
      const userStore = useUserStore();
      mocks.getMe.mockResolvedValue(meResponse(true));
      await userStore.loadOvMe();

      const router = createTestRouter();
      await router.push("/change-password");
      expect(router.currentRoute.value.path).toBe("/change-password");

      // 已登录用户访问 /login 先被弹回首页，首页受门禁拦截 → 最终落回 /change-password，不循环
      await router.push("/login");
      expect(router.currentRoute.value.path).toBe("/change-password");
      // 仅测试准备阶段调用过一次，导航过程未重复请求 /ov_user/me
      expect(mocks.getMe).toHaveBeenCalledTimes(1);
    });

    it("must_change_password=false：正常放行业务路由", async () => {
      Auth.setTokens("test-access-token", "test-refresh-token", true);

      const router = createTestRouter();
      await router.push("/system/user");
      await router.isReady();

      expect(mocks.getMe).toHaveBeenCalledTimes(1);
      expect(router.currentRoute.value.path).toBe("/system/user");
    });

    it("门禁豁免路由不触发 /ov_user/me：/change-password 在接口不可用时仍可进入（不循环重定向）", async () => {
      Auth.setTokens("test-access-token", "test-refresh-token", true);
      mocks.getMe.mockRejectedValue(new HttpError("Not Found", 404));

      const router = createTestRouter();
      await router.push("/change-password");
      await router.isReady();

      expect(mocks.getMe).not.toHaveBeenCalled();
      expect(router.currentRoute.value.path).toBe("/change-password");
    });

    it("/ov_user/me 加载失败（500）：进入 /500 且不循环重定向，/500 可正常访问", async () => {
      Auth.setTokens("test-access-token", "test-refresh-token", true);
      mocks.getMe.mockRejectedValue(new HttpError("服务端异常", 500));

      const router = createTestRouter();
      await router.push("/system/user");
      await router.isReady();

      expect(mocks.getMe).toHaveBeenCalledTimes(1);
      expect(router.currentRoute.value.path).toBe("/500");
      expect(refreshState.routeInitFailed).toBe(true);

      await router.push("/500");
      expect(router.currentRoute.value.path).toBe("/500");
      expect(mocks.getMe).toHaveBeenCalledTimes(1);
    });

    it.each([
      ["401", new HttpError("登录已失效", 401)],
      ["403", new HttpError("无权限", 403)],
    ])("/ov_user/me 加载失败（%s）：回登录页，且 token 仍在时 /login 可停留、不循环重定向", async (_label, error) => {
      Auth.setTokens("test-access-token", "test-refresh-token", true);
      mocks.getMe.mockRejectedValue(error);

      const router = createTestRouter();
      await router.push("/system/user");
      await router.isReady();

      expect(mocks.getMe).toHaveBeenCalledTimes(1);
      expect(router.currentRoute.value.path).toBe("/login");
      expect(refreshState.routeInitFailed).toBe(false);
      expect(refreshState.ovMeLoadFailed).toBe(true);

      // 显式访问 /login：放行停留（不再被「已登录跳首页」弹回而反复触发 /ov_user/me）
      await router.push("/login");
      expect(router.currentRoute.value.path).toBe("/login");
      expect(mocks.getMe).toHaveBeenCalledTimes(1);
    });

    it("重新登录（resetRouteInitState）后清失败标记，再次进入业务路由会重新加载 /ov_user/me", async () => {
      Auth.setTokens("test-access-token", "test-refresh-token", true);
      mocks.getMe.mockRejectedValueOnce(new HttpError("登录已失效", 401));

      const router = createTestRouter();
      await router.push("/system/user");
      expect(router.currentRoute.value.path).toBe("/login");

      resetRouteInitState();
      expect(refreshState.ovMeLoadFailed).toBe(false);
      // 动态路由（菜单）加载不在本用例范围，保持已注册状态
      refreshState.dynamicRoutesRegistered = true;

      await router.push("/system/user");
      expect(mocks.getMe).toHaveBeenCalledTimes(2);
      expect(router.currentRoute.value.path).toBe("/system/user");
    });

    it("未登录访问 /change-password 重定向至 /login，且不请求 /ov_user/me", async () => {
      const router = createTestRouter();
      await router.push("/change-password");
      await router.isReady();

      expect(router.currentRoute.value.path).toBe("/login");
      expect(mocks.getMe).not.toHaveBeenCalled();
    });
  });
});
