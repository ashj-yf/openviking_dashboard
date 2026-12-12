/**
 * browse 页共享的请求错误提取（Skills / Search 页错误位共用；M14c 的资源 / 会话页同款接法）。
 *
 * HTTP 层的业务 / 状态错误以 `HttpError` 形态 reject（`message` 即后端 `msg` 原文，
 * OV 错误的 `{detail, ov_status}` 文案由 FA 拦截器并入 msg）；
 * 兜底覆盖普通 `Error` 与 HTTP 200 业务错误分支的 `AxiosResponse` 形态，避免 `[object Object]`。
 */
import { isHttpError } from "@utils";

export function extractBrowseErrorMessage(error: unknown): string {
  if (isHttpError(error)) return error.message;
  if (error instanceof Error) return error.message;
  const envelope = (error as { data?: { msg?: unknown } } | null)?.data;
  if (envelope && typeof envelope.msg === "string" && envelope.msg) return envelope.msg;
  return String(error);
}
