/**
 * OpenViking Dashboard 业务域视图目录约定（DEC-036；只落约定，遵守 YAGNI 不提前堆造页面）：
 *
 * 视图路径即菜单行 `component_path`，相对 `frontend/src/views/`，由路由加载器解析成 `<视图路径>.vue`；
 * 页面路由沿用现网路径，一级页面直接挂在侧栏顶层（`/browse` 保留为一个目录，下挂四页）。
 *
 * - M12（已落地）：
 *   - `src/views/ov/change-password/` — 强制改密页（静态路由 `/change-password`）
 *
 * - M13（待落地 — 核心管理域，D6 首期不含 LDAP 配置页）：
 *   - `src/views/ov/tenant/`     — 租户（团队）列表与详情（详情 `/tenants/:id` 是隐藏页，不进菜单）
 *   - `src/views/ov/user/`       — OV 用户管理（两段式开通 / 角色 / 密钥重签 / 重置密码 / 启停 / 销户）
 *   - `src/views/ov/credential/` — 我的凭证与 CLI 指引
 *   - `src/views/ov/audit/`      — 操作审计
 *
 * - M14（待落地 — 数据看板域）：
 *   - `src/views/ov/overview/`          — 系统总览（KPI / 健康探针 / observer 七卡 / ECharts）
 *   - `src/views/ov/browse/skills/`     — Skills 浏览
 *   - `src/views/ov/browse/search/`     — 检索三模（Find / Search / Grep）
 *   - `src/views/ov/browse/resources/`  — 资源双栏树与内容预览/下载
 *   - `src/views/ov/browse/sessions/`   — 会话列表与时间线
 */

/**
 * 页面路由 → 视图路径
 *
 * 视图路径即菜单行的 `component_path`：相对 `frontend/src/views/`，不带 `.vue` 后缀。
 * 菜单行由后端下发，这里只供页面、路由与测试按「页面路由」直接查视图路径。
 */
export const OV_VIEW_PATHS = {
  // M12
  "/change-password": "ov/change-password/index",
  // M13
  "/tenants": "ov/tenant/index",
  "/tenants/:id": "ov/tenant/detail",
  "/users": "ov/user/index",
  "/credentials": "ov/credential/index",
  "/audit-logs": "ov/audit/index",
  // M14
  "/overview": "ov/overview/index",
  "/browse/skills": "ov/browse/skills/index",
  "/browse/search": "ov/browse/search/index",
  "/browse/resources": "ov/browse/resources/index",
  "/browse/sessions": "ov/browse/sessions/index",
} as const;
