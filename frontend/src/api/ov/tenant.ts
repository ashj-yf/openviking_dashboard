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
 * - 类型暂为手写（对齐现网生成类型 + 新信封），生成类型于 M15 落地后替换（DEC-052）；
 * - 成功提示与错误展示均由页面自行处理（沿用现网页面内展示的口径），故全部方法
 *   关闭拦截器的默认成功 / 错误提示，避免双重提示。
 */
import { request, type ExtendedRequestConfig } from "@utils";

const API_PATH = "/ov_tenant";

/** `GET /ov_tenant` 列表项（`TenantListItem`） */
export interface OVTenantListItem {
  id: number;
  account_id: string;
  display_name: string | null;
  remark: string | null;
  admin_user_id: string;
  user_count: number;
  synced_at: string | null;
  created_at: string | null;
}

/** `GET /ov_tenant/{tenant_id}` 详情（本地信息 + OV 三个区块）（`TenantDetailOut`） */
export interface OVTenantDetail extends OVTenantListItem {
  /** OV 账户信息区块（分节失败时为 null） */
  ov_account: Record<string, unknown> | null;
  /** OV 账户配置区块（分节失败时为 null） */
  configuration: Record<string, unknown> | null;
  /** OV 账户设置区块（分节失败时为 null） */
  settings: Record<string, unknown> | null;
  /** OV 信息获取失败的整体原因（部分失败降级时非空） */
  ov_error: string | null;
}

/** `POST /ov_tenant` 请求体（`TenantCreateRequest`） */
export interface OVTenantCreatePayload {
  account_id: string;
  admin_user_id: string;
  admin_username: string;
  admin_password: string;
  display_name?: string | null;
  remark?: string | null;
  seed?: string | null;
}

/** `POST /ov_tenant` 响应 `data`（`TenantCreatedOut`） */
export interface OVTenantCreated {
  id: number;
  account_id: string;
  admin_user_id: string;
  team_admin_id: number;
  team_admin_username: string;
  key_provisioned: boolean;
}

/** `PATCH /ov_tenant/{tenant_id}` 请求体（`TenantUpdateRequest`），仅允许两个字段 */
export interface OVTenantUpdatePayload {
  display_name?: string | null;
  remark?: string | null;
}

/** `DELETE /ov_tenant/{tenant_id}` 请求体（`TenantDeleteRequest`）：删除守卫 */
export interface OVTenantDeletePayload {
  confirm: boolean;
}

/** 同步报告中的差异用户（`SyncUserInfo`） */
export interface OVSyncUserInfo {
  ov_user_id: string;
  ov_role: string | null;
  username: string | null;
}

/** `POST /ov_tenant/{tenant_id}/sync` 响应 `data`（`TenantSyncReport`） */
export interface OVTenantSyncReport {
  account_id: string;
  ov_user_count: number;
  local_user_count: number;
  matched: number;
  missing_local: OVSyncUserInfo[];
  extra_local: OVSyncUserInfo[];
  synced_at: string;
}

/** FA 错误信封（`ErrorResponse`）：供页面读取后端 `msg` 与字段级错误 */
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
