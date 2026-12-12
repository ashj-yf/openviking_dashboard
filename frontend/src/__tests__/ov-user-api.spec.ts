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

import OVUserAPI, { OVUserAPI as OVUserAPIModule } from "@/api/ov/user";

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

// ────────────── 管理端十端点（契约对账表 #16–#25） ──────────────

const OK_ENVELOPE = { code: 0, msg: "成功", data: null, status_code: 200, success: true };

describe("OVUserAPI — GET /ov_user（用户列表，#16）", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: OK_ENVELOPE });
  });

  it("平台管理员筛选：tenant_id 与 keyword 以 query 参数携带", async () => {
    await OVUserAPI.list({ tenant_id: 1, keyword: "alice" });

    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.url).toBe("/ov_user");
    expect(config.method).toBe("get");
    expect(config.params).toEqual({ tenant_id: 1, keyword: "alice" });
  });

  it("team_admin 视角不发送 tenant_id，keyword 为空时不携带空参数", async () => {
    await OVUserAPI.list({ tenant_id: null, keyword: "" });

    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.params).toBeUndefined();
  });

  it("仅关键字筛选：keyword 以 query 携带", async () => {
    await OVUserAPI.list({ keyword: "carol" });

    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.params).toEqual({ keyword: "carol" });
  });
});

describe("OVUserAPI — POST /ov_user（开通用户，#17）", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: OK_ENVELOPE });
  });

  it("以 POST 请求 /ov_user，请求体放 body（成功 HTTP 201，信封由调用方读取）", async () => {
    await OVUserAPI.create({
      username: "dave",
      password: "Dave#202600",
      tenant_id: 1,
      ov_user_id: "dave",
      role: "user",
    });

    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.url).toBe("/ov_user");
    expect(config.method).toBe("post");
    expect(config.data).toEqual({
      username: "dave",
      password: "Dave#202600",
      tenant_id: 1,
      ov_user_id: "dave",
      role: "user",
    });
    expect(config.showSuccessMessage).toBe(false);
    expect(config.showErrorMessage).toBe(false);
  });
});

describe("OVUserAPI — POST /ov_user/{id}/provision（未开通用户开通，#18）", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: OK_ENVELOPE });
  });

  it("以 POST 请求 /ov_user/{id}/provision，路径携带 user_id，请求体含 tenant_id/role/ov_user_id", async () => {
    await OVUserAPI.provision(21, {
      tenant_id: 1,
      role: "team_admin",
      ov_user_id: "ldapguy-ov",
    });

    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.url).toBe("/ov_user/21/provision");
    expect(config.method).toBe("post");
    expect(config.data).toEqual({ tenant_id: 1, role: "team_admin", ov_user_id: "ldapguy-ov" });
  });
});

describe("OVUserAPI — PATCH /ov_user/{id}/role（角色变更，#19）", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: OK_ENVELOPE });
  });

  it("以 PATCH 请求 /ov_user/{id}/role，请求体仅含 role", async () => {
    await OVUserAPI.setRole(3, "team_admin");

    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.url).toBe("/ov_user/3/role");
    expect(config.method).toBe("patch");
    expect(config.data).toEqual({ role: "team_admin" });
    expect(config.showSuccessMessage).toBe(false);
    expect(config.showErrorMessage).toBe(false);
  });
});

describe("OVUserAPI — POST /ov_user/{id}/reset-password（重置密码，#20）", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: OK_ENVELOPE });
  });

  it("请求体含 new_password / regenerate_key / seed（联动重签口径）", async () => {
    await OVUserAPI.resetPassword(3, {
      new_password: "Alice#202611",
      regenerate_key: true,
      seed: "seed-1",
    });

    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.url).toBe("/ov_user/3/reset-password");
    expect(config.method).toBe("post");
    expect(config.data).toEqual({
      new_password: "Alice#202611",
      regenerate_key: true,
      seed: "seed-1",
    });
    // 口令纪律：不落全局提示（页面就地处理），也不写日志/存储
    expect(config.showSuccessMessage).toBe(false);
    expect(config.showErrorMessage).toBe(false);
  });
});

describe("OVUserAPI — POST /ov_user/{id}/disable 与 /enable（停用/启用，#21/#22）", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: OK_ENVELOPE });
  });

  it("停用发送 POST /ov_user/{id}/disable，无请求体", async () => {
    await OVUserAPI.setEnabled(3, false);

    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.url).toBe("/ov_user/3/disable");
    expect(config.method).toBe("post");
    expect(config.data).toBeUndefined();
  });

  it("启用发送 POST /ov_user/{id}/enable，无请求体", async () => {
    await OVUserAPI.setEnabled(3, true);

    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.url).toBe("/ov_user/3/enable");
    expect(config.method).toBe("post");
    expect(config.data).toBeUndefined();
  });
});

describe("OVUserAPI — POST /ov_user/{id}/regenerate-key（重签 key，#23）", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: OK_ENVELOPE });
  });

  it("带 seed 时请求体为 { seed }；无 seed 时显式 { seed: null }（现网口径）", async () => {
    await OVUserAPI.regenerateKey(41, "seed-9");
    let config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.url).toBe("/ov_user/41/regenerate-key");
    expect(config.method).toBe("post");
    expect(config.data).toEqual({ seed: "seed-9" });

    mocks.request.mockClear();
    await OVUserAPI.regenerateKey(41);
    config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.data).toEqual({ seed: null });
  });
});

describe("OVUserAPI — DELETE /ov_user/{id}（销户，#24）", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: OK_ENVELOPE });
  });

  it("以 DELETE 请求 /ov_user/{id}，成功 HTTP 200（原 204）", async () => {
    await OVUserAPI.remove(8);

    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.url).toBe("/ov_user/8");
    expect(config.method).toBe("delete");
    expect(config.showSuccessMessage).toBe(false);
    expect(config.showErrorMessage).toBe(false);
  });
});

describe("OVUserAPI — POST /ov_user/{id}/sync（只读校准，#25）", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({
      data: {
        code: 0,
        msg: "成功",
        data: {
          account_id: "acme",
          ov_user_id: "alice",
          ov_exists: true,
          local_ov_role: "user",
          ov_role: "user",
          consistent: true,
        },
        status_code: 200,
        success: true,
      },
    });
  });

  it("以 POST 请求 /ov_user/{id}/sync，返回校准报告信封", async () => {
    const response = await OVUserAPI.sync(3);

    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.url).toBe("/ov_user/3/sync");
    expect(config.method).toBe("post");
    expect(response.data.data?.consistent).toBe(true);
    expect(response.data.data?.ov_exists).toBe(true);
  });
});

describe("OVUserAPI — 管理端方法命名与默认导出", () => {
  it("导出十个管理端方法（对账表 #16–#25），与默认导出同源", () => {
    const names = [
      "list",
      "create",
      "provision",
      "setRole",
      "resetPassword",
      "setEnabled",
      "regenerateKey",
      "remove",
      "sync",
    ];
    for (const name of names) {
      expect(typeof (OVUserAPI as Record<string, unknown>)[name]).toBe("function");
      expect(typeof (OVUserAPIModule as Record<string, unknown>)[name]).toBe("function");
    }
    expect(OVUserAPIModule).toBe(OVUserAPI);
  });
});
