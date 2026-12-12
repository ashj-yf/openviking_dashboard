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
 * - 类型暂为手写（对齐现网生成类型 `api.generated.ts` 的 `/api/v1/users` 各操作 schema + 新信封），
 *   生成类型于 M15 落地后替换（DEC-052）；
 * - 改密只走本模块，不再调用 FA 原生 `PUT /system/user/password/change`
 *   （后者为冻结上游实现，不清 `must_change_password`、无 `.env` 超管禁改守卫）；
 * - 管理端方法全部关闭拦截器的默认成功 / 错误提示：现网这些操作的成功提示与错误展示
 *   都由页面按各自文案就地处理（避免双重提示）。
 */
import { request, type ExtendedRequestConfig } from "@utils";

const API_PATH = "/ov_user";

/** OV 三档角色 */
export type OVUserRole = "admin" | "team_admin" | "user";

/** `GET /ov_user/me` 响应 `data`（`OVMeOutSchema`） */
export interface OVMeOut {
  id: number;
  username: string;
  role: OVUserRole;
  is_active: boolean;
  tenant_id: number | null;
  account_id: string | null;
  ov_user_id: string | null;
  ov_role: string | null;
  /** 是否持有 OV 托管密钥（永不返回密文/明文 key） */
  has_ov_key: boolean;
  key_synced_at: string | null;
  /** 强制改密门禁标记（唯一来源） */
  must_change_password: boolean;
  /** 是否为 `.env` 权威超管（UI 禁改） */
  is_env_admin: boolean;
}

/** `POST /ov_user/change-password` 请求体 */
export interface OVChangePasswordPayload {
  old_password: string;
  new_password: string;
}

// ────────────── 管理端类型（对齐现网 `api.generated.ts` 的 `/api/v1/users` 各操作 schema） ──────────────

/** Dashboard 管理端可指定的两档角色（`UserRoleRequest`；创建时未选团队强制 user） */
export type OVUserRoleValue = "team_admin" | "user";

/** `GET /ov_user` 列表项（`UserOut`）——管理接口永不返回密文 / 明文 key */
export interface OVUserListItem {
  id: number;
  username: string;
  role: string;
  auth_source: "local" | "ldap";
  is_active: boolean;
  tenant_id: number | null;
  account_id: string | null;
  ov_user_id: string | null;
  ov_role: string | null;
  has_key: boolean;
  /** "current" | "pending"：待签发行以 pending 标识 */
  key_state: "current" | "pending";
  key_synced_at: string | null;
  must_change_password: boolean;
  last_login_at: string | null;
  created_at: string | null;
  /** `.env` 权威超管：UI 禁改、不标「未开通」、无开通入口 */
  is_env_admin: boolean;
}

/** `POST /ov_user` 请求体（`UserCreateRequest`）；role 契约必填但标注 @default user */
export interface OVUserCreatePayload {
  username: string;
  password: string;
  /** 仅平台管理员随请求发送（team_admin 由后端按会话身份强制）；未选团队时不携带 */
  tenant_id?: number;
  /** 留空则与登录名一致（后端语义） */
  ov_user_id?: string;
  role?: OVUserRoleValue;
  seed?: string;
}

/** `POST /ov_user/{user_id}/provision` 请求体（`UserProvisionRequest`） */
export interface OVUserProvisionPayload {
  tenant_id: number;
  role: OVUserRoleValue;
  ov_user_id?: string;
  seed?: string;
}

/** `PATCH /ov_user/{user_id}/role` 请求体（`UserRoleRequest`） */
export interface OVUserRolePayload {
  role: OVUserRoleValue;
}

/** `POST /ov_user/{user_id}/reset-password` 请求体（`UserResetPasswordRequest`） */
export interface OVUserResetPasswordPayload {
  new_password: string;
  /** 联动重签：旧 key 立即失效 */
  regenerate_key: boolean;
  /** 仅联动重签时有意义 */
  seed?: string | null;
}

/** `POST /ov_user/{user_id}/regenerate-key` 请求体（`KeyRegenerateRequest`） */
export interface OVKeyRegeneratePayload {
  seed?: string | null;
}

/** `POST /ov_user/{user_id}/sync` 响应 `data`（`UserSyncReport`）——只读校准报告 */
export interface OVUserSyncReport {
  account_id: string;
  ov_user_id: string;
  /** OV 侧是否存在该用户 */
  ov_exists: boolean;
  local_ov_role: string | null;
  ov_role: string | null;
  /** 本地与 OV 侧角色是否一致 */
  consistent: boolean;
}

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
