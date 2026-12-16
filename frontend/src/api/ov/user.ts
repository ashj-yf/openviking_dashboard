/**
 * OpenViking Dashboard · OV 用户域接口封装（`module_ov_user`）
 *
 * 对应契约对账表 #3 / #4 与 #16–#25（`.superpowers/plans/2026-12-11-fa-contract-mapping.md`）：
 * - `GET    /ov_user`                       → 对外 `/api/v1/ov_user`                       （`ResponseSchema[list[OVUserOut]]`）
 * - `POST   /ov_user`                       → 对外 `/api/v1/ov_user`                       （`ResponseSchema[OVUserOut]`，HTTP 201）
 * - `POST   /ov_user/{user_id}/provision`   → 对外 `/api/v1/ov_user/{user_id}/provision`   （`ResponseSchema[OVUserOut]`）
 * - `PATCH  /ov_user/{user_id}/role`        → 对外 `/api/v1/ov_user/{user_id}/role`        （`ResponseSchema[OVUserOut]`）
 * - `POST   /ov_user/{user_id}/reset-password` → 对外 `/api/v1/ov_user/{user_id}/reset-password`（`ResponseSchema[None]`，HTTP 200）
 * - `POST   /ov_user/{user_id}/disable`     → 对外 `/api/v1/ov_user/{user_id}/disable`     （`ResponseSchema[None]`，HTTP 200）
 * - `POST   /ov_user/{user_id}/enable`      → 对外 `/api/v1/ov_user/{user_id}/enable`      （`ResponseSchema[None]`，HTTP 200）
 * - `POST   /ov_user/{user_id}/regenerate-key` → 对外 `/api/v1/ov_user/{user_id}/regenerate-key`（`ResponseSchema[OVUserOut]`）
 * - `DELETE /ov_user/{user_id}`             → 对外 `/api/v1/ov_user/{user_id}`             （`ResponseSchema[None]`，HTTP 200，原 204）
 * - `POST   /ov_user/{user_id}/sync`        → 对外 `/api/v1/ov_user/{user_id}/sync`        （`ResponseSchema[UserSyncReport]`）
 *
 * 说明：
 * - 路径不带 `VITE_APP_BASE_API` 前缀，由 `request` 的 baseURL 统一补齐；
 * - 类型层为契约生成类型别名（M15b：`@/api/generated/api.generated` 的 `OVMeOutSchema` /
 *   `OVChangePasswordRequest` / `OVUserOut` / `OVUserCreateRequest` / `OVUserProvisionRequest` /
 *   `OVUserRoleRequest` / `OVUserResetPasswordRequest` / `OVKeyRegenerateRequest` /
 *   `OVUserSyncReport`，与后端快照逐名对账），调用函数签名与行为零变化；契约对 KPI/展示
 *   字段未给 required 约束（后端带默认值），生成类型相应放宽；
 *   `role` 契约为 string（三档语义由后端 `dashboard_role_of` 保证，前端窄化 union 随替换删除）；
 * - `OVUserRoleValue` 保持前端窄化两档字面量：与契约各请求 schema 的 role 枚举
 *   （"team_admin" | "user"）语义等价，供视图层 props 消费（M15b 报告 §3 记录）；
 * - 改密只走本模块，不再调用 FA 原生 `PUT /system/user/password/change`
 *   （后者为冻结上游实现，不清 `must_change_password`、无 `.env` 超管禁改守卫）；
 * - 管理端方法全部关闭拦截器的默认成功 / 错误提示：现网这些操作的成功提示与错误展示
 *   都由页面按各自文案就地处理（避免双重提示）。
 */
import type {
  OVChangePasswordRequest,
  OVKeyRegenerateRequest,
  OVMeOutSchema,
  OVUserCreateRequest,
  OVUserOut,
  OVUserProvisionRequest,
  OVUserResetPasswordRequest,
  OVUserRoleRequest,
  OVUserSyncReport as OVUserSyncReportSchema,
} from "@/api/generated/api.generated";
import { request, type ExtendedRequestConfig } from "@utils";

const API_PATH = "/ov_user";

/** `GET /ov_user/me` 响应 `data`（契约 `OVMeOutSchema`，M15b 生成类型别名；role 三档语义由后端保证） */
export type OVMeOut = OVMeOutSchema;

/** `POST /ov_user/change-password` 请求体（契约 `OVChangePasswordRequest`，M15b 生成类型别名） */
export type OVChangePasswordPayload = OVChangePasswordRequest;

// ────────────── 管理端类型（契约 `/ov_user` 各操作 schema） ──────────────

/** Dashboard 管理端可指定的两档角色（与契约 `OVUserRoleRequest.role` 枚举等价；创建时未选团队强制 user） */
export type OVUserRoleValue = "team_admin" | "user";

/** `GET /ov_user` 列表项（契约 `OVUserOut`，M15b 生成类型别名）——管理接口永不返回密文 / 明文 key */
export type OVUserListItem = OVUserOut;

/** `POST /ov_user` 请求体（契约 `OVUserCreateRequest`，M15b 生成类型别名） */
export type OVUserCreatePayload = OVUserCreateRequest;

/** `POST /ov_user/{user_id}/provision` 请求体（契约 `OVUserProvisionRequest`，M15b 生成类型别名） */
export type OVUserProvisionPayload = OVUserProvisionRequest;

/** `PATCH /ov_user/{user_id}/role` 请求体（契约 `OVUserRoleRequest`，M15b 生成类型别名） */
export type OVUserRolePayload = OVUserRoleRequest;

/** `POST /ov_user/{user_id}/reset-password` 请求体（契约 `OVUserResetPasswordRequest`，M15b 生成类型别名） */
export type OVUserResetPasswordPayload = OVUserResetPasswordRequest;

/** `POST /ov_user/{user_id}/regenerate-key` 请求体（契约 `OVKeyRegenerateRequest`，M15b 生成类型别名） */
export type OVKeyRegeneratePayload = OVKeyRegenerateRequest;

/** `POST /ov_user/{user_id}/sync` 响应 `data`（契约 `OVUserSyncReport`，M15b 生成类型别名）——只读校准报告 */
export type OVUserSyncReport = OVUserSyncReportSchema;

export const OVUserAPI = {
  /** 获取当前登录用户的 OV 身份上下文（含 must_change_password 门禁标记） */
  getMe() {
    return request<ApiResponse<OVMeOut>>({
      url: `${API_PATH}/me`,
      method: "get",
    });
  },

  /**
   * 修改当前用户密码（同时解除初始改密门禁）
   *
   * 请求体仅含 `old_password` / `new_password`；成功提示与跳转由改密页统一处理，
   * 故关闭拦截器的默认成功提示。
   */
  changePassword(body: OVChangePasswordPayload) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/change-password`,
      method: "post",
      data: {
        old_password: body.old_password,
        new_password: body.new_password,
      },
      showSuccessMessage: false,
    };
    return request<ApiResponse<null>>(config);
  },

  // ────────────── 管理端十端点（对账表 #16–#25） ──────────────

  /**
   * 查询用户列表（`ov:user:query`）。
   *
   * `tenant_id` 仅平台管理员随请求携带（team_admin 由后端按会话身份强制本团队）；
   * `keyword` 模糊匹配登录名 / OV 用户 ID。为空的参数不携带（与现网 api client 口径一致）。
   */
  list(params: { tenant_id?: number | null; keyword?: string | null } = {}) {
    const query: Record<string, string | number> = {};
    if (params.tenant_id != null) query.tenant_id = params.tenant_id;
    if (params.keyword) query.keyword = params.keyword;
    const config: ExtendedRequestConfig = {
      url: API_PATH,
      method: "get",
      params: Object.keys(query).length > 0 ? query : undefined,
      showSuccessMessage: false,
      showErrorMessage: false,
    };
    return request<ApiResponse<OVUserListItem[]>>(config);
  },

  /** 开通（创建）用户（`ov:user:create`），成功 HTTP 201 */
  create(body: OVUserCreatePayload) {
    const config: ExtendedRequestConfig = {
      url: API_PATH,
      method: "post",
      data: body,
      showSuccessMessage: false,
      showErrorMessage: false,
    };
    return request<ApiResponse<OVUserListItem>>(config);
  },

  /** 为本地未开通用户补全 OV 身份并签发 key（`ov:user:provision`） */
  provision(userId: number | string, body: OVUserProvisionPayload) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/${userId}/provision`,
      method: "post",
      data: body,
      showSuccessMessage: false,
      showErrorMessage: false,
    };
    return request<ApiResponse<OVUserListItem>>(config);
  },

  /** 变更 Dashboard 角色（`ov:user:role`；平台管理员专用） */
  setRole(userId: number | string, role: OVUserRoleValue) {
    const payload: OVUserRolePayload = { role };
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/${userId}/role`,
      method: "patch",
      data: payload,
      showSuccessMessage: false,
      showErrorMessage: false,
    };
    return request<ApiResponse<OVUserListItem>>(config);
  },

  /** 重置登录密码（`ov:user:reset_password`），可带 `regenerate_key` 联动重签 */
  resetPassword(userId: number | string, body: OVUserResetPasswordPayload) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/${userId}/reset-password`,
      method: "post",
      data: body,
      showSuccessMessage: false,
      showErrorMessage: false,
    };
    return request<ApiResponse<null>>(config);
  },

  /** 停用（`ov:user:status`）：停用后立即无法登录 */
  disable(userId: number | string) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/${userId}/disable`,
      method: "post",
      showSuccessMessage: false,
      showErrorMessage: false,
    };
    return request<ApiResponse<null>>(config);
  },

  /** 启用（`ov:user:status`） */
  enable(userId: number | string) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/${userId}/enable`,
      method: "post",
      showSuccessMessage: false,
      showErrorMessage: false,
    };
    return request<ApiResponse<null>>(config);
  },

  /** 重签 key（`ov:user:regenerate_key`）；无 seed 时显式传 `{ seed: null }`（现网口径） */
  regenerateKey(userId: number | string, seed?: string) {
    const payload: OVKeyRegeneratePayload = { seed: seed || null };
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/${userId}/regenerate-key`,
      method: "post",
      data: payload,
      showSuccessMessage: false,
      showErrorMessage: false,
    };
    return request<ApiResponse<OVUserListItem>>(config);
  },

  /** 销户（`ov:user:delete`），成功 HTTP 200（原 204） */
  remove(userId: number | string) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/${userId}`,
      method: "delete",
      showSuccessMessage: false,
      showErrorMessage: false,
    };
    return request<ApiResponse<null>>(config);
  },

  /** 只读校准（`ov:user:query`）：核对 OV 侧存在性与角色一致性，返回校准报告 */
  sync(userId: number | string) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/${userId}/sync`,
      method: "post",
      showSuccessMessage: false,
      showErrorMessage: false,
    };
    return request<ApiResponse<OVUserSyncReport>>(config);
  },

  /** 启停二合一便捷方法：与现网 `userApi.setEnabled(id, enabled)` 同语义 */
  setEnabled(userId: number | string, enabled: boolean) {
    return enabled ? OVUserAPI.enable(userId) : OVUserAPI.disable(userId);
  },
};

export default OVUserAPI;
