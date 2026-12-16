/**
 * 后端菜单含前端已裁剪模块时的兜底：声明了视图但视图缺失的菜单节点静默丢弃
 *
 * 后端种子菜单（backend/sql/sys_menu.json）的清理由后端任务负责，前端不假设下发的菜单已裁剪干净。
 * 以「上游完整种子菜单（含 AI / 代码生成 / 任务 / 运维 / 接口文档等已裁剪模块）」为输入验证
 * MenuProcessor：不出侧栏入口、不注册点开报错占位页的路由、同一批缺失路径只 warn 一次，
 * 且不残留指向已丢弃节点的 redirect。
 *
 * 视图存在性以磁盘上 `src/views/**` 是否存在对应 .vue 为准（与 ComponentLoader 的查找规则一致），
 * 不在单测里实例化视图组件，避免拉起整条组件依赖链。
 */
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";

const hoisted = vi.hoisted(() => ({ routeList: [] as unknown[] }));

// MenuProcessor 只用到用户信息里的菜单树；隔离整条 store / router 依赖图
vi.mock("@stores", () => ({
  useUserStore: () => ({ routeList: hoisted.routeList, info: { is_superuser: true } }),
}));

vi.mock("@/router/routes", () => ({
  HOME_MENU_META: { title: "menus.home.title", icon: "ri:home-5-line" },
  ROUTE_COMPONENT_LAYOUT: "/index/index",
  ROOT_LAYOUT_ROUTE_NAME: "RootLayout",
  IframeView: { name: "IframeView" },
  IframeRouteManager: { getInstance: () => ({ save: vi.fn(), clear: vi.fn(), add: vi.fn() }) },
}));

// route-loader 持有全部视图的 eager glob 表，单测用磁盘查找替身（查找规则与 ComponentLoader.resolveModule 一致）
vi.mock("@/router/route-loader", async () => {
  const fs = await import("node:fs");
  const nodePath = await import("node:path");
  const VIEW_ROOT = nodePath.default.resolve(process.cwd(), "src/views");
  const hasViewComponent = (component: string): boolean => {
    if (!component) return false;
    const normalized = component.startsWith("/") ? component.slice(1) : component;
    const fallback = normalized.endsWith("/index") ? normalized.slice(0, -6) : `${normalized}/index`;
    return [normalized, `${normalized}.vue`, `${fallback}.vue`].some((p) => fs.existsSync(nodePath.default.join(VIEW_ROOT, p)));
  };
  return { hasViewComponent };
});

type MenuNode = Record<string, unknown> & { children?: MenuNode[] };
type AppMenu = {
  path: string;
  name?: string;
  component?: unknown;
  redirect?: unknown;
  meta?: Record<string, unknown>;
  children?: AppMenu[];
};

const MENU_FIXTURE = [
  path.resolve(process.cwd(), "../../backend/sql/sys_menu.json"),
  path.resolve(process.cwd(), "../backend/sql/sys_menu.json"),
  path.resolve(process.cwd(), "../upstream/fastapiadmin-v3.4.1/backend/sql/sys_menu.json"),
  path.resolve(process.cwd(), "backend/sql/sys_menu.json"),
].find((candidate) => existsSync(candidate));

/** 菜单类型：1 = CATALOG（目录），2 = MENU（页面），3 = BUTTON（按钮权限，不进菜单） */
const MENU_TYPE_CATALOG = 1;
const MENU_TYPE_MENU = 2;

function page(routePath: string, componentPath: string, extra: Partial<MenuNode> = {}): MenuNode {
  return { title: routePath, type: MENU_TYPE_MENU, route_path: routePath, component_path: componentPath, ...extra };
}

function catalog(routePath: string, children: MenuNode[], extra: Partial<MenuNode> = {}): MenuNode {
  return { title: routePath, type: MENU_TYPE_CATALOG, route_path: routePath, component_path: null, children, ...extra };
}

function flatten(menus: AppMenu[]): AppMenu[] {
  return menus.flatMap((menu) => [menu, ...flatten(menu.children ?? [])]);
}

/** 本用例专属的「视图缺失」路径，避免与其它用例共享 warn 去重集合 */
const MISSING_A = "m12_missing/a/index";
const MISSING_B = "m12_missing/b/index";
const EXISTING_USER = "module_system/user/index";
const EXISTING_ROLE = "module_system/role/index";

async function getMenuList(seed: MenuNode[]): Promise<AppMenu[]> {
  hoisted.routeList = seed;
  vi.stubEnv("VITE_ACCESS_MODE", "mixed");
  const { MenuProcessor } = await import("@/router/MenuProcessor");
  return (await new MenuProcessor().getMenuList()) as unknown as AppMenu[];
}

beforeEach(() => {
  vi.unstubAllEnvs();
});

describe("视图缺失的菜单节点静默丢弃 — 同一批缺失路径只 warn 一次", () => {
  it("首次下发 warn 一次（列出被丢弃的路径），再次获取菜单不再重复 warn", async () => {
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const seed = [catalog("/m12-warn", [page("a", MISSING_A), page("b", MISSING_B)])];

    await getMenuList(seed);
    await getMenuList(seed);

    const dropWarnings = warnSpy.mock.calls.filter((call) => String(call[0]).includes("视图组件缺失"));
    expect(dropWarnings).toHaveLength(1);
    expect(String(dropWarnings[0]![0])).toContain("/m12-warn/a");
    expect(String(dropWarnings[0]![0])).toContain("/m12-warn/b");
    warnSpy.mockRestore();
  });
});

describe("视图缺失的菜单节点静默丢弃 — 节点级规则", () => {
  it("叶子页面视图缺失：整节点丢弃；有视图的兄弟节点保留且 component 为字符串路径", async () => {
    const result = await getMenuList([
      page("m12-leaf-gone", MISSING_A),
      page("m12-leaf-kept", EXISTING_USER),
    ]);

    expect(result.map((menu) => menu.path)).toEqual(["/m12-leaf-kept"]);
    expect(result[0]!.component).toBe(`/${EXISTING_USER}`);
  });

  it("自身视图缺失但仍有有视图的子页面：降级为纯目录，保留子页面", async () => {
    const result = await getMenuList([
      page("m12-parent", MISSING_A, {
        children: [page("kept", EXISTING_ROLE), page("gone", MISSING_B)],
      }),
    ]);

    expect(result).toHaveLength(1);
    expect(result[0]!.path).toBe("/m12-parent");
    expect(result[0]!.component, "降级后的目录不得挂组件（否则渲染的是报错占位页）").toBeUndefined();
    expect(result[0]!.children?.map((child) => child.path)).toEqual(["/m12-parent/kept"]);
  });

  it("子页面全部缺失的目录：整个目录不出现在菜单里", async () => {
    const result = await getMenuList([
      catalog("/m12-empty", [page("a", MISSING_A), page("b", MISSING_B)]),
      catalog("/m12-alive", [page("user", EXISTING_USER)]),
    ]);

    expect(result.map((menu) => menu.path)).toEqual(["/m12-alive"]);
  });

  it("目录的 redirect 指向已丢弃的节点时清除，改为默认跳转到首个可用子页面", async () => {
    const result = await getMenuList([
      catalog("/m12-redirect", [page("gone", MISSING_A), page("keep", EXISTING_USER)], {
        redirect: "/m12-redirect/gone",
      }),
    ]);

    expect(result[0]!.redirect).toBe("/m12-redirect/keep");
  });

  it("iframe / 外链节点不做视图存在性检查（M15a.5）：过期 component_path 不再静默丢弃", async () => {
    const result = await getMenuList([
      page("m12-iframe-gone", "m12_missing/iframe/index", { is_iframe: true, link: "/api/v1/docs" }),
      page("m12-link-stale", "m12_missing/link/index", { link: "https://example.com" }),
      { title: "外链", type: 2, route_path: "m12-link", component_path: null, link: "https://example.com" },
      { title: "内嵌", type: 2, route_path: "m12-iframe", component_path: null, is_iframe: true, link: "/inside" },
    ]);

    // 路由器从不为 iframe / 外链节点加载视图组件（iframe 渲染 IframeView、外链不渲染本地视图），
    // component_path 存在性检查对这类节点不适用——admin 配置的过期路径不再被静默丢弃
    expect(result.map((menu) => menu.path)).toEqual([
      "/m12-iframe-gone",
      "/m12-link-stale",
      "/m12-link",
      "/m12-iframe",
    ]);
    expect(result[0]!.component).toBe("/m12_missing/iframe/index");
    expect(result[2]!.component).toBeUndefined();
    expect(result[3]!.component).toBeUndefined();
  });
});

describe("missing-view 共享规则 isViewMissingNode（M15a.5 去重）", () => {
  const exists = (component: string) => component === "/exists/ok/index";

  it("字符串组件路径：视图缺失为 true，存在为 false", () => {
    return import("@/router/view-missing").then(({ isViewMissingNode }) => {
      expect(isViewMissingNode({ component: "/gone/index", meta: { title: "" } }, exists)).toBe(true);
      expect(isViewMissingNode({ component: "/exists/ok/index", meta: { title: "" } }, exists)).toBe(false);
    });
  });

  it("非字符串 / 空组件 / Layout 占位：不算缺失", () => {
    return import("@/router/view-missing").then(({ isViewMissingNode }) => {
      expect(isViewMissingNode({ component: undefined, meta: { title: "" } }, exists)).toBe(false);
      expect(isViewMissingNode({ component: "", meta: { title: "" } }, exists)).toBe(false);
      expect(isViewMissingNode({ component: async () => ({}), meta: { title: "" } }, exists)).toBe(false);
      expect(isViewMissingNode({ component: "/index/index", meta: { title: "" } }, exists)).toBe(false);
    });
  });

  it("iframe / 外链节点跳过存在性检查（M15a.5 修正）", () => {
    return import("@/router/view-missing").then(({ isViewMissingNode }) => {
      expect(
        isViewMissingNode({ component: "/gone/index", meta: { title: "", isIframe: true } }, exists)
      ).toBe(false);
      expect(isViewMissingNode({ component: "/gone/index", meta: { title: "", link: "https://x" } }, exists)).toBe(
        false
      );
    });
  });
});

describe("视图缺失的菜单节点静默丢弃 — 上游完整种子菜单", () => {
  it.skipIf(!MENU_FIXTURE)("已裁剪模块的页面与目录全部丢弃，仅保留视图存在的系统 / 监控页面", async () => {
    const seed = JSON.parse(readFileSync(MENU_FIXTURE!, "utf-8")) as MenuNode[];
    vi.spyOn(console, "warn").mockImplementation(() => undefined);

    const result = await getMenuList(seed);
    const paths = flatten(result).map((menu) => menu.path);

    // 保留的 7 个可复用系统页 + 监控在线用户页（DEC-061 恢复部门管理页；M9.0 种子裁剪后 server / cache 行已不在种子中）
    for (const kept of [
      "/system/menu",
      "/system/dict",
      "/system/param",
      "/system/dept",
      "/system/role",
      "/system/user",
      "/system/log",
      "/monitor/online",
    ]) {
      expect(paths, `应保留视图存在的页面 ${kept}`).toContain(kept);
    }

    // 对账表 4.1 点名裁掉的系统子页（/system/dept 已按 DEC-061 恢复，见上方保留集）
    for (const gone of ["/system/position", "/system/notice", "/system/ticket", "/system/version/list"]) {
      expect(paths, `已裁剪的系统子页 ${gone} 不应出现`).not.toContain(gone);
    }

    // 已整体裁剪的模块：AI / 代码生成 / 任务 / 运维 / 接口文档（M9.0 种子裁剪后不再下发）
    for (const prefix of ["/ai", "/generator", "/task", "/ops", "/swagger"]) {
      expect(
        paths.filter((p) => p === prefix || p.startsWith(`${prefix}/`)),
        `已裁剪模块 ${prefix} 的菜单不应出现`
      ).toEqual([]);
    }
    expect(result.map((menu) => menu.path).sort()).toEqual(["/monitor", "/system"]);

    // 结果里的每个页面节点都必须有真实存在的视图（以磁盘为准）；
    // iframe / 外链节点不做视图存在性检查（M15a.5），跳过
    const { existsSync: fileExists } = await import("node:fs");
    for (const menu of flatten(result)) {
      if (typeof menu.component !== "string") continue;
      if (menu.meta?.isIframe || menu.meta?.link) continue;
      const view = path.resolve(process.cwd(), "src/views", `${menu.component.replace(/^\//, "")}.vue`);
      expect(fileExists(view), `菜单 ${menu.path} 的视图 ${menu.component} 必须存在`).toBe(true);
    }
  });
});
