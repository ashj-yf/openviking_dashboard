/**
 * OV 域统一的日期时间展示
 *
 * 现网全部列表与审计页都按 UTC 显示时间（与服务端容器时区一致，避免随浏览器时区漂移），新页面沿用。
 *
 * @module utils/ov/datetime
 */
import dayjs from "dayjs";
import utc from "dayjs/plugin/utc";

dayjs.extend(utc);

/**
 * 统一按 UTC 渲染为 `YYYY-MM-DD HH:mm`；空值返回 `—`，无法解析时原样返回。
 */
export function fmtDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const parsed = dayjs(value);
  return parsed.isValid() ? parsed.utc().format("YYYY-MM-DD HH:mm") : String(value);
}
