/**
 * OpenViking Dashboard · OV 用户域接口封装（`module_ov_user`）
 *
 * 对应契约对账表 #3 / #4（`.superpowers/plans/2026-12-11-fa-contract-mapping.md`）：
 * - `GET  /ov_user/me`              → 对外 `/api/v1/ov_user/me`              （`ResponseSchema[OVMeOutSchema]`）
 * - `POST /ov_user/change-password`  → 对外 `/api/v1/ov_user/change-password`  （`ResponseSchema[None]`，HTTP 200）
 *
 * 说明：
 * - 路径不带 `VITE_APP_BASE_API` 前缀，由 `request` 的 baseURL 统一补齐；
 * - 类型暂为手写（对齐后端 `OVMeOutSchema`），生成类型于 M15 落地后替换；
 * - 改密只走本模块，不再调用 FA 原生 `PUT /system/user/password/change`
 *   （后者为冻结上游实现，不清 `must_change_password`、无 `.env` 超管禁改守卫）。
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
};

export default OVUserAPI;
