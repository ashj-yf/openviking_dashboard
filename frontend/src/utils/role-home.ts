/**
 * 角色首页解析（M15a.2；现网 `homePathFor` 的 parity 移植）。
 *
 * 现网是纯前端三档矩阵（admin → /tenants、team_admin → /users、其余 → /credentials），
 * 迁移后矩阵本体在后端种子角色里（M9），前端仅按 `/ov_user/me` 下发的 `role` 解析落点：
 * 后端 `dashboard_role_of` 保证 role ∈ {admin, team_admin, user}（超管 → admin、
 * ov_role=admin → team_admin、其余 → user），未知/未加载一律按现网回退 `/credentials`。
 *
 * 消费方：路由守卫（`/` 与已登录访问登录页的重定向）、menuStore 首页路径
 * （顶栏 toHome、错误页「返回首页」）。
 */

/** 现网 homePathFor 三档首页（admin → /tenants、team_admin → /users、其余 → /credentials） */
export function resolveRoleHomePath(role: string | undefined | null): string {
  if (role === "admin") return "/tenants";
  if (role === "team_admin") return "/users";
  return "/credentials";
}
