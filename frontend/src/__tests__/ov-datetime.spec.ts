/**
 * OV 域统一的 UTC 时间格式化单元测试
 *
 * 现网全部列表与审计页都按 UTC 显示时间（与服务端容器时区一致，避免随浏览器时区漂移），新页面沿用。
 */
import { describe, expect, it } from "vitest";
import { fmtDateTime } from "@utils/ov/datetime";

describe("fmtDateTime（UTC，YYYY-MM-DD HH:mm）", () => {
  it("空值（null / undefined / 空串）返回占位符 —", () => {
    expect(fmtDateTime(null)).toBe("—");
    expect(fmtDateTime(undefined)).toBe("—");
    expect(fmtDateTime("")).toBe("—");
  });

  it("带时区的 ISO 字符串按 UTC 渲染，不同偏移量转成同一 UTC 时刻", () => {
    expect(fmtDateTime("2026-12-12T08:30:00+08:00")).toBe("2026-12-12 00:30");
    expect(fmtDateTime("2026-12-12T00:30:00Z")).toBe("2026-12-12 00:30");
    expect(fmtDateTime("2026-12-11T19:30:00-05:00")).toBe("2026-12-12 00:30");
    // 换算到 UTC 后落在前一天
    expect(fmtDateTime("2026-12-12T01:30:00+08:00")).toBe("2026-12-11 17:30");
  });

  it("只显示到分钟，丢弃秒", () => {
    expect(fmtDateTime("2026-12-12T00:30:59Z")).toBe("2026-12-12 00:30");
  });

  it("无法解析的输入原样返回", () => {
    expect(fmtDateTime("not-a-date")).toBe("not-a-date");
  });
});
