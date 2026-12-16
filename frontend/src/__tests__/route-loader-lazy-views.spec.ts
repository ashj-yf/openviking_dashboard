/**
 * M15a.8 懒加载视图契约：route-loader 的视图 glob 从 eager 改为按需加载后的行为保真
 *
 * - ComponentLoader.load 返回动态导入函数（Vue Router 原生支持），懒加载视图 chunk；
 * - 表的 key 集合与 eager 时代一致：exists / hasViewComponent 只查 key，菜单裁剪判定不变；
 * - loadLayout 返回布局壳的动态导入函数（模块本体由静态路由静态引入，导入即缓存命中）；
 * - 未声明 / 空路径维持同步占位与错误占位组件。
 *
 * 注意：本 spec 不调用返回的导入函数（会拉起 .vue 组件依赖链），只断言形态与查表行为。
 * routes.ts 的静态路由链在单测环境无法求值（依赖构建期自动导入），按惯例以桩替换。
 */
import { describe, expect, it, vi } from "vitest";

vi.mock("@/router/routes", () => ({
  IframeRouteManager: {
    getInstance: () => ({ save: vi.fn(), clear: vi.fn(), add: vi.fn() }),
  },
  IframeView: { name: "IframeView" },
  ROOT_LAYOUT_ROUTE_NAME: "RootLayout",
  ROUTE_COMPONENT_LAYOUT: "/index/index",
}));

import { ComponentLoader, hasViewComponent } from "@/router/route-loader";
import { OV_VIEW_PATHS } from "@/views/ov";

describe("route-loader 懒加载视图契约（M15a.8）", () => {
  it("已存在视图返回动态导入函数（Vue Router 按需拉取 chunk）", () => {
    const loader = new ComponentLoader();
    const component = loader.load("ov/tenant/index");
    expect(typeof component).toBe("function");
    // 返回值具备 Promise 兼容形态的函数特征（不真正调用，避免拉起组件链）
    expect(component).not.toBeNull();
  });

  it("loadLayout 返回布局壳的动态导入函数", () => {
    const loader = new ComponentLoader();
    expect(typeof loader.loadLayout()).toBe("function");
  });

  it("空路径维持同步占位组件；未声明视图的路径维持错误占位组件", () => {
    const loader = new ComponentLoader();
    const placeholder = loader.load("");
    expect(typeof placeholder.render).toBe("function");

    const missing = loader.load("m15a_missing/not-exist/index");
    expect(typeof missing.render).toBe("function");
  });

  it("hasViewComponent 仅查表 key：真实视图为 true、缺失视图为 false", () => {
    expect(hasViewComponent("ov/tenant/index")).toBe(true);
    expect(hasViewComponent("ov/change-password/index")).toBe(true);
    expect(hasViewComponent("m15a_missing/not-exist/index")).toBe(false);
    expect(hasViewComponent("")).toBe(false);
  });

  it("ComponentLoader.exists 与模块级 hasViewComponent 同一查找规则", () => {
    const loader = new ComponentLoader();
    expect(loader.exists("ov/tenant/index")).toBe(true);
    expect(loader.exists("m15a_missing/not-exist/index")).toBe(false);
  });

  it("M15a.10：OV_VIEW_PATHS 11 条逐一可解析（页面路由 → 真实视图文件）", () => {
    const entries = Object.entries(OV_VIEW_PATHS);
    expect(entries).toHaveLength(11);
    for (const [routePath, viewPath] of entries) {
      expect(
        hasViewComponent(viewPath),
        `页面路由 ${routePath} 的视图 ${viewPath} 必须存在`
      ).toBe(true);
    }
    // 静态页与动态菜单页的覆盖面：改密页 + 租户列表/详情 + 用户 + 凭证 + 审计 + 总览 + browse 四页
    expect(Object.keys(OV_VIEW_PATHS).sort()).toEqual(
      [
        "/audit-logs",
        "/browse/resources",
        "/browse/sessions",
        "/browse/search",
        "/browse/skills",
        "/change-password",
        "/credentials",
        "/overview",
        "/tenants",
        "/tenants/:id",
        "/users",
      ].sort()
    );
  });
});
