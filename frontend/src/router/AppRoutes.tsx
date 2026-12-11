import { useEffect, type ReactNode } from "react";
import { Spin } from "antd";
import { useQueryClient } from "@tanstack/react-query";
import { Navigate, Outlet, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { authExpired } from "@/api/client";
import type { Me } from "@/api/auth";
import { qk } from "@/api/query-keys";
import { useAuth } from "@/auth/auth-context";
import { can, homePathFor, type Permission, type Role } from "@/auth/permissions";
import { AppLayout } from "@/layouts/AppLayout";
import { ChangePasswordPage } from "@/pages/ChangePasswordPage";
// B3 追加：BRW Resources/Sessions 两页（B2 的 Skills/Search 路由由 B2 追加在先，勿重排）。
import { ResourcesPage } from "@/pages/browse/ResourcesPage";
import { SessionsPage } from "@/pages/browse/SessionsPage";
import { CredentialsPage } from "@/pages/credentials/CredentialsPage";
import { ForbiddenPage } from "@/pages/errors/ForbiddenPage";
import { NotFoundPage } from "@/pages/errors/NotFoundPage";
import { LdapConfigPage } from "@/pages/ldap/LdapConfigPage";
import { LoginPage } from "@/pages/LoginPage";
import { AuditListPage } from "@/pages/audit/AuditListPage";
import { OverviewPage } from "@/pages/overview/OverviewPage";
import { SearchPage } from "@/pages/browse/SearchPage";
import { SkillsPage } from "@/pages/browse/SkillsPage";
import { TenantDetailPage } from "@/pages/tenants/TenantDetailPage";
import { TenantListPage } from "@/pages/tenants/TenantListPage";
import { UserListPage } from "@/pages/users/UserListPage";
import { getToken } from "@/auth/token-store";

/** 监听 401 事件，统一跳登录（Api client 已在此前清除 token）。 */
function AuthBoundary() {
  const navigate = useNavigate();
  useEffect(() => {
    const onExpired = () =>
      navigate("/login", { replace: true, state: { expired: true } });
    authExpired.addEventListener("expired", onExpired);
    return () => authExpired.removeEventListener("expired", onExpired);
  }, [navigate]);
  return null;
}

function FullScreenSpin() {
  return (
    <div style={{ minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center" }}>
      <Spin size="large" />
    </div>
  );
}

function RequireAuth() {
  const { me, isLoading } = useAuth();
  const location = useLocation();
  if (getToken() === null) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  // 引导查询已结束却没有 me（如 /me 失败且未触发 401 事件），回登录页；
  // 引导未决不在此拦截——/change-password 必须立即可达，应用区由 BootstrapGate 等待。
  if (!me && !isLoading) return <Navigate to="/login" replace />;
  return <Outlet />;
}

/** 权限门禁（BRW）：permission 枚举 → can() 判定，越权跳 403。 */
function RequirePermission({ permission, children }: { permission: Permission; children: ReactNode }) {
  const { me } = useAuth();
  if (!me) return null;
  return can(me.role, permission) ? <>{children}</> : <Navigate to="/403" replace />;
}

export function RequireRole({ allow, children }: { allow: Role | Role[]; children: ReactNode }) {
  const { me } = useAuth();
  // 生产路径上 RequireRole 总在 RequireAuth 之内（me 必然已就绪）；
  // me 未就绪时不判定，避免会话引导期间误重定向到 /403。
  if (!me) return null;
  const roles = Array.isArray(allow) ? allow : [allow];
  if (roles.includes(me.role as Role)) return <>{children}</>;
  return <Navigate to="/403" replace />;
}

/** 应用区（含 HomeRedirect）等待 /me 落地，避免按默认角色误跳再纠正。 */
function BootstrapGate() {
  const { me, isLoading } = useAuth();
  if (getToken() !== null && !me && isLoading) return <FullScreenSpin />;
  return <Outlet />;
}

function ForceChangeGate() {
  const { me } = useAuth();
  const queryClient = useQueryClient();
  const location = useLocation();
  // 改密成功后在同一事件循环内 navigate：AuthProvider 位于 Router 外层，context
  // 刷新可能晚于本次路由渲染，故门禁位直接读实时缓存，避免被滞后的 me 弹回改密页。
  const mustChange =
    queryClient.getQueryData<Me>(qk.me)?.must_change_password ?? me?.must_change_password;
  if (mustChange && location.pathname !== "/change-password") {
    return <Navigate to="/change-password" replace />;
  }
  return <Outlet />;
}

function HomeRedirect() {
  const { me } = useAuth();
  return <Navigate to={homePathFor(me?.role)} replace />;
}

export function AppRoutes() {
  return (
    <>
      <AuthBoundary />
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route element={<RequireAuth />}>
          <Route path="/change-password" element={<ChangePasswordPage />} />
          <Route element={<BootstrapGate />}>
            <Route element={<ForceChangeGate />}>
              <Route element={<AppLayout />}>
                <Route index element={<HomeRedirect />} />
                <Route
                  path="/tenants"
                  element={
                    <RequireRole allow="admin">
                      <TenantListPage />
                    </RequireRole>
                  }
                />
                <Route
                  path="/tenants/:id"
                  element={
                    <RequireRole allow="admin">
                      <TenantDetailPage />
                    </RequireRole>
                  }
                />
                <Route
                  path="/users"
                  element={
                    <RequireRole allow={["admin", "team_admin"]}>
                      <UserListPage />
                    </RequireRole>
                  }
                />
                <Route
                  path="/overview"
                  element={
                    <RequireRole allow={["admin", "team_admin"]}>
                      <OverviewPage />
                    </RequireRole>
                  }
                />
                <Route
                  path="/audit-logs"
                  element={
                    <RequireRole allow={["admin", "team_admin"]}>
                      <AuditListPage />
                    </RequireRole>
                  }
                />
                <Route
                  path="/credentials"
                  element={
                    <RequireRole allow={["team_admin", "user"]}>
                      <CredentialsPage />
                    </RequireRole>
                  }
                />
                <Route
                  path="/ldap-config"
                  element={
                    <RequireRole allow="admin">
                      <LdapConfigPage />
                    </RequireRole>
                  }
                />
                {/* BRW 数据看板路由：browse:view 权限门禁（三角色全可见，未登录由 RequireAuth 拦截）。 */}
                <Route
                  path="/browse/resources"
                  element={
                    <RequirePermission permission="browse:view">
                      <ResourcesPage />
                    </RequirePermission>
                  }
                />
                <Route
                  path="/browse/sessions"
                  element={
                    <RequirePermission permission="browse:view">
                      <SessionsPage />
                    </RequirePermission>
                  }
                />
                <Route
                  path="/browse/skills"
                  element={
                    <RequirePermission permission="browse:view">
                      <SkillsPage />
                    </RequirePermission>
                  }
                />
                <Route
                  path="/browse/search"
                  element={
                    <RequirePermission permission="browse:view">
                      <SearchPage />
                    </RequirePermission>
                  }
                />
                <Route path="/403" element={<ForbiddenPage />} />
                <Route path="*" element={<NotFoundPage />} />
              </Route>
            </Route>
          </Route>
        </Route>
      </Routes>
    </>
  );
}
