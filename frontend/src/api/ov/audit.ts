/**
 * OpenViking Dashboard · OV 审计域接口封装（`module_ov_audit`）
 *
 * 对应契约对账表 #30 / #31：
 * - `GET /ov_audit/logs` → 对外 `/api/v1/ov_audit/logs`（`ResponseSchema[AuditLogPageOut]`；
 *   `admin` 全量，`team_admin` 由后端按冗余 `tenant_id` 列显式收窄为本团队（DEC-038），`user` 403）
 * - `GET /ov_audit/ov`   → 对外 `/api/v1/ov_audit/ov`（`ResponseSchema[Any]`，透传 OV
 *   `GET /api/v1/console/audit` 的原始 JSON；OV 错误统一走 `ErrorResponse(data={"ov_status": …})`）
 *
 * 说明：
 * - 路径不带 `VITE_APP_BASE_API` 前缀，由 `request` 的 baseURL 统一补齐；
 * - 类型层为契约生成类型别名（M15b：`@/api/generated/api.generated` 的 `AuditLogOut` /
 *   `AuditLogPageOut` / `OvAuditLogsGetParams`，与后端快照逐名对账），调用函数签名与行为零变化；
 *   `page` / `page_size` 契约标注后端默认（可省略），省略键以 `undefined` 传递由 `qs` 序列化层丢弃；
 * - 查询参数 `action`（前缀匹配）/ `actor`（子串匹配）/ `start`、`end`（ISO 8601 UTC）/
 *   `page` / `page_size`。
 */
import type { AuditLogOut, AuditLogPageOut, OvAuditLogsGetParams } from "@/api/generated/api.generated";
import { request } from "@utils";

const API_PATH = "/ov_audit";

/** `GET /ov_audit/logs` 行结构（契约 `AuditLogOut`，M15b 生成类型别名） */
export type OVAuditLog = AuditLogOut;

/** `GET /ov_audit/logs` 响应 `data`（契约 `AuditLogPageOut`，M15b 生成类型别名） */
export type OVAuditLogPage = AuditLogPageOut;

/** `GET /ov_audit/logs` 查询参数（契约 query 参数，M15b 生成类型别名）；省略键不随请求发送 */
export type OVAuditLogsQuery = OvAuditLogsGetParams;

export const OVAuditAPI = {
  /** 本平台（admin）/ 本团队（team_admin）审计列表：action 前缀匹配、actor 子串匹配、时间区间与受控分页 */
  listLogs(query: OVAuditLogsQuery) {
    return request<ApiResponse<OVAuditLogPage>>({
      url: `${API_PATH}/logs`,
      method: "get",
      params: {
        action: query.action,
        actor: query.actor,
        start: query.start,
        end: query.end,
        page: query.page,
        page_size: query.page_size,
      },
    });
  },

  /** OV 审计透传：唯一数据源为 OV 的原始 JSON，失败为非 200 直接呈错（不经降级分节） */
  listOvLogs() {
    return request<ApiResponse<Record<string, unknown>>>({
      url: `${API_PATH}/ov`,
      method: "get",
    });
  },
};

export default OVAuditAPI;
