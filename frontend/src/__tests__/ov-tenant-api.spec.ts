/**
 * OV 团队域接口封装单元测试（契约对账表 #10–#15）
 *
 * `/ov_tenant/*` 后端尚未落地（DEC-052），故以 mock 的 `request` 断言精确的
 * URL、method 与参数位置（query / body / 路径段）。
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  request: vi.fn(),
}));

vi.mock("@utils", () => ({
  request: mocks.request,
}));

import OVTenantAPI, {
  type OVTenantCreatePayload,
  type OVTenantListItem,
  type OVTenantSyncReport,
  type OVTenantUpdatePayload,
  type OVErrorResponse,
  type OVFieldError,
} from "@/api/ov/tenant";

/** 类型只做编译期检查：确保手写类型与现网 schema 字段一致 */
const _typeCheck: {
  listItem: OVTenantListItem;
  syncReport: OVTenantSyncReport;
  create: OVTenantCreatePayload;
  update: OVTenantUpdatePayload;
  error: OVErrorResponse;
  fieldError: OVFieldError;
} = {
  listItem: {
    id: 1,
    account_id: "acme",
    display_name: "Acme 团队",
    remark: null,
    admin_user_id: "boss",
    user_count: 3,
    synced_at: null,
    created_at: null,
  },
  syncReport: {
    account_id: "acme",
    ov_user_count: 5,
    local_user_count: 3,
    matched: 3,
    missing_local: [{ ov_user_id: "carol", ov_role: "user", username: null }],
    extra_local: [],
    synced_at: "2026-10-29T09:00:00Z",
  },
  create: {
    account_id: "newco",
    admin_user_id: "newboss",
    admin_username: "newboss",
    admin_password: "Newboss#2026",
  },
  update: { display_name: "Acme 中国" },
  error: { code: 1, msg: "account_id 已存在", data: null, status_code: 409, success: false },
  fieldError: { loc: ["body", "admin_password"], msg: "密码长度需为 8-128 位" },
};

function lastCallConfig(): Record<string, unknown> {
  expect(mocks.request).toHaveBeenCalledTimes(1);
  return mocks.request.mock.calls[0]![0] as Record<string, unknown>;
}

describe("OVTenantAPI — GET /ov_tenant（列表）", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: { code: 0, msg: "成功", data: [], status_code: 200, success: true } });
  });

  it("以 GET 请求 /ov_tenant，不带 q 时无查询参数", async () => {
    await OVTenantAPI.list();

    const config = lastCallConfig();
    expect(config.url).toBe("/ov_tenant");
    expect(config.method).toBe("get");
    expect(config.params).toBeUndefined();
  });

  it("带 q 时以 params 携带查询参数（不在 URL 或 body 里）", async () => {
    await OVTenantAPI.list("ac");

    const config = lastCallConfig();
    expect(config.url).toBe("/ov_tenant");
    expect(config.method).toBe("get");
    expect(config.params).toEqual({ q: "ac" });
    expect(config.data).toBeUndefined();
  });
});

describe("OVTenantAPI — POST /ov_tenant（创建，成功 HTTP 201）", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: { code: 0, msg: "成功", data: {}, status_code: 201, success: true } });
  });

  it("以 POST 请求 /ov_tenant，载荷放请求体", async () => {
    const body: OVTenantCreatePayload = {
      account_id: "newco",
      admin_user_id: "newboss",
      admin_username: "newboss",
      admin_password: "Newboss#2026",
    };
    await OVTenantAPI.create(body);

    const config = lastCallConfig();
    expect(config.url).toBe("/ov_tenant");
    expect(config.method).toBe("post");
    expect(config.data).toEqual(body);
    expect(config.params).toBeUndefined();
  });

  it("成功提示与错误展示由页面处理（关闭拦截器默认提示）", async () => {
    await OVTenantAPI.create({
      account_id: "newco",
      admin_user_id: "newboss",
      admin_username: "newboss",
      admin_password: "Newboss#2026",
    });

    const config = lastCallConfig();
    expect(config.showSuccessMessage).toBe(false);
    expect(config.showErrorMessage).toBe(false);
  });
});

describe("OVTenantAPI — GET /ov_tenant/{tenant_id}（详情）", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: { code: 0, msg: "成功", data: {}, status_code: 200, success: true } });
  });

  it("以 GET 请求 /ov_tenant/{id}，id 在路径段", async () => {
    await OVTenantAPI.get(5);

    const config = lastCallConfig();
    expect(config.url).toBe("/ov_tenant/5");
    expect(config.method).toBe("get");
    expect(config.params).toBeUndefined();
  });
});

describe("OVTenantAPI — PATCH /ov_tenant/{tenant_id}（只改 display_name / remark）", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: { code: 0, msg: "成功", data: {}, status_code: 200, success: true } });
  });

  it("以 PATCH 请求 /ov_tenant/{id}，载荷放请求体", async () => {
    const body: OVTenantUpdatePayload = { display_name: "Acme 中国" };
    await OVTenantAPI.update(5, body);

    const config = lastCallConfig();
    expect(config.url).toBe("/ov_tenant/5");
    expect(config.method).toBe("patch");
    expect(config.data).toEqual(body);
  });
});

describe("OVTenantAPI — DELETE /ov_tenant/{tenant_id}（删除守卫）", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: { code: 0, msg: "成功", data: null, status_code: 200, success: true } });
  });

  it("以 DELETE 请求 /ov_tenant/{id}，携带请求体 { confirm: true }", async () => {
    await OVTenantAPI.remove(5);

    const config = lastCallConfig();
    expect(config.url).toBe("/ov_tenant/5");
    expect(config.method).toBe("delete");
    expect(config.data).toEqual({ confirm: true });
    expect(config.showSuccessMessage).toBe(false);
    expect(config.showErrorMessage).toBe(false);
  });
});

describe("OVTenantAPI — POST /ov_tenant/{tenant_id}/sync（同步报告）", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: { code: 0, msg: "成功", data: {}, status_code: 200, success: true } });
  });

  it("以 POST 请求 /ov_tenant/{id}/sync，不带请求体", async () => {
    await OVTenantAPI.sync(5);

    const config = lastCallConfig();
    expect(config.url).toBe("/ov_tenant/5/sync");
    expect(config.method).toBe("post");
    expect(config.data).toBeUndefined();
    expect(config.showSuccessMessage).toBe(false);
  });
});

describe("OVTenantAPI — 同时提供命名导出与默认导出", () => {
  it("default 与 OVTenantAPI 指向同一对象", async () => {
    const named = await import("@/api/ov/tenant");
    expect(named.OVTenantAPI).toBe(named.default);
  });
});
