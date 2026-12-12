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
 * - 类型暂为手写（对齐现网 `api.generated.ts` 的 `OverviewSummaryOut` / `ObserverAggregateOut` /
 *   `ObserverComponentOut`），M15 生成类型落地后替换；
 * - 错误信封 `ErrorResponse` 一并手写：非 200（如 OpenVikingError 的 502）时页面读取 `msg`
 *   呈错，OV 降级信息（200 响应 `data.ov_error`）由 `OverviewSummary.ov_error` 承载。
 */
import { request } from "@utils";

const API_PATH = "/ov_overview";

/** `GET /ov_overview/summary` 响应 `data`（`OverviewSummaryOut`） */
export interface OverviewSummary {
  /** 团队数：仅 admin 恒有值；team_admin 收窄为 null；防御分支显占位不崩 */
  tenant_count?: number | null;
  users_total: number;
  users_active: number;
  users_disabled: number;
  /** OV 侧摘要原始 JSON；OV 分节失败时降级为 null */
  ov_summary?: Record<string, unknown> | null;
  /** OV 健康数据；OV 分节失败时降级为 null */
  ov_health?: Record<string, unknown> | null;
  /** OV 连接错误：非空即「OV 未连接」（此时 ov_health / ov_summary 已降级为 null） */
  ov_error?: string | null;
}

/** observer 单组件聚合项（`ObserverComponentOut`） */
export interface ObserverComponent {
  /** 组件原始数据；无数据为 null（配合 error 判定「未知」Tag） */
  data?: Record<string, unknown> | null;
  /** 单组件失败降级文案；非空即「异常」 */
  error?: string | null;
}

/** `GET /ov_overview/observer` 响应 `data`（`ObserverAggregateOut`） */
export interface ObserverAggregate {
  /** 七组件（queue / models / retrieval / system / vikingdb / filesystem / lock）按原始 key 聚合 */
  components: Record<string, ObserverComponent>;
}

/** FA 标准错误信封（`ErrorResponse`）：HTTP 层错误经拦截器 reject，页面取 `msg` 呈错 */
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
