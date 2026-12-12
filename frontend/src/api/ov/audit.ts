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
 * - 类型暂为手写（对齐现网 `api.generated.ts` 的 `AuditLogOut` / `AuditLogPageOut`），M15 生成类型落地后替换；
 * - 查询参数 `action`（前缀匹配）/ `actor`（子串匹配）/ `start`、`end`（ISO 8601 UTC）/
 *   `page` / `page_size`；省略的可选参数以 `undefined` 传递，由 `qs` 序列化层丢弃。
 */
import { request } from "@utils";

const API_PATH = "/ov_audit";

/** `GET /ov_audit/logs` 行结构（`AuditLogOut`） */
export interface OVAuditLog {
  id: number;
  actor_user_id?: number | null;
  actor_name: string;
  action: string;
  target_type?: string | null;
  target_id?: string | null;
  detail?: Record<string, unknown> | null;
  ip?: string | null;
  /** 带时区偏移的 ISO 8601 串（后端列为 `DateTime(timezone=True)`） */
  created_at: string;
}

/** `GET /ov_audit/logs` 响应 `data`（`AuditLogPageOut`） */
export interface OVAuditLogPage {
  items: OVAuditLog[];
  total: number;
  page: number;
  page_size: number;
}

/** `GET /ov_audit/logs` 查询参数；`action` / `actor` / `start` / `end` 省略时不随请求发送 */
export interface OVAuditLogsQuery {
  action?: string;
  actor?: string;
  start?: string;
  end?: string;
  page: number;
  page_size: number;
}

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
