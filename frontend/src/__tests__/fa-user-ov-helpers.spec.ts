/**
 * D-02：FA 用户页 OV 字段/操作纯函数测试
 *
 * 覆盖 buildUserPayload 的角色分流与字段清理、isUserActionDisabled 的超管/环境超管保护，
 * 以及团队 / OV 角色 / 开通密钥状态的展示映射。
 */
import { describe, expect, it } from "vitest";
import type { UserForm, UserInfo } from "@/api/module_system/user";
import {
  buildUserPayload,
  formatKeyState,
  formatOvRole,
  formatTeam,
  isUserActionDisabled,
} from "@/views/module_system/user/userOvHelpers";

function baseForm(overrides: Partial<UserForm> = {}): UserForm {
  return {
    id: undefined,
    username: "alice",
    name: "Alice",
    email: "alice@example.com",
    mobile: "13800000000",
    gender: "1",
    status: 0,
    description: "desc",
    ...overrides,
  };
}

function baseRow(overrides: Partial<UserInfo> = {}): UserInfo {
  return {
    id: 1,
    username: "alice",
    name: "Alice",
    ...overrides,
  };
}

describe("buildUserPayload", () => {
  it("admin 未选团队：去掉 ov_role 强制为 user，保留 tenant_id: null，并去除空白 seed", () => {
    const form = baseForm({
      tenant_id: null,
      ov_role: "team_admin",
      ov_user_id: "ov_u_1",
      seed: "   ",
    });
    const payload = buildUserPayload(form, "admin");
    expect(payload.ov_role).toBe("user");
    expect(payload.tenant_id).toBeNull();
    expect(payload.ov_user_id).toBeUndefined();
    expect(payload.seed).toBeUndefined();
    // 基础字段保留
    expect(payload.name).toBe("Alice");
    expect(payload.email).toBe("alice@example.com");
  });

  it("admin 选团队 + team_admin：保留团队/角色/ov_user_id，空白 seed 去除", () => {
    const form = baseForm({
      tenant_id: 5,
      ov_role: "team_admin",
      ov_user_id: "ov_u_1",
      seed: "   ",
    });
    const payload = buildUserPayload(form, "admin");
    expect(payload.tenant_id).toBe(5);
    expect(payload.ov_role).toBe("team_admin");
    expect(payload.ov_user_id).toBe("ov_u_1");
    expect("seed" in payload).toBe(false);
  });

  it("team_admin：删除 tenant_id/ov_role/ov_user_id/seed/role_ids/position_ids，保留基础字段", () => {
    const form = baseForm({
      tenant_id: 5,
      ov_role: "team_admin",
      ov_user_id: "ov_u_1",
      seed: "secret-seed",
      role_ids: [1, 2],
      position_ids: [3],
    });
    const payload = buildUserPayload(form, "team_admin");
    expect("tenant_id" in payload).toBe(false);
    expect("ov_role" in payload).toBe(false);
    expect("ov_user_id" in payload).toBe(false);
    expect("seed" in payload).toBe(false);
    expect("role_ids" in payload).toBe(false);
    expect("position_ids" in payload).toBe(false);
    expect(payload.name).toBe("Alice");
    expect(payload.email).toBe("alice@example.com");
    expect(payload.mobile).toBe("13800000000");
  });

  it("编辑已开通用户：不发送 tenant_id", () => {
    const form = baseForm({
      id: 9,
      tenant_id: 5,
      ov_role: "team_admin",
    }) as UserForm & { ov_provisioned?: boolean };
    form.ov_provisioned = true;
    const payload = buildUserPayload(form, "admin");
    expect("tenant_id" in payload).toBe(false);
    expect(payload.ov_role).toBe("team_admin");
  });
});

describe("isUserActionDisabled", () => {
  it("is_superuser 为 true 时禁用", () => {
    expect(isUserActionDisabled(baseRow({ is_superuser: true }))).toBe(true);
  });

  it("is_env_admin 为 true 时禁用", () => {
    expect(isUserActionDisabled(baseRow({ is_env_admin: true }), "admin")).toBe(true);
  });

  it("普通用户不禁用", () => {
    expect(isUserActionDisabled(baseRow())).toBe(false);
  });
});

describe("formatTeam", () => {
  it("tenant_name 优先于 account_id", () => {
    expect(formatTeam(baseRow({ tenant_name: "研发团队", account_id: "acct_1" }))).toBe("研发团队");
  });

  it("tenant_name 为空时回退 account_id", () => {
    expect(formatTeam(baseRow({ tenant_name: "", account_id: "acct_1" }))).toBe("acct_1");
  });

  it("均为空时显示 —", () => {
    expect(formatTeam(baseRow({ tenant_name: null, account_id: null }))).toBe("—");
  });
});

describe("formatOvRole", () => {
  it("平台管理员显示「平台管理员」", () => {
    expect(formatOvRole(baseRow({ dashboard_role: "admin" }))).toBe("平台管理员");
    expect(formatOvRole(baseRow({ is_superuser: true }))).toBe("平台管理员");
  });

  it("团队管理员显示「团队管理员」", () => {
    expect(formatOvRole(baseRow({ ov_role: "admin" }))).toBe("团队管理员");
    expect(formatOvRole(baseRow({ ov_role: "team_admin" }))).toBe("团队管理员");
  });

  it("普通用户显示「普通用户」", () => {
    expect(formatOvRole(baseRow({ ov_role: "user" }))).toBe("普通用户");
  });

  it("未开通显示 —", () => {
    expect(formatOvRole(baseRow({ ov_role: null, dashboard_role: "user" }))).toBe("—");
  });
});

describe("formatKeyState", () => {
  it("未开通", () => {
    expect(formatKeyState(baseRow({ ov_provisioned: false }))).toBe("未开通");
  });

  it("已开通·待签发", () => {
    expect(formatKeyState(baseRow({ ov_provisioned: true, key_state: "pending" }))).toBe(
      "已开通·待签发"
    );
  });

  it("已开通·正常", () => {
    expect(formatKeyState(baseRow({ ov_provisioned: true, key_state: "current" }))).toBe(
      "已开通·正常"
    );
  });
});
