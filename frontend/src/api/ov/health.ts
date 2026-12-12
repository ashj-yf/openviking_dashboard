/**
 * GET /healthz 健康探活（对账表 #1；M15a.1）。
 *
 * 端点特性（随 M11 重建保持）：**公开免鉴权 + 裸 JSON**——无 FA `{code, msg, data, ...}`
 * 信封包裹，故不经 FA `request` 实例（其响应拦截器按信封解包），这里用原生 fetch 直取。
 * 公开端点不参与鉴权：token 绝不出现在本请求的 URL 或头中。
 *
 * 响应体四键（对账表 #1）：`{ status, db, openviking, version }`；`version` 探测不到为 null。
 */

export interface OVHealthStatus {
  status?: "ok" | "degraded";
  /** 数据库探针（SELECT 1）结果 */
  db: boolean;
  /** OpenViking 探针（/api/v1/debug/health）结果 */
  openviking: boolean;
  /** OV 版本（取自根路径 /health，取不到为 null） */
  version?: string | null;
}

/**
 * 拉取健康探活状态。网络失败 / 非 2xx 时抛错，由调用方（HealthDot）按「无法连接服务器」
 * 三态判定处理；不做自动重试（现网 react-query retry: false 语义，重试节奏交给轮询间隔）。
 *
 * 请求根路径 `/healthz`（M15a.1 修复轮 C1）：后端把探活端点直挂应用根路径（M11 红线 #5，
 * `WHITE_API_LIST_PATH` 白名单项同为裸 `/healthz`，与同表系统端点全部带 `/api/v1/` 前缀
 * 刻意不对称），**不经过** `VITE_APP_BASE_API`（/api/v1）前缀——与现网 `fetch("/healthz")`
 * 同口径；FA dev 代理按前缀分流，/api/v1/healthz 会打到后端 404。
 */
export async function getHealth(signal?: AbortSignal): Promise<OVHealthStatus> {
  const response = await fetch("/healthz", { signal });
  if (!response.ok) {
    throw new Error(`healthz responded ${response.status}`);
  }
  return (await response.json()) as OVHealthStatus;
}
