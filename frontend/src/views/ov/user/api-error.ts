/**
 * OV 用户页共享的接口错误提取（本目录各弹窗 / 页面共用）
 *
 * 写法照 M13a 的 `views/ov/tenant/api-error.ts`（同形状，另带 status 供 502/403 分支）。
 * FA 拦截器（`@utils/http`）的错误出口有两种形状：
 * 1. 业务码错误（HTTP 200 + code≠0）：`Promise.reject(response)` —— 拒绝值是响应对象，
 *    完整 `ErrorResponse` 信封在 `error.data`，`data` 可能是 422 字段错误列表；
 * 2. HTTP 级错误（4xx/5xx）：拒绝 `HttpError`，只有 `message`（后端 `msg` 优先）、`code`（HTTP 状态），
 *    信封不可达。
 *
 * 现网这些管理端点的 409/422/403/502 都是 HTTP 级错误（FA 的 OpenVikingError 处理器把
 * OV 401 映射为 HTTP 502，其余透传状态码），页面据此分支：502 半成品提示并关弹窗、
 * 403 全局消息提示、422 字段级挂载、其余就地展示文案。
 */
import type { OVErrorResponse, OVFieldError } from "@/api/ov/tenant";

/** 页面从接口错误中提取出的展示信息 */
export interface OVUserApiError {
  /** 整体展示文案（后端 `msg` 或调用方给的兜底文案） */
  message: string;
  /** HTTP 状态码（HttpError.code 或信封 status_code）；取不到时为 null */
  status: number | null;
  /** 字段级错误：`loc` 最后一个字段名 → 文案 */
  fields: Record<string, string>;
}

function isEnvelope(value: unknown): value is OVErrorResponse {
  return (
    typeof value === "object" &&
    value !== null &&
    typeof (value as OVErrorResponse).code === "number" &&
    typeof (value as OVErrorResponse).msg === "string" &&
    typeof (value as OVErrorResponse).success === "boolean"
  );
}

/** 信封 `data` 为字段错误列表时，按 `loc` 最后一个字段名归集 */
function pickFieldErrors(data: OVErrorResponse["data"]): Record<string, string> {
  const fields: Record<string, string> = {};
  if (!Array.isArray(data)) return fields;
  for (const item of data as OVFieldError[]) {
    if (!item || !Array.isArray(item.loc) || typeof item.msg !== "string") continue;
    const last = item.loc[item.loc.length - 1];
    if (typeof last === "string" && last && !(last in fields)) {
      fields[last] = item.msg;
    }
  }
  return fields;
}

/**
 * 从未知错误中提取整体文案、HTTP 状态与字段级错误。
 *
 * @param error    接口调用的拒绝值
 * @param fallback 整体文案兜底（现网口径：非 ApiError 的错误各弹窗给出固定文案）
 */
export function extractUserApiError(error: unknown, fallback: string): OVUserApiError {
  // 形状 1：响应对象拒绝（信封在 error.data）
  const data = (error as { data?: unknown } | null)?.data;
  if (isEnvelope(data)) {
    return {
      message: data.msg || fallback,
      status: typeof data.status_code === "number" ? data.status_code : null,
      fields: pickFieldErrors(data.data),
    };
  }
  // 形状 2：信封本身被拒绝（替身接口 / 拦截器演进后的可能形状）
  if (isEnvelope(error)) {
    return {
      message: error.msg || fallback,
      status: typeof error.status_code === "number" ? error.status_code : null,
      fields: pickFieldErrors(error.data),
    };
  }
  // 形状 3：HttpError / Error —— 只有 message 与 HTTP 状态码可用，整体展示
  if (error instanceof Error && error.message) {
    const status = (error as { code?: unknown }).code;
    return {
      message: error.message,
      status: typeof status === "number" ? status : null,
      fields: {},
    };
  }
  return { message: fallback, status: null, fields: {} };
}
