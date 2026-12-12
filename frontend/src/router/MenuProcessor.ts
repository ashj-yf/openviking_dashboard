import type { UserInfo } from "@/api/module_system/user";
import type { MenuTable } from "@/api/module_system/menu";
import type { AppRouteRecord, RouteMeta } from "@/types/router";
import { useUserStore } from "@stores";
import { useAppMode } from "@/hooks/core/useAppMode";

import { HOME_MENU_META, ROUTE_COMPONENT_LAYOUT } from "./routes";
import { MenuTypeEnum } from "@/enums/system/menu.enum";

/**
 * 菜单 → `AppRouteRecord`：后端 `MenuTable`、前端内置路由、混合模式合并；供守卫注册动态路由。
 * `getMenuList` 依 `useAppMode` 分支；meta 对齐后端 keep_alive、目录占位组件。
 */

/** 前端模式并入菜单的内置路由（扩展点，默认空） */
export const builtinFrontendRoutes: AppRouteRecord[] = [];

/** 已提示过「视图缺失被丢弃」的菜单路径：同一缺失节点只 warn 一次 */
const warnedMissingViewPaths = new Set<string>();

function joinAbsolutePath(parentAbs: string, segmentPath: string): string {
  const seg = segmentPath.replace(/^\/+/, "");
  const base = parentAbs.replace(/\/$/, "");
  if (!seg) return base;
  return `${base}/${seg}`;
}

function toComponentImportPath(componentPath: string): string {
  const t = componentPath.trim().replace(/^\/+/, "");
  return t ? `/${t}` : "";
}

function mapMenuNode(item: MenuTable, depth = 0, parentAbsolutePath = ""): AppRouteRecord {
  const raw = (item.route_path ?? "").trim();
  // 直接在此计算标准化路径，消除 normalizeMenuNestedPaths + normalizeAppRouteChildPaths 两次遍历
  const path = raw.startsWith("/")
    ? raw
    : parentAbsolutePath
      ? joinAbsolutePath(parentAbsolutePath, raw)
      : `/${raw}`;

  const childrenRaw = item.children?.filter((c) => c.type !== MenuTypeEnum.BUTTON) ?? [];
  const children = childrenRaw.length
    ? childrenRaw.map((c) => mapMenuNode(c, depth + 1, path))
    : undefined;

  const name = item.route_name || undefined;
  const redirect = item.redirect?.trim() || undefined;

  const hasKids = !!(children && children.length > 0);
  const isDirectory = item.type === MenuTypeEnum.CATALOG;

  let component: string | undefined;
  if (isDirectory || (hasKids && !(item.component_path ?? "").trim())) {
    // 目录：父级不挂组件，由 RouterView 的深度跳级直接渲染首个含组件的后代（单层 KeepAlive）
    component = undefined;
  } else if ((item.component_path ?? "").trim()) {
    component = toComponentImportPath(item.component_path!);
  }

  const meta: RouteMeta = {
    title: item.title ?? "",
    icon: item.icon || undefined,
    hidden: !!item.hidden,
    keepAlive: item.keep_alive ?? true,
    affix: !!item.affix,
    fixedTab: !!item.affix,
    alwaysShow: !!item.always_show,
    isHide: !!item.hidden,
    isHideTab: !!item.is_hide_tab,
    link: item.link || undefined,
    isIframe: !!item.is_iframe,
    activePath: item.active_path || undefined,
    showBadge: !!item.show_badge,
    showTextBadge: item.show_text_badge || undefined,
    scope: item.scope,
  };

  return {
    path,
    name,
    component,
    redirect,
    meta,
    children,
  };
}

function backendMenusToAppRoutes(menus: MenuTable[]): AppRouteRecord[] {
  const roots = menus.filter((m) => m.type !== MenuTypeEnum.BUTTON);
  return roots.map((m) => mapMenuNode(m, 0, ""));
}

export class MenuProcessor {
  async getMenuList(): Promise<AppRouteRecord[]> {
    const { isFrontendMode, isMixedMenuMode } = useAppMode();

    let menuList: AppRouteRecord[];
    if (isMixedMenuMode.value) {
      menuList = await this.processMixedMenu();
    } else if (isFrontendMode.value) {
      menuList = await this.processFrontendMenu();
    } else {
      menuList = await this.processBackendMenu();
    }

    // 后端种子菜单（由后端任务清理）可能仍含已裁剪模块的页面：找不到视图组件的节点静默丢弃
    menuList = await this.dropMissingViewNodes(menuList);

    // 统一过滤空菜单，避免各分支重复调用
    menuList = this.filterEmptyMenus(menuList);

    return this.normalizeMenuPaths(menuList);
  }

  private async processFrontendMenu(): Promise<AppRouteRecord[]> {
    const userStore = useUserStore();
    let menuList = [...builtinFrontendRoutes];

    if (!userStore.info?.is_superuser) {
      const roles = userStore.info?.roles;

      if (roles && roles.length > 0) {
        const roleCodes = this.extractRoleCodesFromUserRoles(roles);
        if (roleCodes.length > 0) {
          menuList = this.filterMenuByRoles(menuList, roleCodes);
        }
      }
    }

    return menuList;
  }

  private extractRoleCodesFromUserRoles(roles: NonNullable<UserInfo["roles"]>): string[] {
    const codes = new Set<string>();
    for (const role of roles) {
      const r = role as { code?: string; name?: string };
      const c = r.code?.trim();
      if (c) codes.add(c);
      const n = r.name?.trim();
      if (n && /^R_[A-Z0-9_]+$/i.test(n)) codes.add(n);
    }
    return Array.from(codes);
  }

  private async processMixedMenu(): Promise<AppRouteRecord[]> {
    let backend: AppRouteRecord[] = [];
    try {
      backend = await this.processBackendMenu();
    } catch (e) {
      console.warn("[MenuProcessor] mixed：后端菜单获取失败，本次仅挂载前端路由", e);
    }
    const frontend = await this.processFrontendMenu();
    const merged = mergeAppRouteRecords(backend, frontend);
    return merged;
  }

  /** 优先用用户信息里附带的 `menus`，与守卫拉用户信息顺序一致，避免重复打菜单树接口 */
  private async processBackendMenu(): Promise<AppRouteRecord[]> {
    const userStore = useUserStore();
    const fromUser = userStore.routeList;
    if (Array.isArray(fromUser) && fromUser.length > 0) {
      return backendMenusToAppRoutes(fromUser);
    }
    return [];
  }

  /**
   * 丢弃「需要本地视图但视图不存在」的菜单节点。
   *
   * 前端不假设后端下发的菜单已裁剪干净：后端种子菜单的清理滞后于前端时，
   * 已裁剪模块（如 AI、代码生成、任务、运维）的页面仍会下发。这类节点在这里静默丢弃，
   * 既不进侧栏，也不会注册成点开报错占位页的路由；同一批缺失路径只 console.warn 一次。
   *
   * 规则：
   * - 仅针对字符串组件路径（后端 component_path），外链 / iframe 节点同样以其为准；
   *   未声明视图的目录、纯外链 / iframe 与 Layout 占位不参与判断
   * - 自身视图缺失但仍有子菜单的节点降级为纯目录（保留有视图的子页面）；叶子节点整节点丢弃
   * - 后端 redirect 指向已丢弃节点时清除该 redirect，交给 normalizeMenuPaths 重新解析默认跳转
   * - 子节点被清空的目录由 filterEmptyMenus 统一剔除
   *
   * 视图存在性以 route-loader 的 eager glob 表为准；该模块持有全部视图，
   * 这里动态 import 以保持「登录后才加载视图模块」的懒加载边界。
   */
  private async dropMissingViewNodes(menuList: AppRouteRecord[]): Promise<AppRouteRecord[]> {
    const { hasViewComponent } = await import("./route-loader");
    const dropped: string[] = [];

    const walk = (items: AppRouteRecord[]): AppRouteRecord[] => {
      const kept: AppRouteRecord[] = [];
      for (const item of items) {
        const children = item.children?.length ? walk(item.children) : item.children;
        if (this.isViewMissing(item, hasViewComponent)) {
          dropped.push(item.path);
          if (!children?.length) continue;
          kept.push(this.withoutStaleRedirect({ ...item, component: undefined, children }));
          continue;
        }
        kept.push(
          children === item.children
            ? this.withoutStaleRedirect(item)
            : this.withoutStaleRedirect({ ...item, children })
        );
      }
      return kept;
    };

    const filtered = walk(menuList);

    const fresh = dropped.filter((p) => !warnedMissingViewPaths.has(p));
    if (fresh.length) {
      fresh.forEach((p) => warnedMissingViewPaths.add(p));
      console.warn(
        `[MenuProcessor] 已丢弃 ${fresh.length} 个视图组件缺失的菜单节点（后端菜单仍含前端已裁剪模块）: ${fresh.join(", ")}`
      );
    }
    return filtered;
  }

  /** 菜单节点声明了视图组件（字符串组件路径）但视图不存在 */
  private isViewMissing(
    item: AppRouteRecord,
    hasViewComponent: (component: string) => boolean
  ): boolean {
    const { component } = item;
    if (typeof component !== "string" || !component || component === ROUTE_COMPONENT_LAYOUT) {
      return false;
    }
    return !hasViewComponent(component);
  }

  /** 后端 redirect 指向的节点已被丢弃时清除该 redirect（仅做路径精确匹配，相对/命名跳转交给默认解析兜底） */
  private withoutStaleRedirect(item: AppRouteRecord): AppRouteRecord {
    // 仅处理字符串路径形式的 redirect；命名/对象形式跳转不做判断，保留原值
    const redirect = typeof item.redirect === "string" ? item.redirect.trim() : "";
    if (!redirect) return item;
    const descendantPaths = new Set<string>();
    this.collectDescendantPaths(item.children ?? [], descendantPaths);
    return descendantPaths.has(redirect) ? item : { ...item, redirect: undefined };
  }

  private collectDescendantPaths(items: AppRouteRecord[], acc: Set<string>): void {
    for (const item of items) {
      if (item.path) acc.add(item.path);
      if (item.children?.length) this.collectDescendantPaths(item.children, acc);
    }
  }

  private filterMenuByRoles(menu: AppRouteRecord[], roleCodes: string[]): AppRouteRecord[] {
    return menu.reduce((acc: AppRouteRecord[], item) => {
      const itemRoles = item.meta?.roles;
      const hasPermission = !itemRoles || itemRoles.some((role) => roleCodes?.includes(role));

      if (hasPermission) {
        const filteredItem = { ...item };
        if (filteredItem.children?.length) {
          filteredItem.children = this.filterMenuByRoles(filteredItem.children, roleCodes);
        }
        acc.push(filteredItem);
      }

      return acc;
    }, []);
  }

  private filterEmptyMenus(menuList: AppRouteRecord[]): AppRouteRecord[] {
    return menuList
      .map((item) => {
        if (!item.children?.length) return item;
        return { ...item, children: this.filterEmptyMenus(item.children) };
      })
      .filter((item) => this.isMenuNodeVisible(item));
  }

  /** 菜单节点在侧栏中是否可见（有子菜单 / iframe / 外链 / 有实际组件） */
  private isMenuNodeVisible(item: AppRouteRecord): boolean {
    if (item.children?.length) return true;
    if (item.meta?.isIframe || item.meta?.link) return true;
    return !!(item.component && item.component !== "" && item.component !== ROUTE_COMPONENT_LAYOUT);
  }

  validateMenuList(menuList: AppRouteRecord[]): boolean {
    return Array.isArray(menuList) && menuList.length > 0;
  }

  private normalizeMenuPaths(menuList: AppRouteRecord[], parentPath = ""): AppRouteRecord[] {
    return menuList.map((item) => {
      const fullPath = this.buildFullPath(item.path || "", parentPath);

      const children = item.children?.length
        ? this.normalizeMenuPaths(item.children, fullPath)
        : item.children;

      const redirect = item.redirect || this.resolveDefaultRedirect(children);

      return {
        ...item,
        path: fullPath,
        redirect,
        children,
      };
    });
  }

  private resolveDefaultRedirect(children?: AppRouteRecord[]): string | undefined {
    if (!children?.length) {
      return undefined;
    }

    for (const child of children) {
      if (this.isNavigableRoute(child)) {
        return child.path;
      }

      const nestedRedirect = this.resolveDefaultRedirect(child.children);
      if (nestedRedirect) {
        return nestedRedirect;
      }
    }

    return undefined;
  }

  private isNavigableRoute(route: AppRouteRecord): boolean {
    return Boolean(
      route.path &&
      route.path !== "/" &&
      !route.meta?.link &&
      route.meta?.isIframe !== true &&
      route.component &&
      route.component !== ""
    );
  }

  private buildFullPath(path: string, parentPath: string): string {
    if (!path) return "";

    if (path.startsWith("http://") || path.startsWith("https://")) {
      return path;
    }

    if (path.startsWith("/")) {
      return path;
    }

    if (parentPath) {
      const cleanParent = parentPath.replace(/\/$/, "");
      const cleanChild = path.replace(/^\//, "");
      return `${cleanParent}/${cleanChild}`;
    }

    return `/${path}`;
  }
}

// ──────── 壳层路由补全 ────────

function normalizeMenuPath(path?: string): string {
  if (!path || !path.trim()) return "";
  const p = path.trim();
  return p.startsWith("/") ? p : `/${p}`;
}

function collectPathsAndNames(items: AppRouteRecord[], paths: Set<string>, names: Set<string>) {
  for (const r of items) {
    const np = normalizeMenuPath(r.path as string);
    if (np) paths.add(np);
    if (r.name) names.add(String(r.name));
    if (r.children?.length) collectPathsAndNames(r.children, paths, names);
  }
}

/**
 * 将壳层路由（/home）合并到菜单列表。
 *
 * 说明：上游的 /dashboard（工作台 / 分析页）与 fastlink 系列为 FastapiAdmin 演示视图，
 * 按契约对账表 4.1 不引入，故壳层仅保留首页。
 */
export function mergeShellRoutesIntoMenu(menuList: AppRouteRecord[]): AppRouteRecord[] {
  const paths = new Set<string>();
  const names = new Set<string>();
  collectPathsAndNames(menuList, paths, names);

  const homePath = normalizeMenuPath("/home");
  const homeName = "Home";
  if (paths.has(homePath) || names.has(homeName)) return menuList;

  const mergeShellHomeMenu: AppRouteRecord = {
    path: "/home",
    name: homeName,
    meta: { ...HOME_MENU_META, shellRoute: true },
  };
  return [mergeShellHomeMenu, ...menuList];
}

/** 按 name 去重合并两套菜单记录 */
export function mergeAppRouteRecords(
  primary: AppRouteRecord[],
  secondary: AppRouteRecord[]
): AppRouteRecord[] {
  const usedNames = new Set<string>();

  const collectNames = (routes: AppRouteRecord[]) => {
    for (const r of routes) {
      if (r.name) usedNames.add(String(r.name));
      if (r.children?.length) collectNames(r.children);
    }
  };
  collectNames(primary);

  const pickFresh = (routes: AppRouteRecord[]): AppRouteRecord[] => {
    const out: AppRouteRecord[] = [];
    for (const r of routes) {
      const n = r.name ? String(r.name) : "";
      if (n && usedNames.has(n)) continue;
      const next: AppRouteRecord = { ...r };
      if (r.children?.length) next.children = pickFresh(r.children);
      if (n) usedNames.add(n);
      out.push(next);
    }
    return out;
  };

  return [...primary, ...pickFresh(secondary)];
}
