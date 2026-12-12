/**
 * OpenViking Dashboard · OV 凭证域接口封装（`module_ov_credential`）
 *
 * 对应契约对账表 #26–#29（`.superpowers/plans/2026-12-11-fa-contract-mapping.md`）：
 * - `GET  /ov_credential`           → 对外 `/api/v1/ov_credential`           （`ResponseSchema[CredentialView]`，仅打码）
 * - `POST /ov_credential/reveal`     → 对外 `/api/v1/ov_credential/reveal`     （`ResponseSchema[RevealedKeyOut]`，含明文）
 * - `POST /ov_credential/copy`       → 对外 `/api/v1/ov_credential/copy`       （`ResponseSchema[RevealedKeyOut]`，含明文；后端落 `key.copy` 审计）
 * - `POST /ov_credential/regenerate` → 对外 `/api/v1/ov_credential/regenerate` （`ResponseSchema[RevealedKeyOut]`，新签明文；请求体可选 `seed`）
 *
 * 明文纪律（对账表 C3 硬红线，前端侧）：
 * - 明文 key 只允许进入「已揭示」的组件内状态与用户主动复制的剪贴板；
 * - 不进 `console` / `localStorage` / `sessionStorage` / URL；
 * - 「复制」类动作一律先调 copy 端点（后端借此落审计），成功后才写剪贴板。
 *
 * 说明：
 * - 路径不带 `VITE_APP_BASE_API` 前缀，由 `request` 的 baseURL 统一补齐；
 * - 类型暂为手写（对齐现网 `api.generated.ts` 的 `CredentialView` / `RevealedKeyOut`），M15 生成类型落地后替换；
 * - reveal/copy/regenerate 的成功提示由页面按现网行为给出（「已复制」「旧 key 已失效…」），
 *   故关闭拦截器默认成功提示。
 */
import { request, type ExtendedRequestConfig } from "@utils";

const API_PATH = "/ov_credential";

/** `GET /ov_credential` 响应 `data`（`CredentialView`：仅打码视图，永不含明文 key） */
export interface OVCredentialView {
  endpoint: string;
  account_id: string;
  ov_user_id: string;
  has_key: boolean;
  key_masked?: string | null;
  key_hint?: string | null;
  seed_used: boolean;
  key_synced_at?: string | null;
}

/** reveal / copy / regenerate 响应 `data`（`RevealedKeyOut`：打码视图 + 明文 key） */
export interface OVRevealedKey extends OVCredentialView {
  key: string;
}

export const OVCredentialAPI = {
  /** 获取当前用户的凭证打码视图 */
  getView() {
    return request<ApiResponse<OVCredentialView>>({
      url: API_PATH,
      method: "get",
    });
  },

  /** 揭露明文 key（后端显式双写 `key.view` 语义审计） */
  revealKey() {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/reveal`,
      method: "post",
      showSuccessMessage: false,
    };
    return request<ApiResponse<OVRevealedKey>>(config);
  },

  /** 获取明文 key 用于复制（后端显式双写 `key.copy` 语义审计）；成功后页面才写剪贴板 */
  copyKey() {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/copy`,
      method: "post",
      showSuccessMessage: false,
    };
    return request<ApiResponse<OVRevealedKey>>(config);
  },

  /**
   * 自助重签 key（后端写 `key.regenerate` 语义审计并旋转 KeyRecord）
   *
   * `seed` 可选：不填时以 `seed: null` 提交（现网口径，见现网 `credentialApi.regenerateOwnKey`）；
   * 同 seed 可确定性重建密钥，因此取消弹窗不得残留上次输入（页面职责）。
   */
  regenerateKey(seed?: string) {
    const config: ExtendedRequestConfig = {
      url: `${API_PATH}/regenerate`,
      method: "post",
      data: { seed: seed || null },
      showSuccessMessage: false,
    };
    return request<ApiResponse<OVRevealedKey>>(config);
  },
};

export default OVCredentialAPI;
