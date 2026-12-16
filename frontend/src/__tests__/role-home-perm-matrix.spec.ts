/**
 * M15a.2 权限矩阵与角色首页——现网 permissions.test.ts + homePathFor 的 parity 移植
 *
 * 输入口径：**M9 种子角色 → prems 集合**（backend/app/plugin/ov_rbac.py 的
 * OV_TEAM_ADMIN_ALLOWED / OV_USER_ALLOWED 逐字转写；平台管理员靠 is_superuser 直通、
 * 不设授权）。对每个页面权限点 × 三角色逐格断言 checkPerm 结果与现网 can() 矩阵一致。
 *
 * 已记录的口径差异（后端 M9 设计决定，见报告）：
 * - admin × credentials:view：现网为 false（平台 admin 无 OV 身份，凭证区对其关闭）；
 *   FA 为 true（is_superuser 直通，端点与菜单同样放行）。
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ user: {} as any }));
vi.mock("@stores", () => ({ useUserStore: () => mocks.user }));
vi.mock("@/constants", () => ({ ROLE_ROOT: "root" }));

import { checkPerm } from "@/utils/checkPerm";
import { resolveRoleHomePath } from "@/utils/role-home";

/** M9 种子：ov_team_admin 允许的权限点（ov_rbac.py OV_TEAM_ADMIN_ALLOWED 逐字） */
const M9_TEAM_ADMIN_PREMS = [
  "ov:user:query",
  "ov:user:create",
  "ov:user:reset_password",
  "ov:user:status",
  "ov:user:regenerate_key",
  "ov:user:delete",
  "ov:credential:view",
  "ov:audit:query",
  "ov:overview:summary",
  "ov:browse:view",
];

/** M9 种子：ov_user 允许的权限点（ov_rbac.py OV_USER_ALLOWED 逐字） */
const M9_USER_PREMS = ["ov:credential:view", "ov:browse:view"];

/** FA 页面权限点 → 现网七权限点中的对应物（ldap:manage 除外——D6 首期无 LDAP 页） */
const PAGE_PERM_MATRIX = [
  { fa: "ov:tenant:query", legacy: "tenants:manage" },
  { fa: "ov:user:query", legacy: "users:manage" },
  { fa: "ov:credential:view", legacy: "credentials:view" },
  { fa: "ov:audit:query", legacy: "audit:view" },
  { fa: "ov:overview:summary", legacy: "overview:view" },
  { fa: "ov:browse:view", legacy: "browse:view" },
] as const;

/** 现网 can(role, permission) 矩阵（permissions.ts 逐格转写；undefined=未登录） */
const LEGACY_CAN = {
  "tenants:manage": { admin: true, team_admin: false, user: false, undefined: false },
  "users:manage": { admin: true, team_admin: true, user: false, undefined: false },
  "credentials:view": { admin: false, team_admin: true, user: true, undefined: false },
  "audit:view": { admin: true, team_admin: true, user: false, undefined: false },
  "overview:view": { admin: true, team_admin: true, user: false, undefined: false },
  "browse:view": { admin: true, team_admin: true, user: true, undefined: false },
} as const;

function setUser(kind: "admin" | "team_admin" | "user" | "anonymous") {
  if (kind === "admin") {
    // M9：平台管理员靠 is_superuser 直通，不设授权（prems 为空）
    mocks.user = { basicInfo: { is_superuser: true, roles: [] }, prems: [] };
  } else if (kind === "team_admin") {
    mocks.user = { basicInfo: { is_superuser: false, roles: [] }, prems: [...M9_TEAM_ADMIN_PREMS] };
  } else if (kind === "user") {
    mocks.user = { basicInfo: { is_superuser: false, roles: [] }, prems: [...M9_USER_PREMS] };
  } else {
    mocks.user = {};
  }
}

beforeEach(() => {
  mocks.user = {};
});

describe("resolveRoleHomePath（三档首页，DEC-060 / DEC-061 修订）", () => {
  it.each([
    // DEC-061：OV 团队管理页入口撤下（/tenants 菜单行 hidden），admin 落点改为总览看板
    ["admin", "/overview"],
    // DEC-060：OV 用户页入口撤下（/users 菜单行 hidden），team_admin 落点改为凭证页
    ["team_admin", "/credentials"],
    ["user", "/credentials"],
    [undefined, "/credentials"],
    [null, "/credentials"],
    ["unknown-role", "/credentials"],
  ])("role=%s → %s", (role, expected) => {
    expect(resolveRoleHomePath(role as string | undefined | null)).toBe(expected);
  });
});

describe("checkPerm × M9 种子 prems 的逐格矩阵（现网 can() parity）", () => {
  it.each(PAGE_PERM_MATRIX.map((cell) => [cell.fa, cell.legacy]))(
    "%s ↔ 现网 %s：team_admin / user 两格与现网一致",
    (faPerm, legacyPerm) => {
      setUser("team_admin");
      expect(checkPerm(faPerm)).toBe(LEGACY_CAN[legacyPerm].team_admin);
      setUser("user");
      expect(checkPerm(faPerm)).toBe(LEGACY_CAN[legacyPerm].user);
      setUser("anonymous");
      expect(checkPerm(faPerm)).toBe(LEGACY_CAN[legacyPerm].undefined);
    }
  );

  it.each(PAGE_PERM_MATRIX.filter((c) => c.fa !== "ov:credential:view").map((c) => [c.fa, c.legacy]))(
    "%s ↔ 现网 %s：admin 格与现网一致",
    (faPerm, legacyPerm) => {
      setUser("admin");
      expect(checkPerm(faPerm)).toBe(LEGACY_CAN[legacyPerm].admin);
    }
  );

  it("已记录口径差异：admin × credentials:view——现网 false，FA 由 is_superuser 直通为 true", () => {
    setUser("admin");
    expect(checkPerm("ov:credential:view")).toBe(true);
    expect(LEGACY_CAN["credentials:view"].admin).toBe(false);
  });

  it("M9 种子不含 ldap 权限点（D6 首期无 LDAP 页，现网 ldap:manage 不迁）", () => {
    for (const prem of [...M9_TEAM_ADMIN_PREMS, ...M9_USER_PREMS]) {
      expect(prem.includes("ldap")).toBe(false);
    }
  });

  it("角色 prems 集合恰好覆盖六个页面权限点中的应有项（对账表 3.2 / MENU_REGISTRY 页面行）", () => {
    const pagePerms: string[] = PAGE_PERM_MATRIX.map((c) => c.fa);
    const teamAdminPagePerms = M9_TEAM_ADMIN_PREMS.filter((p) => pagePerms.includes(p));
    // team_admin 拥有除 ov:tenant:query 外的全部页面权限点
    expect(teamAdminPagePerms.sort()).toEqual(pagePerms.filter((p) => p !== "ov:tenant:query").sort());
    // user 恰好两个：凭证与数据看板
    expect(M9_USER_PREMS.slice().sort()).toEqual(["ov:browse:view", "ov:credential:view"]);
  });
});
