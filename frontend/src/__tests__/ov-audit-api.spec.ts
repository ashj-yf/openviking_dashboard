/**
 * OV 审计域接口封装单元测试（契约对账表 #30 / #31）
 *
 * `/ov_audit/*` 后端要到 M9 才落地（DEC-052），故以 mock 的 `request` 断言
 * 精确的 URL、method 与参数位置（筛选与分页一律在 query 参数）。
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  request: vi.fn(),
}));

vi.mock("@utils", () => ({
  request: mocks.request,
}));

import { OVAuditAPI } from "@/api/ov/audit";

const AUDIT_PAGE = {
  items: [
    {
      id: 1,
      actor_user_id: 1,
      actor_name: "root",
      action: "tenant.create",
      target_type: "tenant",
      target_id: "acme",
      detail: { account_id: "acme" },
      ip: "10.0.0.8",
      created_at: "2026-11-01T08:00:00Z",
    },
  ],
  total: 1,
  page: 1,
  page_size: 20,
};

function envelope(data: unknown) {
  return { code: 0, msg: "成功", data, status_code: 200, success: true };
}

describe("OVAuditAPI — GET /ov_audit/logs", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: envelope(AUDIT_PAGE) });
  });

  it("以 GET 请求 /ov_audit/logs，筛选与分页位于 query 参数（无请求体）", async () => {
    await OVAuditAPI.listLogs({
      action: "tenant.",
      actor: "boss",
      start: "2026-01-01T08:00:00.000Z",
      end: "2026-01-02T09:00:00.000Z",
      page: 1,
      page_size: 20,
    });

    expect(mocks.request).toHaveBeenCalledTimes(1);
    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.url).toBe("/ov_audit/logs");
    expect(config.method).toBe("get");
    expect(config.data).toBeUndefined();
    expect(config.params).toEqual({
      action: "tenant.",
      actor: "boss",
      start: "2026-01-01T08:00:00.000Z",
      end: "2026-01-02T09:00:00.000Z",
      page: 1,
      page_size: 20,
    });
  });

  it("action/actor/start/end 省略时以 undefined 传递（不随请求序列化），分页照传", async () => {
    await OVAuditAPI.listLogs({ page: 2, page_size: 20 });

    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    const params = config.params as Record<string, unknown>;
    expect(params.page).toBe(2);
    expect(params.page_size).toBe(20);
    expect(params.action).toBeUndefined();
    expect(params.actor).toBeUndefined();
    expect(params.start).toBeUndefined();
    expect(params.end).toBeUndefined();
  });

  it("原样返回 ResponseSchema[AuditLogPageOut] 信封（{items,total,page,page_size}）", async () => {
    const response = await OVAuditAPI.listLogs({ page: 1, page_size: 20 });

    expect(response.data).toEqual(envelope(AUDIT_PAGE));
    expect(response.data.data).toEqual(AUDIT_PAGE);
  });
});

describe("OVAuditAPI — GET /ov_audit/ov", () => {
  beforeEach(() => {
    mocks.request.mockReset();
  });

  it("以 GET 请求 /ov_audit/ov（相对 baseURL，无 query、无请求体）", async () => {
    const payload = { total: 1, items: [{ ts: "2026-11-01T00:00:00Z", actor: "ovadmin" }] };
    mocks.request.mockResolvedValue({ data: envelope(payload) });

    await OVAuditAPI.listOvLogs();

    expect(mocks.request).toHaveBeenCalledTimes(1);
    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.url).toBe("/ov_audit/ov");
    expect(config.method).toBe("get");
    expect(config.params).toBeUndefined();
    expect(config.data).toBeUndefined();
  });

  it("原样返回 ResponseSchema[Any] 信封（data 为 OV 透传的原始 JSON）", async () => {
    const payload = { total: 1, items: [{ ts: "2026-11-01T00:00:00Z", actor: "ovadmin" }] };
    mocks.request.mockResolvedValue({ data: envelope(payload) });

    const response = await OVAuditAPI.listOvLogs();

    expect(response.data).toEqual(envelope(payload));
    expect(response.data.data).toEqual(payload);
  });
});
