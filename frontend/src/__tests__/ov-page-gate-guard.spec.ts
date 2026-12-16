/**
 * M15a.2 守卫行为清单移植——现网 permissions-guard.test.tsx / AppRoutes.test.tsx 守卫断言
 * 在 FA 守卫体系下的等价用例（映射表见 task-M15a-report.md）：
 *
 * - 未登录重定向登录页（AppRoutes #1）
 * - 三档角色登录后落到各自首页（现网 HomeRedirect → homePathFor）
 * - 无权限 403：user 访问 /overview、/audit-logs 重定向 /403；user 直连 /tenants/5 被 403
 * - team_admin 可进入 admin|team_admin 共享区域（/overview、/audit-logs）
 * - 未知路径回落 catch-all 404（页面不存在），不误入 403
 * - must_change_password=true 时错误页（/403、/404）不豁免改密门禁（M12 评审裁决 d）
 *
 * 前置约定（同 must-change-password-guard.spec.ts）：真实 pinia + getMe 替身 +
 * createTestRouter；动态路由注册态（dynamicRoutesRegistered=true）下直接向 menuStore
 * 灌入「当前角色菜单」替身——FA 菜单即权限（后端按角色下发）。
 */
import { createPinia, setActivePinia } from "pinia";
import { createMemoryHistory, createRouter, type Router } from "vue-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  getMe: vi.fn(),
}));

vi.mock("@/router/routes", () => ({
  CHANGE_PASSWORD_PATH: "/change-password",
  ROUTE_PATH_LOGIN_ALT: "/auth/login",
  HOME_MENU_META: { title: "menus.home.title", icon: "ri:home-smile-2-line" },
  ROUTE_COMPONENT_LAYOUT: "/index/index",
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
import { useMenuStore, useUserStore } from "@stores";
import { resolveNoPermissionRedirect, setupBeforeEachGuard } from "@/router/guards";
import { refreshState } from "@/router/refresh";

const OV_ME_BASE = {
  id: 1,
  username: "alice",
  role: "user" as "admin" | "team_admin" | "user",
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

function meResponse(role: string, mustChangePassword = false) {
  return {
    data: {
      code: 0,
      msg: "获取成功",
      data: {
        ...OV_ME_BASE,
        role: role as "admin" | "team_admin" | "user",
        must_change_password: mustChangePassword,
      },
    },
  };
}

/** 各角色的菜单替身（菜单即权限；路径形态与 MenuProcessor 归一化输出一致） */
const MENU_BY_ROLE: Record<string, Array<Record<string, unknown>>> = {
  admin: ["/tenants", "/users", "/credentials", "/audit-logs", "/overview", "/browse/skills"].map(
    (path) => ({ path, component: "/ov/x/index", meta: { title: "" } })
  ),
  team_admin: ["/users", "/credentials", "/audit-logs", "/overview", "/browse/skills"].map((path) => ({
    path,
    component: "/ov/x/index",
    meta: { title: "" },
  })),
  user: ["/credentials", "/browse/skills"].map((path) => ({
    path,
    component: "/ov/x/index",
    meta: { title: "" },
  })),
};

function createTestRouter(): Router {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/login", name: "Login", component: { template: "<div>login</div>" } },
      { path: "/change-password", name: "ChangePassword", component: { template: "<div>cp</div>" } },
      { path: "/home", name: "Home", component: { template: "<div>home</div>" } },
      { path: "/tenants", name: "Tenants", component: { template: "<div>tenants</div>" } },
      { path: "/users", name: "Users", component: { template: "<div>users</div>" } },
      { path: "/credentials", name: "Credentials", component: { template: "<div>credentials</div>" } },
      { path: "/overview", name: "Overview", component: { template: "<div>overview</div>" } },
      { path: "/audit-logs", name: "AuditLogs", component: { template: "<div>audit</div>" } },
      { path: "/tenants/:id", name: "TenantDetail", component: { template: "<div>detail</div>" } },
      { path: "/403", name: "403", component: { template: "<div>403</div>" } },
      { path: "/404", name: "404", component: { template: "<div>404</div>" } },
      { path: "/500", name: "500", component: { template: "<div>500</div>" } },
      { path: "/:pathMatch(.*)*", name: "CatchAll404", component: { template: "<div>not-found</div>" } },
    ],
  });
  setupBeforeEachGuard(router);
  return router;
}

function setupRole(role: string, opts: { menu?: boolean } = {}) {
  const pinia = createPinia();
  setActivePinia(pinia);
  const userStore = useUserStore();
  userStore.ovMe = { ...OV_ME_BASE, role: role as "admin" | "team_admin" | "user" };
  userStore.ovMeLoaded = true;
  const menuStore = useMenuStore();
  menuStore.menuList = (MENU_BY_ROLE[role] ?? []) as never;
  void opts;
  return { userStore, menuStore };
}

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  sessionStorage.clear();
  mocks.getMe.mockImplementation((...args: unknown[]) => {
    void args;
    return Promise.resolve(meResponse("user"));
  });
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  refreshState.pendingLoading = false;
  refreshState.routeInitFailed = false;
  refreshState.dynamicRoutesRegistered = true;
  refreshState.ovMeLoadFailed = false;
});

describe("未登录重定向（现网 AppRoutes.test #1）", () => {
  it("未登录访问受保护页面跳转登录页", async () => {
    const router = createTestRouter();
    await router.push("/users");
    await router.isReady();
    expect(router.currentRoute.value.path).toBe("/login");
  });
});

describe("三档角色登录后落到各自首页（现网 HomeRedirect → homePathFor）", () => {
  it.each([
    // DEC-061：OV 团队管理页入口撤下（/tenants hidden），admin 落点改为总览看板
    ["admin", "/overview"],
    // DEC-060：OV 用户页入口撤下（hidden），team_admin 落点改为凭证页
    ["team_admin", "/credentials"],
    ["user", "/credentials"],
  ])("role=%s 访问 / 落到角色首页 %s", async (role, expected) => {
    Auth.setTokens("test-access-token", "test-refresh-token", true);
    mocks.getMe.mockResolvedValue(meResponse(role));
    setupRole(role);

    const router = createTestRouter();
    await router.push("/");
    await router.isReady();

    expect(router.currentRoute.value.path).toBe(expected);
  });

  it("已登录访问 /login 弹回角色首页（admin → /overview；OV 身份未预加载时经 / 分支先加载再解析）", async () => {
    Auth.setTokens("test-access-token", "test-refresh-token", true);
    mocks.getMe.mockResolvedValue(meResponse("admin"));
    const pinia = createPinia();
    setActivePinia(pinia);
    useMenuStore().menuList = MENU_BY_ROLE.admin as never;

    const router = createTestRouter();
    await router.push("/login");
    await router.isReady();

    expect(mocks.getMe).toHaveBeenCalledTimes(1);
    expect(router.currentRoute.value.path).toBe("/overview");
  });

  it("OV 身份认证类加载失败（401）时放行 /login 停留，不循环重定向", async () => {
    Auth.setTokens("test-access-token", "test-refresh-token", true);
    mocks.getMe.mockRejectedValue(new (await import("@utils/http")).HttpError("登录已失效", 401));
    setActivePinia(createPinia());

    const router = createTestRouter();
    await router.push("/login");
    await router.isReady();

    expect(router.currentRoute.value.path).toBe("/login");
    expect(refreshState.ovMeLoadFailed).toBe(true);
  });
});

describe("无权限 403 门禁（现网 RequireRole / RequirePermission parity）", () => {
  it("user 访问 /overview 重定向 /403（现网 AppRoutes.test「user 访问 /overview 重定向 /403」）", async () => {
    Auth.setTokens("test-access-token", "test-refresh-token", true);
    setupRole("user");

    const router = createTestRouter();
    await router.push("/overview");

    expect(router.currentRoute.value.path).toBe("/403");
  });

  it("user 访问 /audit-logs 重定向 /403（现网 AppRoutes.test 对应用例）", async () => {
    Auth.setTokens("test-access-token", "test-refresh-token", true);
    setupRole("user");

    const router = createTestRouter();
    await router.push("/audit-logs");

    expect(router.currentRoute.value.path).toBe("/403");
  });

  it("user 直接 URL 访问 /tenants/5 重定向 /403（现网 permissions-guard「普通用户访问仅 admin 区域」）", async () => {
    Auth.setTokens("test-access-token", "test-refresh-token", true);
    setupRole("user");

    const router = createTestRouter();
    await router.push("/tenants/5");

    expect(router.currentRoute.value.path).toBe("/403");
  });

  it("team_admin 访问仅 admin 区域（/tenants）被 403（现网 permissions-guard「team_admin 访问仅 admin 区域」）", async () => {
    Auth.setTokens("test-access-token", "test-refresh-token", true);
    setupRole("team_admin");

    const router = createTestRouter();
    await router.push("/tenants");

    expect(router.currentRoute.value.path).toBe("/403");
  });

  it.each(["/overview", "/audit-logs"])(
    "team_admin 可进入共享区域 %s（现网「team_admin 可进入 admin|team_admin 共享区域」）",
    async (path) => {
      Auth.setTokens("test-access-token", "test-refresh-token", true);
      setupRole("team_admin");

      const router = createTestRouter();
      await router.push(path);

      expect(router.currentRoute.value.path).toBe(path);
    }
  );

  it("已记录口径差异：FA 平台管理员（is_superuser）可进入 /credentials（现网对其关闭）", async () => {
    Auth.setTokens("test-access-token", "test-refresh-token", true);
    mocks.getMe.mockResolvedValue(meResponse("admin"));
    setupRole("admin");

    const router = createTestRouter();
    await router.push("/credentials");

    expect(router.currentRoute.value.path).toBe("/credentials");
  });

  it("已知 OV 页面之外的用户菜单页面（如 /browse/skills）按菜单放行", async () => {
    Auth.setTokens("test-access-token", "test-refresh-token", true);
    setupRole("user");

    const router = createTestRouter();
    await router.push("/browse/skills");

    expect(router.currentRoute.value.path).toBe("/browse/skills");
  });
});

describe("未知路径回落 404（现网 catch-all → NotFoundPage parity）", () => {
  it("未知路径渲染 catch-all 404，不误入 403", async () => {
    Auth.setTokens("test-access-token", "test-refresh-token", true);
    setupRole("admin");

    const router = createTestRouter();
    await router.push("/nonexistent-garbage");

    expect(router.currentRoute.value.name).toBe("CatchAll404");
  });

  it("纯函数：未知路径不经无权限门禁，已知 OV 页面按菜单判定", () => {
    expect(resolveNoPermissionRedirect("/nonexistent", MENU_BY_ROLE.admin as never)).toBeUndefined();
    expect(resolveNoPermissionRedirect("/overview", MENU_BY_ROLE.user as never)).toBe("/403");
    expect(resolveNoPermissionRedirect("/overview", MENU_BY_ROLE.team_admin as never)).toBeUndefined();
  });
});

describe("强制改密门禁对错误页不豁免（M12 评审裁决 d）", () => {
  it.each(["/403", "/404"])("must_change_password=true 时访问 %s 重定向 /change-password", async (path) => {
    Auth.setTokens("test-access-token", "test-refresh-token", true);
    const { userStore } = setupRole("user");
    // 会话内已加载 OV 身份（改密标记就位）：错误页不再豁免
    userStore.mustChangePassword = true;

    const router = createTestRouter();
    await router.push(path);

    expect(router.currentRoute.value.path).toBe("/change-password");
  });
});

describe("menuStore 首页路径按角色解析（错误页「返回首页」与顶栏 toHome 的落点）", () => {
  it.each([
    ["admin", "/overview"],  // DEC-061 修订
    ["team_admin", "/credentials"],  // DEC-060 修订
    ["user", "/credentials"],
  ])("setMenuList 后 role=%s 的 homePath 为 %s", (role, expected) => {
    setupRole(role);
    const menuStore = useMenuStore();
    menuStore.setMenuList(MENU_BY_ROLE.admin as never);
    expect(menuStore.getHomePath()).toBe(expected);
  });
});
