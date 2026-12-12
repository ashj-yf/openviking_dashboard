/**
 * OV 用户域接口封装单元测试（契约对账表 #3 / #4）
 *
 * `/ov_user/*` 后端尚未落地，故以 mock 的 `request` 断言精确的 URL、method 与请求体。
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  request: vi.fn(),
}));

vi.mock("@utils", () => ({
  request: mocks.request,
}));

import OVUserAPI from "@/api/ov/user";

describe("OVUserAPI — GET /ov_user/me", () => {
  beforeEach(() => {
    mocks.request.mockReset();
  });

  it("以 GET 请求 /ov_user/me（相对 baseURL，不带 query）", async () => {
    mocks.request.mockResolvedValue({
      data: { code: 0, msg: "获取成功", data: null, status_code: 200, success: true },
    });

    await OVUserAPI.getMe();

    expect(mocks.request).toHaveBeenCalledTimes(1);
    expect(mocks.request).toHaveBeenCalledWith({ url: "/ov_user/me", method: "get" });
  });

  it("原样返回 ResponseSchema[OVMeOutSchema] 信封", async () => {
    const me = {
      id: 1,
      username: "cc_admin",
      role: "admin",
      is_active: true,
      tenant_id: null,
      account_id: null,
      ov_user_id: null,
      ov_role: null,
      has_ov_key: false,
      key_synced_at: null,
      must_change_password: true,
      is_env_admin: true,
    };
    const envelope = { code: 0, msg: "获取成功", data: me, status_code: 200, success: true };
    mocks.request.mockResolvedValue({ data: envelope });

    const response = await OVUserAPI.getMe();

    expect(response.data).toEqual(envelope);
    expect(response.data.data.must_change_password).toBe(true);
  });
});

describe("OVUserAPI — POST /ov_user/change-password", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({
      data: { code: 0, msg: "修改密码成功", data: null, status_code: 200, success: true },
    });
  });

  it("以 POST 请求 /ov_user/change-password，请求体仅含 old_password / new_password", async () => {
    await OVUserAPI.changePassword({ old_password: "OldPass123", new_password: "NewPass2026!" });

    expect(mocks.request).toHaveBeenCalledTimes(1);
    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.url).toBe("/ov_user/change-password");
    expect(config.method).toBe("post");
    expect(config.data).toEqual({ old_password: "OldPass123", new_password: "NewPass2026!" });
    // 契约约束：请求体不携带 confirm_password，也不走 FA 的 PUT /system/user/password/change
    expect(Object.keys(config.data as object).sort()).toEqual(["new_password", "old_password"]);
  });

  it("不调用 FA 原生改密端点", async () => {
    await OVUserAPI.changePassword({ old_password: "OldPass123", new_password: "NewPass2026!" });

    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(String(config.url)).not.toContain("/system/user/password/change");
    expect(config.method).not.toBe("put");
  });

  it("成功提示交由改密页处理（关闭拦截器默认成功提示）", async () => {
    await OVUserAPI.changePassword({ old_password: "OldPass123", new_password: "NewPass2026!" });

    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.showSuccessMessage).toBe(false);
  });
});
