/**
 * OpenViking Dashboard · 团队域接口封装（`module_ov_tenant`）
 *
 * 对应契约对账表 #10–#15（`.superpowers/plans/2026-12-11-fa-contract-mapping.md`）：
 * - `GET    /ov_tenant`                → 对外 `/api/v1/ov_tenant`                （`ResponseSchema[list[TenantListItem]]`）
 * - `POST   /ov_tenant`                → 对外 `/api/v1/ov_tenant`                （`ResponseSchema[TenantCreatedOut]`，HTTP 201）
 * - `GET    /ov_tenant/{tenant_id}`    → 对外 `/api/v1/ov_tenant/{tenant_id}`    （`ResponseSchema[TenantDetailOut]`）
 * - `PATCH  /ov_tenant/{tenant_id}`    → 对外 `/api/v1/ov_tenant/{tenant_id}`    （`ResponseSchema[TenantListItem]`）
 * - `DELETE /ov_tenant/{tenant_id}`    → 对外 `/api/v1/ov_tenant/{tenant_id}`    （`ResponseSchema[None]`，HTTP 200，原 204）
 * - `POST   /ov_tenant/{tenant_id}/sync` → 对外 `/api/v1/ov_tenant/{tenant_id}/sync`（`ResponseSchema[TenantSyncReport]`）
 *
 * 说明：
 * - 路径不带 `VITE_APP_BASE_API` 前缀，由 `request` 的 baseURL 统一补齐；
 * - 类型层为契约生成类型别名（M15b：`@/api/generated/api.generated` 的 `TenantListItem` /
 *   `TenantDetailOut` / `TenantCreateRequest` / `TenantCreatedOut` / `TenantUpdateRequest` /
 *   `TenantDeleteRequest` / `SyncUserInfo` / `TenantSyncReport`，与后端快照逐名对账），
 *   调用函数签名与行为零变化；契约对展示字段未给 required 约束（后端带默认值），生成类型
 *   相应放宽——`missing_local` / `extra_local` 消费方按可缺省处理；
 * - 错误信封 `OVErrorResponse` / `OVFieldError` 保持手写：契约快照不存在 `ErrorResponse`
 *   组件（错误信封由后端异常处理器运行期产出，M18 报告 §1.5）；
 * - 成功提示与错误展示均由页面自行处理（沿用现网页面内展示的口径），故全部方法
 *   关闭拦截器的默认成功 / 错误提示，避免双重提示。
 */
import type {
  SyncUserInfo,
  TenantCreateRequest,
  TenantCreatedOut,
  TenantDeleteRequest,
  TenantDetailOut,
  TenantListItem,
  TenantSyncReport,
  TenantUpdateRequest,
} from "@/api/generated/api.generated";
import { request, type ExtendedRequestConfig } from "@utils";

const API_PATH = "/ov_tenant";

/** `GET /ov_tenant` 列表项（契约 `TenantListItem`，M15b 生成类型别名） */
export type OVTenantListItem = TenantListItem;

/** `GET /ov_tenant/{tenant_id}` 详情（本地信息 + OV 三个区块）（契约 `TenantDetailOut`，M15b 生成类型别名） */
export type OVTenantDetail = TenantDetailOut;

/** `POST /ov_tenant` 请求体（契约 `TenantCreateRequest`，M15b 生成类型别名） */
export type OVTenantCreatePayload = TenantCreateRequest;

/** `POST /ov_tenant` 响应 `data`（契约 `TenantCreatedOut`，M15b 生成类型别名） */
export type OVTenantCreated = TenantCreatedOut;

/** `PATCH /ov_tenant/{tenant_id}` 请求体（契约 `TenantUpdateRequest`），仅允许两个字段 */
export type OVTenantUpdatePayload = TenantUpdateRequest;

/** `DELETE /ov_tenant/{tenant_id}` 请求体（契约 `TenantDeleteRequest`）：删除守卫 */
export type OVTenantDeletePayload = TenantDeleteRequest;

/** 同步报告中的差异用户（契约 `SyncUserInfo`，M15b 生成类型别名） */
export type OVSyncUserInfo = SyncUserInfo;

/** `POST /ov_tenant/{tenant_id}/sync` 响应 `data`（契约 `TenantSyncReport`，M15b 生成类型别名） */
export type OVTenantSyncReport = TenantSyncReport;

/** FA 错误信封（`ErrorResponse`）：供页面读取后端 `msg` 与字段级错误。
 *  契约快照无此组件（运行期由异常处理器产出），保持手写（M15b 裁定）。 */
export interface OVErrorResponse {
  code: number;
  msg: string;
  /** 422 时为字段级错误列表；OpenVikingError 时为 `{ ov_status: number }`；其余为 null */
  data: OVFieldError[] | { ov_status: number } | null;
  status_code: number;
  success: boolean;
}

/** 422 字段级错误项（`loc` 最后一个元素为字段名） */
export interface OVFieldError {
  loc: (string | number)[];
  msg: string;
  type?: string;
}

export const OVTenantAPI = {
  /** 查询团队列表，`q` 为模糊筛选（账户 ID / 显示名 / 管理员），为空时不携带 */
  list(q?: string) {
    const config: ExtendedRequestConfig = {
      url: API_PATH,
      method: "get",
      params: q ? { q } : undefined,
      showSuccessMessage: false,
      showErrorMessage: false,
    };
    return request<ApiResponse<OVTenantListItem[]>>(config);
  },

  /** 创建团队（OV account + 初始团队管理员），成功 HTTP 201 */
  create(body: OVTenantCreatePayload) {
    const config: ExtendedRequestConfig = {
      url: API_PATH,
      method: "post",
      data: body,
      showSuccessMessage: false,
      showErrorMessage: false,
    };
    return request<ApiResponse<OVTenantCreated>>(config);
  },

  /** 团队详情：本地信息 + OV 三个区块（部分失败时后端仍 200，`ov_error` 降级说明） */
  get(tenantId: number | string) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/${tenantId}`,
      method: "get",
      showSuccessMessage: false,
      showErrorMessage: false,
    };
    return request<ApiResponse<OVTenantDetail>>(config);
  },

  /** 仅更新本地 `display_name` / `remark` */
  update(tenantId: number | string, body: OVTenantUpdatePayload) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/${tenantId}`,
      method: "patch",
      data: body,
      showSuccessMessage: false,
      showErrorMessage: false,
    };
    return request<ApiResponse<OVTenantListItem>>(config);
  },

  /** 删除团队：请求体须携带 `{ confirm: true }`（删除守卫），成功 HTTP 200（原 204） */
  remove(tenantId: number | string) {
    const body: OVTenantDeletePayload = { confirm: true };
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/${tenantId}`,
      method: "delete",
      data: body,
      showSuccessMessage: false,
      showErrorMessage: false,
    };
    return request<ApiResponse<null>>(config);
  },

  /** 同步报告：核对 OV 成员与本地差异并刷新 synced_at */
  sync(tenantId: number | string) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/${tenantId}/sync`,
      method: "post",
      showSuccessMessage: false,
      showErrorMessage: false,
    };
    return request<ApiResponse<OVTenantSyncReport>>(config);
  },
};

export default OVTenantAPI;
