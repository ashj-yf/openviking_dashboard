/**
 * OV 总览域接口封装单元测试（契约对账表 #32–#34）
 *
 * `/ov_overview/*` 后端 M11 才落地（DEC-052），故以 mock 的 `request` 断言精确的 URL、
 * method 与参数位置；`observerOne` 的路径参数须 encodeURIComponent。
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  request: vi.fn(),
}));

vi.mock("@utils", () => ({
  request: mocks.request,
}));

import OVOverviewAPI from "@/api/ov/overview";

describe("OVOverviewAPI — GET /ov_overview/summary", () => {
  beforeEach(() => {
    mocks.request.mockReset();
  });

  it("以 GET 请求 /ov_overview/summary（相对 baseURL，不带 query）", async () => {
    mocks.request.mockResolvedValue({
      data: { code: 0, msg: "成功", data: null, status_code: 200, success: true },
    });

    await OVOverviewAPI.summary();

    expect(mocks.request).toHaveBeenCalledTimes(1);
    expect(mocks.request).toHaveBeenCalledWith({ url: "/ov_overview/summary", method: "get" });
  });

  it("原样返回 ResponseSchema[OverviewSummaryOut] 信封", async () => {
    const summary = {
      tenant_count: 3,
      users_total: 12,
      users_active: 10,
      users_disabled: 2,
      ov_summary: { tenants: 3 },
      ov_health: { status: "ok" },
      ov_error: null,
    };
    mocks.request.mockResolvedValue({
      data: { code: 0, msg: "成功", data: summary, status_code: 200, success: true },
    });

    const response = await OVOverviewAPI.summary();

    expect(response.data.data).toEqual(summary);
    expect(response.data.data.ov_error).toBeNull();
  });
});

describe("OVOverviewAPI — GET /ov_overview/observer", () => {
  beforeEach(() => {
    mocks.request.mockReset();
  });

  it("以 GET 请求 /ov_overview/observer（不带 query）", async () => {
    mocks.request.mockResolvedValue({
      data: { code: 0, msg: "成功", data: null, status_code: 200, success: true },
    });

    await OVOverviewAPI.observer();

    expect(mocks.request).toHaveBeenCalledTimes(1);
    expect(mocks.request).toHaveBeenCalledWith({ url: "/ov_overview/observer", method: "get" });
  });

  it("原样返回 ResponseSchema[ObserverAggregateOut] 信封", async () => {
    const aggregate = {
      components: {
        queue: { data: { component: "queue" }, error: null },
        lock: { data: null, error: "锁服务超时" },
      },
    };
    mocks.request.mockResolvedValue({
      data: { code: 0, msg: "成功", data: aggregate, status_code: 200, success: true },
    });

    const response = await OVOverviewAPI.observer();

    expect(response.data.data).toEqual(aggregate);
    expect(response.data.data.components.lock?.error).toBe("锁服务超时");
  });
});

describe("OVOverviewAPI — GET /ov_overview/observer/{component}", () => {
  beforeEach(() => {
    mocks.request.mockReset();
  });

  it("以 GET 请求 /ov_overview/observer/{component}（路径参数原样拼接）", async () => {
    mocks.request.mockResolvedValue({
      data: { code: 0, msg: "成功", data: null, status_code: 200, success: true },
    });

    await OVOverviewAPI.observerOne("queue");

    expect(mocks.request).toHaveBeenCalledTimes(1);
    expect(mocks.request).toHaveBeenCalledWith({
      url: "/ov_overview/observer/queue",
      method: "get",
    });
  });

  it("路径参数经 encodeURIComponent（空格与斜杠编码，防路径注入）", async () => {
    mocks.request.mockResolvedValue({
      data: { code: 0, msg: "成功", data: null, status_code: 200, success: true },
    });

    await OVOverviewAPI.observerOne("a b/c");

    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.url).toBe("/ov_overview/observer/a%20b%2Fc");
    expect(String(config.url).split("/").length).toBe(4);
  });

  it("原样返回 ResponseSchema[ObserverComponentOut] 信封（单组件原始数据）", async () => {
    const component = { data: { component: "vikingdb", rows: 42 }, error: null };
    mocks.request.mockResolvedValue({
      data: { code: 0, msg: "成功", data: component, status_code: 200, success: true },
    });

    const response = await OVOverviewAPI.observerOne("vikingdb");

    expect(response.data.data).toEqual(component);
  });
});
