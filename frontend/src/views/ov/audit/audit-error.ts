/**
 * 从请求错误中提取后端错误原文（审计页页面内告警条展示用，页面私有工具）。
 *
 * HTTP 层的业务 / 状态错误以 `HttpError` 形态 reject（`message` 即后端 `msg` 原文）；
 * 兜底覆盖普通 `Error` 与 HTTP 200 业务错误分支的 `AxiosResponse` 形态，避免 `[object Object]`。
 */
import { isHttpError } from "@utils";

export function extractErrorMessage(error: unknown): string {
  if (isHttpError(error)) return error.message;
  if (error instanceof Error) return error.message;
  const envelope = (error as { data?: ApiResponse } | null)?.data;
  if (envelope && typeof envelope.msg === "string" && envelope.msg) return envelope.msg;
  return String(error);
}
