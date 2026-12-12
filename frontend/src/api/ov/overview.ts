/**
 * OpenViking Dashboard · OV 总览域接口封装（`module_ov_overview`）
 *
 * 对应契约对账表 #32–#34（`.superpowers/plans/2026-12-11-fa-contract-mapping.md`）：
 * - `GET /ov_overview/summary`            → 对外 `/api/v1/ov_overview/summary`（`ResponseSchema[OverviewSummaryOut]`；
 *   `admin` 全量 / `team_admin` 本团队收窄（`tenant_count=null`）/ `user` 403）
 * - `GET /ov_overview/observer`           → 对外 `/api/v1/ov_overview/observer`（`ResponseSchema[ObserverAggregateOut]`；
 *   `ov:overview:observer`（admin）权限点；七组件后端并发聚合）
 * - `GET /ov_overview/observer/{component}` → 对外 `/api/v1/ov_overview/observer/{component}`
 *   （`ResponseSchema[ObserverComponentOut]`；单组件原始数据，observer 卡 JSON 抽屉用）
 *
 * 说明：
 * - 路径不带 `VITE_APP_BASE_API` 前缀，由 `request` 的 baseURL 统一补齐；
 * - 类型层为契约生成类型别名（M15b：`@/api/generated/api.generated` 的 `OverviewSummaryOut` /
 *   `ObserverAggregateOut` / `ObserverComponentOut`，与后端快照逐名对账），调用函数签名与行为零变化；
 *   契约对 KPI 字段未给 required 约束（后端带默认值），生成类型相应放宽——页面展示层已按
 *   `?? "—"` 占位口径消费；
 * - 错误信封 `ErrorResponse` 保持手写：契约快照不存在 `ErrorResponse` 组件（错误信封由后端
 *   异常处理器运行期产出，M18 报告 §1.5），页面取 `msg` 呈错，OV 降级信息（200 响应
 *   `data.ov_error`）由契约 `OverviewSummaryOut.ov_error` 承载。
 */
import type {
  ObserverAggregateOut,
  ObserverComponentOut,
  OverviewSummaryOut,
} from "@/api/generated/api.generated";
import { request } from "@utils";

const API_PATH = "/ov_overview";

/** `GET /ov_overview/summary` 响应 `data`（契约 `OverviewSummaryOut`，M15b 生成类型别名） */
export type OverviewSummary = OverviewSummaryOut;

/** observer 单组件聚合项（契约 `ObserverComponentOut`，M15b 生成类型别名） */
export type ObserverComponent = ObserverComponentOut;

/** `GET /ov_overview/observer` 响应 `data`（契约 `ObserverAggregateOut`，M15b 生成类型别名） */
export type ObserverAggregate = ObserverAggregateOut;

/** FA 标准错误信封（`ErrorResponse`）：HTTP 层错误经拦截器 reject，页面取 `msg` 呈错。
 *  契约快照无此组件（运行期由异常处理器产出），保持手写（M15b 裁定）。 */
export interface OVErrorResponse {
  code: number;
  msg: string;
  data: Record<string, unknown> | null;
  status_code: number;
  success: boolean;
}

export const OVOverviewAPI = {
  /** 总览摘要：KPI + OV 健康/摘要分节（team_admin 由后端收窄为本团队） */
  summary() {
    return request<ApiResponse<OverviewSummary>>({
      url: `${API_PATH}/summary`,
      method: "get",
    });
  },

  /** observer 七组件聚合（后端 asyncio 并发；单组件失败降级不影响其余） */
  observer() {
    return request<ApiResponse<ObserverAggregate>>({
      url: `${API_PATH}/observer`,
      method: "get",
    });
  },

  /**
   * observer 单组件原始数据（JSON 抽屉用）；路径参数需 encodeURIComponent。
   * 响应信封 `data` 为 `ObserverComponentOut` 包装（`{ data, error }`），内层 `data`
   * 才是组件原始 JSON；单组件降级时 `error` 非空（页面据此在抽屉内呈错）。
   */
  observerOne(component: string) {
    return request<ApiResponse<ObserverComponent>>({
      url: `${API_PATH}/observer/${encodeURIComponent(component)}`,
      method: "get",
    });
  },
};

export default OVOverviewAPI;
