/**
 * 路由守卫
 *
 * - beforeEach：登录校验、OV 身份加载（`GET /ov_user/me`）、强制改密门禁
 *   （`must_change_password`）、动态路由加载、权限检查、404 回落
 * - afterEach：页面前进回退不刷新、NProgress 关闭、loading 关闭
 *
 * @module router/guards
 */
import type { Router, RouteLocationNormalized } from "vue-router";
import type { AppRouteRecord } from "@/types/router";
import { ref } from "vue";
import { useUserStore, useMenuStore, useWorktabStore } from "@/store";
import { CHANGE_PASSWORD_PATH, IframeRouteManager, ROUTE_PATH_LOGIN_ALT } from "./routes";
import { router, HOME_PAGE_PATH } from "./index";
import { setPageTitle, setWorktab } from "@utils/navigation";
import { MenuProcessor } from "./MenuProcessor";
import { NProgress } from "@utils/ui";
import { Auth } from "@utils/auth";
import { isHttpError, ApiStatus } from "@utils/http";
import { resolveRoleHomePath } from "@utils/role-home";
import { OV_VIEW_PATHS } from "@/views/ov";
import { refreshState } from "./refresh";
import { getMainScrollEl } from "@/hooks/core/useCommon";

/** 全局 loading 状态（用于路由切换时显示加载遮罩） */
const globalLoading = ref(false);

// ──────── 工具函数 ────────

/** 公开页面路径正则列表（无需登录即可访问） */
const ANONYMOUS_PUBLIC_REGEXPS = [
  /^\/401$/,
  /^\/403$/,
  /^\/404$/,
  /^\/500$/,
  /^\/redirect/,
  /^\/login$/,
];
function isAnonymousPublicPath(path: string): boolean {
  return ANONYMOUS_PUBLIC_REGEXPS.some((regexp) => regexp.test(path));
}

/** 登录页路由 */
function isLoginRoute(to: RouteLocationNormalized): boolean {
  return to.path === "/login" || to.path === ROUTE_PATH_LOGIN_ALT;
}

/** 强制改密页路由 */
function isChangePasswordRoute(to: RouteLocationNormalized): boolean {
  return to.path === CHANGE_PASSWORD_PATH;
}

/**
 * 强制改密门禁的豁免路径：仅 `/login` 与 `/change-password`
 * （登出是动作而非路由，由改密页的「退出登录」入口承接）。
 */
function isMustChangePasswordExemptPath(path: string): boolean {
  return path === CHANGE_PASSWORD_PATH || path === "/login" || path === ROUTE_PATH_LOGIN_ALT;
}

/**
 * 无需加载 OV 身份上下文的路径：门禁豁免路径 + 匿名异常页。
 *
 * 这些页面不依赖 `/ov_user/me` 的返回；豁免加载可保证该接口失败时不会陷入重定向循环。
 */
function isOvMeLoadExemptPath(path: string): boolean {
  return isMustChangePasswordExemptPath(path) || isAnonymousPublicPath(path);
}

// ──────── 已知 OV 页面路径（M15a.2 无权限 403 门禁的判定集） ────────

/** OV 页面路径全集（含动态参数形态），来自视图目录约定的唯一键 */
const OV_PAGE_EXACT_PATHS = new Set<string>();
const OV_PAGE_PARAM_PATTERNS: string[] = [];
for (const pagePath of Object.keys(OV_VIEW_PATHS)) {
  if (pagePath.includes(":")) OV_PAGE_PARAM_PATTERNS.push(pagePath);
  else OV_PAGE_EXACT_PATHS.add(pagePath);
}

/**
 * 目标路径是否为已知 OV 页面：这些页面的路由由菜单下发（无权限即不注册），
 * 越权直接 URL 访问按现网口径送 /403（而非 404）。
 */
function isKnownOvPagePath(path: string): boolean {
  if (OV_PAGE_EXACT_PATHS.has(path)) return true;
  return OV_PAGE_PARAM_PATTERNS.some((pattern) =>
    RoutePermissionValidator.isDynamicRouteMatch(path, pattern)
  );
}

/**
 * OV 页面无权限门禁（M15a.2；现网 RequireRole / RequirePermission 的 FA 等价层）：
 * 已知 OV 页面路径且当前用户菜单中没有该路由（菜单即权限：后端按角色下发）→ /403。
 * 纯函数，便于单测。
 */
export function resolveNoPermissionRedirect(
  targetPath: string,
  menuList: AppRouteRecord[]
): string | undefined {
  if (!isKnownOvPagePath(targetPath)) return undefined;
  if (RoutePermissionValidator.hasPermission(targetPath, menuList)) return undefined;
  return "/403";
}

/**
 * 强制改密门禁判定（纯函数，便于单测）：
 * 当用户携带 `must_change_password === true` 时，访问除 `/change-password` 与 `/login`
 * 之外的任意路由强制重定向至 `/change-password`。
 */
export function checkMustChangePasswordRedirect(
  toPath: string,
  mustChangePassword: boolean
): { path: string; replace: true } | undefined {
  if (!mustChangePassword) return undefined;
  if (isMustChangePasswordExemptPath(toPath)) return undefined;
  return { path: CHANGE_PASSWORD_PATH, replace: true };
}

/**
 * `/ov_user/me` 加载失败时的落点（纯函数，便于单测）：
 * - 认证类失败（401 / 403）回登录页，并标记 `ovMeLoadFailed`：已登录态下放行 `/login`，
 *   否则 `/login` 会被「已登录跳首页」规则弹回 `/home` 再次触发加载，形成循环重定向；
 * - 其余错误标记路由初始化失败并进入 500 页。
 *
 * 错误提示由 HTTP 拦截器统一弹出，这里只决定导航落点，不产生循环重定向。
 */
export function resolveOvMeLoadFailure(error: unknown): string {
  console.error("[路由守卫] 加载 OV 用户信息（/ov_user/me）失败:", error);
  if (
    isHttpError(error) &&
    (error.code === ApiStatus.unauthorized || error.code === ApiStatus.forbidden)
  ) {
    refreshState.ovMeLoadFailed = true;
    return "/login";
  }
  refreshState.routeInitFailed = true;
  return "/500";
}

// ──────── 前置守卫 ────────

/**
 * 前置守卫：导航前检查登录状态、加载 OV 身份、强制改密门禁、动态路由加载、权限校验
 */
export function setupBeforeEachGuard(routerInstance: Router): void {
  routerInstance.beforeEach(async (to) => {
    // 初始化守卫状态
    if (globalLoading.value) globalLoading.value = false;
    NProgress.start();

    // 存储失效检查（localStorage 异常时直接登出）
    const storageFailed = checkStorageHealth();
    if (storageFailed) {
      await handleStorageFailure();
      return "/login";
    }

    // 未登录：仅公开路径放行，其余跳转登录页
    if (!Auth.isLoggedIn()) {
      if (isAnonymousPublicPath(to.path)) {
        return true;
      }
      return "/login";
    }

    const userStore = useUserStore();

    // 登录态下首次进入业务路由（含 F5 刷新）：加载 OV 身份上下文。
    // `must_change_password` 的唯一来源是 `GET /ov_user/me`
    // （FA `GET /system/user/current/info` 为冻结 schema，不返回该字段）。
    if (!userStore.ovMeLoaded && !isOvMeLoadExemptPath(to.path)) {
      try {
        await userStore.loadOvMe();
        refreshState.ovMeLoadFailed = false;
      } catch (error) {
        return resolveOvMeLoadFailure(error);
      }
    }

    // 强制改密门禁：除 /change-password 与 /login 外的任意路由一律拦截
    const forceRedirect = checkMustChangePasswordRedirect(to.path, userStore.mustChangePassword);
    if (forceRedirect) {
      return forceRedirect;
    }

    // 强制改密页为静态独立壳（不依赖动态路由），直接放行
    if (isChangePasswordRoute(to)) {
      return true;
    }

    // 已登录访问登录页 → 跳转首页；
    // 但 OV 身份认证类加载失败（401/403）时放行登录页，避免 /login ↔ /home 循环重定向。
    // 首页重定向交给 `/` 分支按角色解析（M15a.2）：此分支时点 OV 身份可能尚未加载
    // （登录页是豁免路径），重定向到 `/` 会先触发 loadOvMe 再落角色首页。
    if (isLoginRoute(to)) {
      if (refreshState.ovMeLoadFailed) {
        return true;
      }
      return { path: "/", replace: true };
    }

    // 路由初始化失败 → 跳转 500
    if (refreshState.routeInitFailed && !isAnonymousPublicPath(to.path)) {
      return "/500";
    }

    // 已登录、动态路由未注册 → 加载
    if (!refreshState.dynamicRoutesRegistered && !isAnonymousPublicPath(to.path)) {
      // 正在加载中 → 跳转首页，避免进入后路由未注册导致 404
      if (refreshState.pendingLoading) {
        return { path: HOME_PAGE_PATH, replace: true };
      }
      const redirect = await handleDynamicRoutes(routerInstance, to);
      if (redirect) return redirect;
      refreshState.dynamicRoutesRegistered = true;

      // 注册动态路由后，若原导航被 catch-all 404 捕获（F5 刷新场景），重定向触发重新解析
      if (to.matched.some((r) => r.name === "CatchAll404")) {
        return { path: to.path, replace: true };
      }
    }

    // 无权限 403 门禁（M15a.2）：已知 OV 页面 + 当前菜单无此路由 → /403；
    // 未知路径不在此拦截，交由 catch-all 404（页面不存在）承接
    const noPermissionRedirect = resolveNoPermissionRedirect(to.path, useMenuStore().menuList);
    if (noPermissionRedirect) {
      console.warn(`[路由守卫] 无权限访问: ${to.path}，重定向至 ${noPermissionRedirect}`);
      return noPermissionRedirect;
    }

    // 访问根路径 → 按角色跳转首页（M15a.2；现网 HomeRedirect → homePathFor 的 parity）
    if (to.path === "/") {
      return { path: resolveRoleHomePath(useUserStore().ovMe?.role), replace: true };
    }
  });
}

// ──────── 动态路由加载 ────────

/**
 * 加载动态路由
 * 1. 异常检测：空菜单修复
 * 2. 拉用户信息（附带菜单）
 * 3. 注册动态路由
 * 4. 校验目标路径权限
 * 5. 返回 redirect 路径或 undefined
 */
async function handleDynamicRoutes(
  routerInstance: Router,
  to: RouteLocationNormalized
): Promise<undefined | string | { path: string; replace: boolean }> {
  if (refreshState.pendingLoading) return;
  refreshState.pendingLoading = true;

  try {
    // 异常恢复：菜单空了但路由还在，做反注册
    repairDynamicRoutesIfMenuEmpty();

    // 拉用户信息（F5 刷新后为空需重新获取；登录流程已获取过则跳过）
    const userStore = useUserStore();
    if (!userStore.info?.username || userStore.routeList.length === 0) {
      await userStore.getUserInfo();
    }

    // 获取菜单
    const menuProcessor = new MenuProcessor();
    const menuList = await menuProcessor.getMenuList();

    // 更新侧栏菜单列表（含壳层路由补全）
    useMenuStore().setMenuList(menuList);

    // 注册动态路由
    const { RouteRegistry } = await import("./route-loader");
    const routeRegistry = new RouteRegistry(routerInstance);
    routeRegistry.register(menuList);

    // 保存路由清理函数到 menuStore（供 logout/menu-refresh 卸载用）
    useMenuStore().addRemoveRouteFns(routeRegistry.getRemoveRouteFns());

    // 验证并清理持久化标签页中的无效/残留路由（菜单变更后）
    useWorktabStore().validateWorktabs(routerInstance);

    // 保存 iframe 路由到 sessionStorage（F5 刷新恢复）
    IframeRouteManager.getInstance().save();

    // 校验目标路由是否有权限（M15a.2 现网口径：无权限访问已知 OV 页面 → /403；
    // 未知路径不再回退首页，交由 catch-all 404「页面不存在」承接）
    const hasPermission = RoutePermissionValidator.hasPermission(to.path, menuList);
    if (!hasPermission && isKnownOvPagePath(to.path)) {
      console.warn(`[路由守卫] 无权限访问: ${to.path}，重定向至 /403`);
      return "/403";
    }

    return undefined;
  } catch (error) {
    console.error("[路由守卫] 路由初始化失败:", error);
    // 认证失败（如生产环境部署后旧 token 失效）跳转登录页，不标记为路由初始化失败
    if (
      isHttpError(error) &&
      (error.code === ApiStatus.unauthorized || error.code === ApiStatus.forbidden)
    ) {
      refreshState.dynamicRoutesRegistered = false;
      return "/login";
    }
    refreshState.routeInitFailed = true;
    return "/500";
  } finally {
    refreshState.pendingLoading = false;
  }
}

/**
 * 异常恢复：如果 menuStore 中的菜单列表为空但动态路由已经注册了，
 * 尝试恢复到已注册状态，防止重复拉菜单。
 */
function repairDynamicRoutesIfMenuEmpty(): void {
  const menuStore = useMenuStore();
  const removeRouteFns = menuStore.removeRouteFns;
  if (menuStore.menuList.length === 0 && removeRouteFns.length > 0) {
    console.warn("[路由守卫] 检测到菜单为空但路由已注册，尝试恢复状态");
  }
}

// ──────── 内存存储健康检查 ────────

/**
 * 检查 localStorage / sessionStorage 是否可正常写入
 * 用户关闭了第三方 cookie 或处于无痕模式下可能异常
 */
function checkStorageHealth(): boolean {
  try {
    const testKey = "__storage_test__";
    localStorage.setItem(testKey, "1");
    localStorage.removeItem(testKey);
    return false;
  } catch {
    return true;
  }
}

/** 存储失效时的降级处理 */
async function handleStorageFailure(): Promise<void> {
  const userStore = useUserStore();
  userStore.$reset();
  IframeRouteManager.getInstance().clear();
}

// ──────── 权限校验 ────────

/**
 * 路由权限校验器
 *
 * 检查用户是否有权访问指定路径。
 * 守卫中用于 404 回落判定，防止无权用户通过输入 URL 绕过菜单访问。
 */
export class RoutePermissionValidator {
  /** 已被 RouteRegistry 注册为静态壳层的路由第一段（不在后端菜单中，始终放行） */
  private static readonly SHELL_SEGMENTS = new Set(["home"]);

  /** 判断用户是否有权限访问 targetPath（/ 和壳层路由始终放行） */
  static hasPermission(targetPath: string, menuList: AppRouteRecord[]): boolean {
    if (targetPath === "/") return true;
    if (this.isShellPath(targetPath)) return true;
    return this.matchRoute(targetPath, menuList);
  }

  /** 判断是否已知静态壳层路径（不在后端菜单里，无需权限校验） */
  private static isShellPath(targetPath: string): boolean {
    const firstSegment = targetPath.split("/").filter(Boolean)[0] ?? "";
    return this.SHELL_SEGMENTS.has(firstSegment);
  }

  /** 递归匹配路由路径（支持动态路由参数 /user/:id） */
  static matchRoute(targetPath: string, routes: AppRouteRecord[]): boolean {
    if (!Array.isArray(routes) || routes.length === 0) return false;
    for (const route of routes) {
      if (!route.path) continue;
      const routePath = route.path.startsWith("/") ? route.path : `/${route.path}`;
      if (
        routePath === targetPath ||
        this.isDynamicRouteMatch(targetPath, routePath) ||
        targetPath.startsWith(`${routePath}/`)
      )
        return true;
      if (route.children?.length && this.matchRoute(targetPath, route.children)) return true;
    }
    return false;
  }

  /** 动态路由匹配：/user/:id → /user/5 */
  static isDynamicRouteMatch(targetPath: string, routePath: string): boolean {
    if (!routePath.includes(":")) return false;
    const pattern = routePath
      .replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
      .replace(/:([^/]+)/g, "[^/]+")
      .replace(/\\\*/g, ".*");
    return new RegExp(`^${pattern}$`).test(targetPath);
  }
}

// ──────── 后置守卫 ────────

/**
 * 后置守卫
 * - 同步标签栏（setWorktab）
 * - 更新浏览器标题（setPageTitle）
 * - 新标签页 → 滚动到顶部
 * - 关闭 NProgress 进度条
 * - 关闭全局 loading
 */
export function setupAfterEachGuard(routerInstance: Router): void {
  routerInstance.afterEach((to) => {
    setWorktab(to);
    setPageTitle(to);
    // 只重置主内容区（#app-content）：不能用 .el-scrollbar__wrap 这类第三方类名定位，
    // 文档里第一个命中的是左侧菜单的滚动条（#app-sidebar 在 #app-main 之前）。
    getMainScrollEl()?.scrollTo(0, 0);
    window.scrollTo(0, 0);
    NProgress.done();
    if (globalLoading.value) globalLoading.value = false;
  });
}
