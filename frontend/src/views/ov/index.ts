/**
 * OpenViking Dashboard 业务域视图目录约定（预留入口，遵守 YAGNI 不提前堆造页面）：
 *
 * - M12（已落地）：
 *   - `src/views/ov/change-password/index.vue` — 强制改密页（路由 `/change-password`）
 *
 * - M13（待落地 — 核心管理域，D6 首期不含 LDAP 配置页）：
 *   - `src/views/ov/tenants/`     — 租户（团队）列表与详情
 *   - `src/views/ov/users/`       — OV 用户管理（两段式开通 / 角色 / 密钥重签 / 重置密码 / 启停 / 销户）
 *   - `src/views/ov/credentials/` — 我的凭证与 CLI 指引
 *
 * - M14（待落地 — 数据看板域）：
 *   - `src/views/ov/overview/`    — 系统总览（KPI / 健康探针 / observer 七卡 / ECharts）
 *   - `src/views/ov/skills/`      — Skills 浏览
 *   - `src/views/ov/search/`      — 检索三模（Find / Search / Grep）
 *   - `src/views/ov/resources/`   — 资源双栏树与内容预览/下载
 *   - `src/views/ov/sessions/`    — 会话列表与时间线
 */

export const OV_RESERVED_VIEW_DOMAINS = {
  changePassword: "ov/change-password/index",
  // M13 预留路径前缀
  tenants: "ov/tenants/index",
  users: "ov/users/index",
  credentials: "ov/credentials/index",
  // M14 预留路径前缀
  overview: "ov/overview/index",
  skills: "ov/skills/index",
  search: "ov/search/index",
  resources: "ov/resources/index",
  sessions: "ov/sessions/index",
} as const;
