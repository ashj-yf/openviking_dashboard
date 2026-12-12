/**
 * missing-view 规则（M15a.5 去重）：MenuProcessor 与 route-loader 的 RouteTransformer
 * 原本各持有一份逐字重复的「声明了视图组件但视图不存在」判定，这里收敛为单一实现。
 *
 * 规则：
 * - 仅针对字符串组件路径（后端菜单的 component_path）；未声明视图的目录、前端内置的
 *   组件对象、以及 Layout 占位（`ROUTE_COMPONENT_LAYOUT`）都不算缺失；
 * - iframe / 外链节点**不做**视图存在性检查（M15a.5 修正）：路由器从不为它们加载视图
 *   组件（iframe 渲染 IframeView、外链不渲染本地视图），component_path 仅是管理员备注
 *   时不应据此把过期路径的节点静默丢弃。
 */
import type { AppRouteRecord } from "@/types/router";
import { ROUTE_COMPONENT_LAYOUT } from "./routes";

export function isViewMissingNode(
  route: Pick<AppRouteRecord, "component" | "meta">,
  hasViewComponent: (component: string) => boolean
): boolean {
  // iframe / 外链：路由器从不加载其 component_path 指向的视图，跳过存在性检查
  if (route.meta?.isIframe || route.meta?.link) return false;
  const { component } = route;
  if (typeof component !== "string" || !component || component === ROUTE_COMPONENT_LAYOUT) {
    return false;
  }
  return !hasViewComponent(component);
}
