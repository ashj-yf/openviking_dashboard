/**
 * 动态路由加载管道
 *
 * 封装了从后端菜单配置到 Vue Router `addRoute` 的完整管道：
 *   ComponentLoader  (路径→组件)
 *   RouteTransformer (菜单→路由记录)
 *   RouteRegistry    (批量注册/注销)
 *
 * @module router/route-loader
 */
import type { Router } from "vue-router";
import type { AppRouteRecord } from "@/types/router";
import { h } from "vue";
import {
  IframeRouteManager,
  IframeView,
  ROOT_LAYOUT_ROUTE_NAME,
  ROUTE_COMPONENT_LAYOUT,
} from "./routes";
import { isViewMissingNode } from "./view-missing";

// ──────── ComponentLoader ────────

/**
 * 页面组件映射表（M15a.8 按需加载：懒加载视图，`src/views` 与 `layouts` 下所有 .vue 文件）。
 *
 * - 懒加载后表值为「`() => import(...)` 动态导入函数」，Vue Router 原生支持把该函数作为
 *   路由组件（导航到对应菜单时才拉取视图 chunk）；
 * - 表的 **key 集合** 与 eager 时代完全一致，`exists` / `hasViewComponent` 的视图存在性
 *   判断（MenuProcessor 菜单裁剪、RouteTransformer 注册兜底）只查 key，不受影响；
 * - 布局壳 `layouts/index.vue` 由静态路由直接静态引入，永远在首屏 chunk 内，
 *   动态菜单引用同一模块（模块缓存去重，不重复加载）。
 */
const pageComponents = import.meta.glob("/src/{views,layouts}/**/*.vue");

/**
 * 组件加载器
 *
 * 职责：把后端菜单里 `component` 字段的字符串路径 → Vue 组件。
 *
 * 后端存的是相对路径如 "system/user/index"，Loader 去 glob 表里匹配对应的 .vue 文件。
 * 懒加载模式下返回的是动态导入函数（Vue Router 按需拉取视图 chunk）。
 */
export class ComponentLoader {
  /** 查找路径对应的 Vue 组件（后端路径 → glob 模块表；返回懒加载导入函数或同步占位） */
  load(path: string): any {
    if (!path) return { render: () => null };
    const mod = this.resolveModule(path);
    if (mod) return mod;
    return this.createErrorComponent(path);
  }

  /**
   * 视图组件是否存在（仅查表，不生成错误占位组件）。
   *
   * 供菜单裁剪判断：后端种子菜单可能仍下发已裁剪模块的页面，
   * 找不到视图的页面节点应被丢弃，而不是注册成点开报错占位页的路由。
   */
  exists(path: string): boolean {
    return !!path && !!this.resolveModule(path);
  }

  /** 在 eager glob 表里按后端相对路径查视图模块；查不到返回 undefined（与 load 共用同一套查找规则） */
  private resolveModule(path: string): any {
    // 标准化路径：移除开头的 /
    const normalizedPath = path.startsWith("/") ? path.slice(1) : path;

    const lookupPaths = [`/src/views/${normalizedPath}`, `/src/views/${normalizedPath}.vue`];
    for (const p of lookupPaths) {
      const mod = pageComponents[p];
      if (mod) return mod;
    }
    // 兼容末尾多余的 /index
    const fallbackPath = normalizedPath.endsWith("/index")
      ? normalizedPath.slice(0, -6)
      : `${normalizedPath}/index`;
    return pageComponents[`/src/views/${fallbackPath}.vue`];
  }

  /** Layout 框架组件（懒加载导入函数；模块本体由静态路由静态引入，导入即缓存命中） */
  loadLayout(): any {
    return pageComponents["/src/layouts/index.vue"];
  }

  /** IframeView 组件 */
  loadIframe(): any {
    return IframeView;
  }

  /** 错误提示组件（后端配置了不存在的路径时显示） */
  private createErrorComponent(path: string): any {
    return {
      render() {
        return h(
          "div",
          { style: "padding: 40px; text-align: center; color: #999;" },
          `[路由警告] 找不到组件: /src/views/${path}.vue`
        );
      },
    };
  }
}

/** 共享的组件加载器（无实例状态，glob 表为模块级） */
const sharedComponentLoader = new ComponentLoader();

/**
 * 视图组件是否存在（供菜单裁剪判断；仅查表，不生成错误占位组件）。
 *
 * 本模块持有全部视图的 eager glob 表，调用方（MenuProcessor）须动态 import，
 * 保持「登录后才加载视图模块」的懒加载边界。
 */
export function hasViewComponent(component: string): boolean {
  return sharedComponentLoader.exists(component);
}

// ──────── Validation ────────

/**
 * 开发期菜单配置校验（仅开发环境，生产期直接跳过）
 *
 * 后端下发的菜单通常是完整的，这里只做开发期配置检查：
 * - name 重复 → warn
 * - 叶子节点没有 component → warn
 * - 子菜单错误使用 ROUTE_COMPONENT_LAYOUT → error
 * - 目录节点挂了组件 → warn（RouterView 深度跳级的前提是中间层无组件）
 */
function warnInvalidRouteConfig(routes: AppRouteRecord[], parentPath = ""): void {
  if (import.meta.env.PROD) return;
  const nameSet = new Set<string>();
  const check = (items: AppRouteRecord[], pPath = "") => {
    items.forEach((route) => {
      const fullPath = route.path ?? "";
      // 检查 name 重复
      if (route.name) {
        const n = String(route.name);
        if (nameSet.has(n)) console.warn(`[路由配置] name 重复: "${n}" (${fullPath})`);
        nameSet.add(n);
      }
      // 检查叶子节点缺少 component
      if (
        !route.component &&
        !route.meta?.link &&
        !route.meta?.isIframe &&
        !route.children?.length
      ) {
        console.warn(`[路由配置] 缺少 component: "${route.path}"`);
      }
      // 检查子菜单错误使用了 Layout
      if (pPath !== "" && route.component === ROUTE_COMPONENT_LAYOUT) {
        console.error(
          `[路由配置] 菜单 "${route.meta?.title || route.path}" 为 ${pPath} 子菜单，不能使用 ${ROUTE_COMPONENT_LAYOUT}`
        );
      }
      // 检查目录挂组件：会让 RouterView 的深度跳级失效（出口渲染目录组件而非叶子页面，叶子被重复挂载）
      if (
        route.children?.length &&
        route.component &&
        route.component !== ROUTE_COMPONENT_LAYOUT
      ) {
        console.warn(
          `[路由配置] 目录节点不应挂组件: "${route.path}" → ${String(route.component)}；` +
            "中间层一旦有组件，RouterView 深度跳级即失效，页面会被重复挂载、接口重复请求"
        );
      }
      if (route.children?.length) check(route.children, fullPath);
    });
  };
  check(routes, parentPath);
}

// ──────── RouteTransformer ────────

/**
 * 菜单 → 路由记录转换器
 *
 * 职责：把后端下发的菜单（AppRouteRecord）→ Vue Router 认识的 RouteRecordRaw。
 * 需要处理的情况：
 *
 * 1. 一级叶子菜单（如 /user）→ 包一层 Layout，其下挂实际组件
 * 2. iframe 菜单    → 一级包 Layout，子级直接 IframeView
 * 3. 多级目录       → 父级不挂组件（靠 RouterView 深度跳级直达叶子），子级挂实际组件
 * 4. 常规子菜单     → 直接绑定组件
 */
export class RouteTransformer {
  private loader: ComponentLoader;

  /**
   * @param loader 组件加载器
   * @param options.shellChild 是否生成壳层子路由格式（path 用 routerPath 处理）
   */
  constructor(
    loaderArg?: ComponentLoader,
    private options: { shellChild?: boolean } = {}
  ) {
    this.loader = loaderArg ?? new ComponentLoader();
  }

  /** 递归转换：一个菜单节点 → RouteRecordRaw */
  transform(route: AppRouteRecord, depth: number): Record<string, any> | null {
    const { path } = route;
    if (!path && !route.children?.length) return null;

    const isIframe = route.meta?.isIframe;

    // 声明了视图组件但视图不存在：静默丢弃，不注册点开是报错占位页 / 空白页的路由
    // （后端种子菜单可能仍含已裁剪模块；正常情况下 MenuProcessor 已在上游丢弃，这里是注册前的兜底）
    const viewMissing = this.isViewMissing(route);
    // iframe：一级包 Layout，子级直接 IframeView
    if (isIframe) return viewMissing ? null : this.handleIframeRoute(route, depth);

    if (viewMissing && !route.children?.length) return null;

    // 一级叶子（path="/user"，无 children）：包 Layout
    if (this.isFirstLevelLeaf(route, depth)) return this.handleFirstLevelLeaf(route);

    // 常规路由；自身视图缺失但带子菜单时降级为纯目录，保留仍有视图的子页面
    return this.handleNormalRoute(viewMissing ? { ...route, component: undefined } : route, depth);
  }

  /**
   * 菜单节点声明了视图组件但视图不存在（M15a.5：与 MenuProcessor 共用一份规则）。
   *
   * 仅针对字符串组件路径（后端菜单的 component_path）；iframe / 外链节点不做视图
   * 存在性检查（路由器从不为它们加载视图组件）。前端内置路由的组件对象不算缺失。
   */
  private isViewMissing(route: AppRouteRecord): boolean {
    return isViewMissingNode(route, (component) => this.loader.exists(component));
  }

  /** 取 path 第一段，用于一级菜单去重 */
  pathFirstSegment(path: string): string {
    return path.replace(/^\//, "").split("/")[0] || path.replace(/^\//, "");
  }

  /** 标准化 path：一级加 /，壳层子路由维持相对路径 */
  private routerPath(path: string, depth: number): string {
    if (depth === 0 && !path.startsWith("/")) return `/${path}`;
    if (this.options.shellChild && depth >= 1) return path;
    return path;
  }

  /** 判断是否一级叶子菜单（depth=0，无 children，不是 iframe/外链） */
  private isFirstLevelLeaf(route: AppRouteRecord, depth: number): boolean {
    if (depth !== 0) return false;
    if (route.meta?.link || route.meta?.isIframe) return false;
    if (route.children?.length) return false;
    return true;
  }

  /** iframe 路由：一级 → 包 Layout + redirect 到 iframe 子路由；子级 → 直接 IframeView */
  private handleIframeRoute(route: AppRouteRecord, depth: number): Record<string, any> | null {
    if (depth === 0) {
      const firstSegment = this.pathFirstSegment(route.path);
      return {
        path: `/${firstSegment}`,
        name: route.name || firstSegment,
        component: this.loader.loadLayout(),
        meta: { title: route.meta?.title, icon: route.meta?.icon },
        redirect: route.path.startsWith("/") ? route.path : `/${route.path}`,
        children: [
          {
            path: route.path.replace(/^\//, ""),
            name: route.name,
            component: this.loader.loadIframe(),
            meta: route.meta,
          },
        ],
      };
    }
    return {
      path: this.routerPath(route.path, depth),
      name: route.name,
      component: this.loader.loadIframe(),
      meta: route.meta,
    };
  }

  /** 一级叶子 → 包 Layout，其下挂实际组件 */
  private handleFirstLevelLeaf(route: AppRouteRecord): Record<string, any> {
    const firstSegment = this.pathFirstSegment(route.path);
    const fullMenuPath = route.path.startsWith("/") ? route.path : `/${route.path}`;
    return {
      path: `/${firstSegment}`,
      name: route.name || firstSegment,
      component: this.loader.loadLayout(),
      meta: { title: route.meta?.title, icon: route.meta?.icon },
      redirect: fullMenuPath,
      children: [
        {
          path: fullMenuPath.replace(/^\//, ""),
          name: `${String(route.name) || firstSegment}Child`,
          component: this.loader.load(route.component ? String(route.component) : ""),
          meta: route.meta,
        },
      ],
    };
  }

  /**
   * 常规路由处理
   *
   * - 无 children → 直接绑定组件
   * - 有 children（目录）→ 父级不挂组件，由 RouterView 的深度跳级直接渲染叶子
   */
  private handleNormalRoute(route: AppRouteRecord, depth: number): Record<string, any> | null {
    if (!route.children?.length) {
      return this.buildLeafRoute(route, depth);
    }

    // 目录：父级 component 置空 + 递归子级
    const children = route.children
      .map((child) => this.transform(child, depth + 1))
      .filter(Boolean);
    // 子页面全部被丢弃后的空目录：不注册，避免留下点开空白的路由
    if (children.length === 0 && !route.component) return null;

    return {
      path: this.routerPath(route.path, depth),
      name: route.name,
      redirect: children.length > 0 ? { name: children[0]?.name } : undefined,
      component:
        route.component && route.component !== ROUTE_COMPONENT_LAYOUT
          ? this.loader.load(String(route.component))
          : undefined,
      meta: route.meta,
      children,
    };
  }

  /** 叶子路由（直接绑定组件） */
  private buildLeafRoute(route: AppRouteRecord, depth: number): Record<string, any> | null {
    if ((!route.component || route.component === ROUTE_COMPONENT_LAYOUT) && route.meta?.link) {
      return null;
    }
    return {
      path: this.routerPath(route.path, depth),
      name: route.name,
      component:
        route.component && route.component !== ROUTE_COMPONENT_LAYOUT
          ? this.loader.load(String(route.component))
          : undefined,
      meta: route.meta,
    };
  }
}

// ──────── RouteRegistry ────────

/**
 * 批量路由注册器
 *
 * 职责：把 RouteTransformer 转换后的路由记录批量 `addRoute` 到 Router。
 * 支持卸载（unregister）和防重复注册。
 */
export class RouteRegistry {
  private router: Router;
  private componentLoader: ComponentLoader;
  private transformer: RouteTransformer;
  private removeRouteFns: (() => void)[] = [];
  private registered = false;

  constructor(router: Router) {
    this.router = router;
    this.componentLoader = new ComponentLoader();
    this.transformer = new RouteTransformer(this.componentLoader, { shellChild: true });
  }

  /** 批量注册动态路由 */
  register(menuList: AppRouteRecord[]): void {
    if (this.registered) {
      console.warn("[RouteRegistry] 路由已注册，跳过重复注册");
      return;
    }

    warnInvalidRouteConfig(menuList);

    this.registered = true;
    menuList.forEach((menu, index) => {
      const firstSegment = this.transformer.pathFirstSegment(menu.path);
      // 壳层路径不覆盖
      if (this.isShellSegment(firstSegment)) return;
      // 去重：已注册过该 path 第一段则跳过
      if (this.router.hasRoute(registrationName(menu, index).trim())) return;

      if (menu.meta?.isIframe) {
        IframeRouteManager.getInstance().add(menu);
      }

      const routeRecord = this.transformer.transform(menu, 0);
      if (routeRecord) {
        this.router.addRoute(ROOT_LAYOUT_ROUTE_NAME, routeRecord as any);
        // 收集清理函数
        this.removeRouteFns.push(() => {
          const name = routeRecord.name as string;
          if (name && this.router.hasRoute(name)) {
            this.router.removeRoute(name);
          }
        });
      }
    });
  }

  /** 卸载所有动态注册的路由 */
  unregister(): void {
    this.removeRouteFns.forEach((fn) => fn());
    this.removeRouteFns = [];
    this.registered = false;
    IframeRouteManager.getInstance().clear();
  }

  /** 是否已注册 */
  isRegistered(): boolean {
    return this.registered;
  }

  /** 获取清理函数列表（供 menuStore 保存） */
  getRemoveRouteFns(): (() => void)[] {
    return this.removeRouteFns;
  }

  /** 强制标记为已注册（动态路由恢复场景用） */
  markAsRegistered(): void {
    this.registered = true;
  }

  /** 判断 path 第一段是否是壳层路径 */
  private isShellSegment(segment: string): boolean {
    return ["home"].includes(segment);
  }
}

/** 动态路由注册去重的 name */
function registrationName(route: AppRouteRecord, index: number): string {
  const prefix = route.name ? String(route.name) : `Dyn_${index}`;
  return `Dyn_${index}_${prefix}`;
}
