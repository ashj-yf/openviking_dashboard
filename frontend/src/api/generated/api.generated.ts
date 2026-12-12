/**
 * ⚠️ 生成文件——请勿手工编辑（DO NOT EDIT）。
 *
 * 来源快照：frontend/contract/openapi.json（M18 冻结产物，本文件生成器零改动该快照）
 * 快照标识：info.title="OpenViking Dashboard" info.version="0.1.0"
 * 快照 sha256：0a9e6ab2a50eb5b58415260895334e6d6fc2283480c3b37a4627e80807af730b（重跑生成器即校验快照与生成物对应关系）
 * 契约基点：M18（快照实拉收编于集成分支提交 f9c8381，f371d65 收账）
 * 生成命令：node scripts/generate-api.mjs（frontend/ 下零依赖手写生成器）
 * 幂等性：同一快照重复运行输出字节级一致（无时间戳等易变内容）。
 *
 * 手工校正清单（M15b.3，M18 评审 Minor-1 透传）：
 * 1. POST /system/auth/login——快照 200 schema 为裸 LoginOutSchema（后端 response_model
 *    声明滞后于运行期行为），运行期实际返回 ResponseSchema 信封（M18 smoke 断言信封五键
 *    + data.access_token）。生成物按运行期信封形态输出：SystemAuthLoginPostData =
 *    LoginOutSchema、SystemAuthLoginPostEnvelope = Envelope<LoginOutSchema>。
 * 2. 同类审查（M18 smoke 实测端点逐一核对声明 vs 运行期）：GET /ov_user/me（声明
 *    ResponseSchema[OVMeOutSchema]，运行期信封 data.username ✓ 一致）、GET /healthz
 *    （声明裸 HealthResponse，运行期裸四键 ✓ 一致）、其余 ov_* 端点声明即信封形态
 *    ✓ 一致——仅 login 需要校正。
 * 3. 形状选择（M15b.3「union vs 契约 const」条款，非运行期不一致）：OVUserOut.auth_source
 *    快照声明为 const "local"（D6 首期不迁 LDAP 的阶段性快照形态），生成时保留前端领域
 *    union "local" | "ldap"——视图保留 LDAP 防御分支（M15a 现网 UserActions 移植），类型层
 *    收紧会使防御分支静态不可达；LDAP 落地、契约放宽为真实枚举后重新生成即自然收敛。
 *
 * 生成范围：快照全部 42 个 ov_* 操作 + /healthz + 3 个 FA 等价端点（/system/auth/login、
 * /system/auth/logout、/system/user/current/info）。browse 域 14 端点契约 data 为 Any
 * （无形状）→ Data=unknown，api 层宽形状透传类型为前端口径（M18 报告 §5.5 同口径）。
 */

// ─────────────────────────── 信封（契约 ResponseSchema 泛型） ───────────────────────────

/**
 * FA 响应信封（契约 `ResponseSchema` 泛型五键；实例化形态 `data` 为 anyOf [X, null] → 可空）。
 * 注意：前端运行时全局约定 `ApiResponse<T>`（types/global.d.ts）将 `data` 声明为必有（T）；
 * 本类型为契约权威形态（含可空性），供对账与后续切换使用。api 层函数返回形态仍用 ApiResponse。
 */
export interface Envelope<T = unknown> {
  code: number;
  msg: string;
  data: T | null;
  status_code: number;
  success: boolean;
}

// ─────────────────────────── 组件 schema（components.schemas，逐名对账） ───────────────────────────

/** 一条审计日志；``detail`` 为容错解析后的对象（空值 / 坏 JSON / 非对象 → ``{"_raw": 原串}`` / null）。 */
export interface AuditLogOut {
  id: number;
  actor_user_id?: number | null;
  actor_name: string;
  action: string;
  target_type?: string | null;
  target_id?: string | null;
  detail?: Record<string, unknown> | null;
  ip?: string | null;
  created_at: string;
}

/** 审计日志分页（``{items, total, page, page_size}``，沿用现网响应形态）。 */
export interface AuditLogPageOut {
  items: AuditLogOut[];
  total: number;
  page: number;
  page_size: number;
}

export interface Body_login_for_access_token_controller_system_auth_login_post {
  grant_type?: string | null;
  scope?: string;
  client_id?: string | null;
  client_secret?: string | null;
  username: string;
  password: string;
  captcha_key?: string | null;
  captcha?: string | null;
  login_type?: string | null;
}

/** 通用信息模型 */
export interface CommonSchema {
  id: number;
  name: string;
  status: number;
}

/** 当前用户信息响应（含完整菜单/角色/岗位等嵌套数据） */
export interface CurrentUserOutSchema {
  created_id?: number | null;
  created_by?: CommonSchema | null;
  updated_id?: number | null;
  updated_by?: CommonSchema | null;
  deleted_id?: number | null;
  deleted_by?: CommonSchema | null;
  id?: number;
  uuid?: string | null;
  created_time?: string | null;
  updated_time?: string | null;
  is_deleted?: boolean;
  deleted_time?: string | null;
  username?: string | null;
  name?: string | null;
  dept_id?: number | null;
  is_superuser?: boolean;
  mobile?: string | null;
  email?: string | null;
  gender?: string | null;
  avatar?: string | null;
  status?: number | null;
  description?: string | null;
  role_ids?: number[] | null;
  position_ids?: number[] | null;
  dept_name?: string | null;
  last_login?: string | null;
  dept?: CommonSchema | null;
  positions?: CommonSchema[] | null;
  roles?: RoleOutSchema[] | null;
  menus?: MenuTreeOutSchema[] | null;
  gitee_login?: string | null;
  github_login?: string | null;
  wx_login?: string | null;
  qq_login?: string | null;
}

/** 部门详情响应模型（不含 children，用于详情和更新） */
export interface DeptOutSchema {
  created_id?: number | null;
  created_by?: CommonSchema | null;
  updated_id?: number | null;
  updated_by?: CommonSchema | null;
  deleted_id?: number | null;
  deleted_by?: CommonSchema | null;
  id?: number | null;
  uuid?: string | null;
  created_time?: string | null;
  updated_time?: string | null;
  is_deleted?: boolean;
  deleted_time?: string | null;
  name: string;
  order?: number;
  code: string;
  parent_id?: number | null;
  status?: number;
  description?: string | null;
  parent_name?: string | null;
}

/** search/find 白名单 body（v0.5.4 FindRequest 子集，未知字段 422）。 */
export interface FindBody {
  query: string;
  limit?: number | null;
  score_threshold?: number | null;
  filter?: Record<string, unknown> | null;
  tags?: string[] | null;
  level?: unknown;
  read_content?: boolean | null;
}

/** search/glob 白名单 body（pattern/uri 必填，uri 校验 viking:// 前缀）。 */
export interface GlobBody {
  pattern: string;
  uri: string;
  node_limit?: number | null;
  extra_fields?: string[] | null;
  tags?: string[] | null;
  include_tags?: boolean | null;
}

/** search/grep 白名单 body（pattern/uri 必填，uri 校验 viking:// 前缀）。 */
export interface GrepBody {
  pattern: string;
  uri: string;
  exclude_uri?: string | null;
  case_insensitive?: boolean | null;
  node_limit?: number | null;
  level_limit?: number | null;
  tags?: string[] | null;
  include_tags?: boolean | null;
  before_context?: number | null;
  after_context?: number | null;
}

/** ``/healthz`` 响应体（对账表 #1：不走信封，原样四键；仅用于 OpenAPI 展示）。 */
export interface HealthResponse {
  status: "ok" | "degraded";
  db: boolean;
  openviking: boolean;
  version?: string | null;
}

/** 登录响应 */
export interface LoginOutSchema {
  access_token: string;
  refresh_token: string;
  token_type?: string;
  expires_in: number;
  user_info?: Record<string, unknown>;
}

/** 菜单详情响应模型（不含 children，用于详情和更新） */
export interface MenuOutSchema {
  id?: number | null;
  uuid?: string | null;
  created_time?: string | null;
  updated_time?: string | null;
  is_deleted?: boolean;
  deleted_time?: string | null;
  name: string;
  type: number;
  order: number;
  permission?: string | null;
  icon?: string | null;
  route_name?: string | null;
  route_path?: string | null;
  component_path?: string | null;
  redirect?: string | null;
  hidden?: boolean;
  keep_alive?: boolean;
  always_show?: boolean;
  title?: string | null;
  params?: Record<string, string>[] | null;
  affix?: boolean;
  parent_id?: number | null;
  status?: number;
  description?: string | null;
  link?: string | null;
  is_iframe?: boolean;
  is_hide_tab?: boolean;
  active_path?: string | null;
  show_badge?: boolean;
  show_text_badge?: string | null;
  scope?: "web" | "app";
  parent_name?: string | null;
}

/** 菜单树形响应模型（含 children，用于树形列表） */
export interface MenuTreeOutSchema {
  id?: number | null;
  uuid?: string | null;
  created_time?: string | null;
  updated_time?: string | null;
  is_deleted?: boolean;
  deleted_time?: string | null;
  name: string;
  type: number;
  order: number;
  permission?: string | null;
  icon?: string | null;
  route_name?: string | null;
  route_path?: string | null;
  component_path?: string | null;
  redirect?: string | null;
  hidden?: boolean;
  keep_alive?: boolean;
  always_show?: boolean;
  title?: string | null;
  params?: Record<string, string>[] | null;
  affix?: boolean;
  parent_id?: number | null;
  status?: number;
  description?: string | null;
  link?: string | null;
  is_iframe?: boolean;
  is_hide_tab?: boolean;
  active_path?: string | null;
  show_badge?: boolean;
  show_text_badge?: string | null;
  scope?: "web" | "app";
  parent_name?: string | null;
  children?: MenuTreeOutSchema[] | null;
}

export interface OVChangePasswordRequest {
  old_password: string;
  new_password: string;
}

/** 打码视图：仅打码值与提示位，永不含明文 key 与密文。 */
export interface OVCredentialView {
  endpoint: string;
  account_id: string;
  ov_user_id: string;
  has_key: boolean;
  key_masked?: string | null;
  key_hint?: string | null;
  seed_used?: boolean;
  key_synced_at?: string | null;
}

export interface OVKeyRegenerateRequest {
  seed?: string | null;
}

/** 当前登录用户信息；只暴露 OV key 是否存在的布尔位，不含任何密文。 */
export interface OVMeOutSchema {
  id: number;
  username: string;
  role: string;
  is_active: boolean;
  tenant_id?: number | null;
  account_id?: string | null;
  ov_user_id?: string | null;
  ov_role?: string | null;
  has_ov_key?: boolean;
  key_synced_at?: string | null;
  must_change_password?: boolean;
  is_env_admin?: boolean;
}

/** 揭露 / 复制 / 重签响应：打码视图 + 明文 key（明文 key 的唯一合法出口）。 */
export interface OVRevealedKey {
  endpoint: string;
  account_id: string;
  ov_user_id: string;
  has_key: boolean;
  key_masked?: string | null;
  key_hint?: string | null;
  seed_used?: boolean;
  key_synced_at?: string | null;
  key: string;
}

export interface OVUserCreateRequest {
  username: string;
  password: string;
  tenant_id?: number | null;
  ov_user_id?: string | null;
  role?: "team_admin" | "user";
  seed?: string | null;
}

/** 创建成功信封：HTTP 201，信封 ``status_code`` 字段同为 201（C2 对账表 #17）。 */
export type OVUserCreatedResponse = Envelope<OVUserOut>;

export interface OVUserOut {
  id: number;
  username: string;
  role: string;
  auth_source?: "local" | "ldap";
  is_active: boolean;
  tenant_id?: number | null;
  account_id?: string | null;
  ov_user_id?: string | null;
  ov_role?: string | null;
  has_key?: boolean;
  key_state?: "current" | "pending";
  key_synced_at?: string | null;
  must_change_password?: boolean;
  last_login_at?: string | null;
  created_at?: string | null;
  is_env_admin?: boolean;
}

/** 两段式开通：为无团队 / 无 OV 身份的用户补全团队归属与 OV 身份并签发托管 key。 */
export interface OVUserProvisionRequest {
  tenant_id: number;
  role?: "team_admin" | "user";
  ov_user_id?: string | null;
  seed?: string | null;
}

export interface OVUserResetPasswordRequest {
  new_password: string;
  regenerate_key?: boolean;
  seed?: string | null;
}

export interface OVUserRoleRequest {
  role: "team_admin" | "user";
}

export interface OVUserSyncReport {
  account_id: string;
  ov_user_id: string;
  ov_exists: boolean;
  local_ov_role?: string | null;
  ov_role?: string | null;
  consistent: boolean;
}

/** Observer 七组件聚合：以组件名为键（queue/models/retrieval/system/vikingdb/filesystem/lock）。 */
export interface ObserverAggregateOut {
  components: Record<string, ObserverComponentOut>;
}

/** Observer 单组件分节：原样数据或降级后的错误消息。 */
export interface ObserverComponentOut {
  data?: Record<string, unknown> | null;
  error?: string | null;
}

/** 总览摘要：本地 KPI + OV 分节（分节失败降级 None，错误消息拼进 ``ov_error``）。 */
export interface OverviewSummaryOut {
  tenant_count?: number | null;
  users_total?: number;
  users_active?: number;
  users_disabled?: number;
  ov_summary?: Record<string, unknown> | null;
  ov_health?: Record<string, unknown> | null;
  ov_error?: string | null;
}

export type ResponseSchema_Any_ = Envelope<unknown>;

export type ResponseSchema_AuditLogPageOut_ = Envelope<AuditLogPageOut>;

export type ResponseSchema_CurrentUserOutSchema_ = Envelope<CurrentUserOutSchema>;

export type ResponseSchema_NoneType_ = Envelope<null>;

export type ResponseSchema_OVCredentialView_ = Envelope<OVCredentialView>;

export type ResponseSchema_OVMeOutSchema_ = Envelope<OVMeOutSchema>;

export type ResponseSchema_OVRevealedKey_ = Envelope<OVRevealedKey>;

export type ResponseSchema_OVUserOut_ = Envelope<OVUserOut>;

export type ResponseSchema_OVUserSyncReport_ = Envelope<OVUserSyncReport>;

export type ResponseSchema_ObserverAggregateOut_ = Envelope<ObserverAggregateOut>;

export type ResponseSchema_ObserverComponentOut_ = Envelope<ObserverComponentOut>;

export type ResponseSchema_OverviewSummaryOut_ = Envelope<OverviewSummaryOut>;

export type ResponseSchema_TenantDetailOut_ = Envelope<TenantDetailOut>;

export type ResponseSchema_TenantListItem_ = Envelope<TenantListItem>;

export type ResponseSchema_TenantSyncReport_ = Envelope<TenantSyncReport>;

export type ResponseSchema_list_OVUserOut__ = Envelope<OVUserOut[]>;

export type ResponseSchema_list_TenantListItem__ = Envelope<TenantListItem[]>;

/** 角色信息响应模型 */
export interface RoleOutSchema {
  created_id?: number | null;
  created_by?: CommonSchema | null;
  updated_id?: number | null;
  updated_by?: CommonSchema | null;
  deleted_id?: number | null;
  deleted_by?: CommonSchema | null;
  id?: number | null;
  uuid?: string | null;
  created_time?: string | null;
  updated_time?: string | null;
  is_deleted?: boolean;
  deleted_time?: string | null;
  name: string;
  code: string;
  order?: number | null;
  data_scope?: number | null;
  status?: number;
  description?: string | null;
  menus?: MenuOutSchema[];
  depts?: DeptOutSchema[];
}

export interface SyncUserInfo {
  ov_user_id: string;
  ov_role?: string | null;
  username?: string | null;
}

export interface TenantCreateRequest {
  account_id: string;
  admin_user_id: string;
  admin_username: string;
  admin_password: string;
  display_name?: string | null;
  remark?: string | null;
  seed?: string | null;
}

export interface TenantCreatedOut {
  id: number;
  account_id: string;
  admin_user_id: string;
  team_admin_id: number;
  team_admin_username: string;
  key_provisioned: boolean;
}

/** 创建成功信封：HTTP 201，信封 ``status_code`` 字段同为 201（C2 对账表 #11）。 */
export type TenantCreatedResponse = Envelope<TenantCreatedOut>;

export interface TenantDeleteRequest {
  confirm?: boolean;
}

export interface TenantDetailOut {
  id: number;
  account_id: string;
  display_name?: string | null;
  remark?: string | null;
  admin_user_id: string;
  user_count: number;
  synced_at?: string | null;
  created_at?: string | null;
  ov_account?: Record<string, unknown> | null;
  configuration?: Record<string, unknown> | null;
  settings?: Record<string, unknown> | null;
  ov_error?: string | null;
}

export interface TenantListItem {
  id: number;
  account_id: string;
  display_name?: string | null;
  remark?: string | null;
  admin_user_id: string;
  user_count: number;
  synced_at?: string | null;
  created_at?: string | null;
}

export interface TenantSyncReport {
  account_id: string;
  ov_user_count: number;
  local_user_count: number;
  matched: number;
  missing_local?: SyncUserInfo[];
  extra_local?: SyncUserInfo[];
  synced_at: string;
}

export interface TenantUpdateRequest {
  display_name?: string | null;
  remark?: string | null;
}

// ─────────────────────────── 各操作类型（paths，快照顺序） ───────────────────────────

// ─── GET /healthz（op: healthz_healthz_get） ───
// 裸响应（裸 JSON，不走信封）
export type HealthzGetBody = HealthResponse;

// ─── GET /ov_audit/logs（op: list_audit_logs_controller_ov_audit_logs_get） ───
export interface OvAuditLogsGetParams {
  action?: string | null;
  actor?: string | null;
  start?: string | null;
  end?: string | null;
  page?: number;
  page_size?: number;
}

// 信封响应（200：ResponseSchema[AuditLogPageOut]）：解包 payload + 外层信封
export type OvAuditLogsGetData = AuditLogPageOut;
export type OvAuditLogsGetEnvelope = Envelope<AuditLogPageOut>;

// ─── GET /ov_audit/ov（op: list_ov_audit_logs_controller_ov_audit_ov_get） ───
// 信封响应（200：ResponseSchema[Any]）：解包 payload + 外层信封
export type OvAuditOvGetData = unknown;
export type OvAuditOvGetEnvelope = Envelope<unknown>;

// ─── GET /ov_browse/content/download（op: browse_content_download_ov_browse_content_download_get） ───
export interface OvBrowseContentDownloadGetParams {
  uri: string;
  as_user_id?: number | null;
}

// 裸响应（契约未给载荷形状（StreamResponse 裸二进制流））
export type OvBrowseContentDownloadGetBody = unknown;

// ─── GET /ov_browse/content/read（op: browse_content_read_ov_browse_content_read_get） ───
export interface OvBrowseContentReadGetParams {
  uri: string;
  as_user_id?: number | null;
  offset?: number | null;
  limit?: number | null;
  raw?: boolean;
}

// 信封响应（200：ResponseSchema[Any]）：解包 payload + 外层信封
export type OvBrowseContentReadGetData = unknown;
export type OvBrowseContentReadGetEnvelope = Envelope<unknown>;

// ─── GET /ov_browse/fs/attrs（op: browse_fs_attrs_ov_browse_fs_attrs_get） ───
export interface OvBrowseFsAttrsGetParams {
  uri: string;
  as_user_id?: number | null;
}

// 信封响应（200：ResponseSchema[Any]）：解包 payload + 外层信封
export type OvBrowseFsAttrsGetData = unknown;
export type OvBrowseFsAttrsGetEnvelope = Envelope<unknown>;

// ─── GET /ov_browse/fs/ls（op: browse_fs_ls_ov_browse_fs_ls_get） ───
export interface OvBrowseFsLsGetParams {
  uri: string;
  as_user_id?: number | null;
}

// 信封响应（200：ResponseSchema[Any]）：解包 payload + 外层信封
export type OvBrowseFsLsGetData = unknown;
export type OvBrowseFsLsGetEnvelope = Envelope<unknown>;

// ─── GET /ov_browse/fs/stat（op: browse_fs_stat_ov_browse_fs_stat_get） ───
export interface OvBrowseFsStatGetParams {
  uri: string;
  as_user_id?: number | null;
}

// 信封响应（200：ResponseSchema[Any]）：解包 payload + 外层信封
export type OvBrowseFsStatGetData = unknown;
export type OvBrowseFsStatGetEnvelope = Envelope<unknown>;

// ─── GET /ov_browse/fs/tree（op: browse_fs_tree_ov_browse_fs_tree_get） ───
export interface OvBrowseFsTreeGetParams {
  uri: string;
  as_user_id?: number | null;
  level_limit?: number;
}

// 信封响应（200：ResponseSchema[Any]）：解包 payload + 外层信封
export type OvBrowseFsTreeGetData = unknown;
export type OvBrowseFsTreeGetEnvelope = Envelope<unknown>;

// ─── POST /ov_browse/search/find（op: browse_search_find_ov_browse_search_find_post） ───
export interface OvBrowseSearchFindPostParams {
  as_user_id?: number | null;
}

// 请求体（application/json）
export type OvBrowseSearchFindPostRequest = FindBody;

// 信封响应（200：ResponseSchema[Any]）：解包 payload + 外层信封
export type OvBrowseSearchFindPostData = unknown;
export type OvBrowseSearchFindPostEnvelope = Envelope<unknown>;

// ─── POST /ov_browse/search/glob（op: browse_search_glob_ov_browse_search_glob_post） ───
export interface OvBrowseSearchGlobPostParams {
  as_user_id?: number | null;
}

// 请求体（application/json）
export type OvBrowseSearchGlobPostRequest = GlobBody;

// 信封响应（200：ResponseSchema[Any]）：解包 payload + 外层信封
export type OvBrowseSearchGlobPostData = unknown;
export type OvBrowseSearchGlobPostEnvelope = Envelope<unknown>;

// ─── POST /ov_browse/search/grep（op: browse_search_grep_ov_browse_search_grep_post） ───
export interface OvBrowseSearchGrepPostParams {
  as_user_id?: number | null;
}

// 请求体（application/json）
export type OvBrowseSearchGrepPostRequest = GrepBody;

// 信封响应（200：ResponseSchema[Any]）：解包 payload + 外层信封
export type OvBrowseSearchGrepPostData = unknown;
export type OvBrowseSearchGrepPostEnvelope = Envelope<unknown>;

// ─── GET /ov_browse/sessions（op: browse_sessions_ov_browse_sessions_get） ───
export interface OvBrowseSessionsGetParams {
  as_user_id?: number | null;
}

// 信封响应（200：ResponseSchema[Any]）：解包 payload + 外层信封
export type OvBrowseSessionsGetData = unknown;
export type OvBrowseSessionsGetEnvelope = Envelope<unknown>;

// ─── GET /ov_browse/sessions/{session_id}（op: browse_session_detail_ov_browse_sessions__session_id__get） ───
export interface OvBrowseSessionsSessionIdGetParams {
  as_user_id?: number | null;
}

// 信封响应（200：ResponseSchema[Any]）：解包 payload + 外层信封
export type OvBrowseSessionsSessionIdGetData = unknown;
export type OvBrowseSessionsSessionIdGetEnvelope = Envelope<unknown>;

// ─── GET /ov_browse/sessions/{session_id}/context（op: browse_session_context_ov_browse_sessions__session_id__context_get） ───
export interface OvBrowseSessionsSessionIdContextGetParams {
  as_user_id?: number | null;
}

// 信封响应（200：ResponseSchema[Any]）：解包 payload + 外层信封
export type OvBrowseSessionsSessionIdContextGetData = unknown;
export type OvBrowseSessionsSessionIdContextGetEnvelope = Envelope<unknown>;

// ─── GET /ov_browse/sessions/{session_id}/tool-results（op: browse_session_tool_results_ov_browse_sessions__session_id__tool_results_get） ───
export interface OvBrowseSessionsSessionIdToolResultsGetParams {
  as_user_id?: number | null;
}

// 信封响应（200：ResponseSchema[Any]）：解包 payload + 外层信封
export type OvBrowseSessionsSessionIdToolResultsGetData = unknown;
export type OvBrowseSessionsSessionIdToolResultsGetEnvelope = Envelope<unknown>;

// ─── GET /ov_browse/skills（op: browse_skills_ov_browse_skills_get） ───
export interface OvBrowseSkillsGetParams {
  as_user_id?: number | null;
  node_limit?: number | null;
}

// 信封响应（200：ResponseSchema[Any]）：解包 payload + 外层信封
export type OvBrowseSkillsGetData = unknown;
export type OvBrowseSkillsGetEnvelope = Envelope<unknown>;

// ─── GET /ov_browse/skills/{skill_name}（op: browse_skill_detail_ov_browse_skills__skill_name__get） ───
export interface OvBrowseSkillsSkillNameGetParams {
  as_user_id?: number | null;
  include_content?: boolean;
  include_files?: boolean;
  include_source?: boolean;
  level?: number | null;
}

// 信封响应（200：ResponseSchema[Any]）：解包 payload + 外层信封
export type OvBrowseSkillsSkillNameGetData = unknown;
export type OvBrowseSkillsSkillNameGetEnvelope = Envelope<unknown>;

// ─── GET /ov_credential/（op: get_credentials_controller_ov_credential__get） ───
// 信封响应（200：ResponseSchema[OVCredentialView]）：解包 payload + 外层信封
export type OvCredentialGetData = OVCredentialView;
export type OvCredentialGetEnvelope = Envelope<OVCredentialView>;

// ─── POST /ov_credential/copy（op: copy_key_controller_ov_credential_copy_post） ───
// 信封响应（200：ResponseSchema[OVRevealedKey]）：解包 payload + 外层信封
export type OvCredentialCopyPostData = OVRevealedKey;
export type OvCredentialCopyPostEnvelope = Envelope<OVRevealedKey>;

// ─── POST /ov_credential/regenerate（op: regenerate_own_key_controller_ov_credential_regenerate_post） ───
// 请求体（application/json）
export type OvCredentialRegeneratePostRequest = OVKeyRegenerateRequest;

// 信封响应（200：ResponseSchema[OVRevealedKey]）：解包 payload + 外层信封
export type OvCredentialRegeneratePostData = OVRevealedKey;
export type OvCredentialRegeneratePostEnvelope = Envelope<OVRevealedKey>;

// ─── POST /ov_credential/reveal（op: reveal_key_controller_ov_credential_reveal_post） ───
// 信封响应（200：ResponseSchema[OVRevealedKey]）：解包 payload + 外层信封
export type OvCredentialRevealPostData = OVRevealedKey;
export type OvCredentialRevealPostEnvelope = Envelope<OVRevealedKey>;

// ─── GET /ov_overview/observer（op: get_observer_aggregate_controller_ov_overview_observer_get） ───
// 信封响应（200：ResponseSchema[ObserverAggregateOut]）：解包 payload + 外层信封
export type OvOverviewObserverGetData = ObserverAggregateOut;
export type OvOverviewObserverGetEnvelope = Envelope<ObserverAggregateOut>;

// ─── GET /ov_overview/observer/{component}（op: get_observer_component_controller_ov_overview_observer__component__get） ───
// 信封响应（200：ResponseSchema[ObserverComponentOut]）：解包 payload + 外层信封
export type OvOverviewObserverComponentGetData = ObserverComponentOut;
export type OvOverviewObserverComponentGetEnvelope = Envelope<ObserverComponentOut>;

// ─── GET /ov_overview/summary（op: get_summary_controller_ov_overview_summary_get） ───
// 信封响应（200：ResponseSchema[OverviewSummaryOut]）：解包 payload + 外层信封
export type OvOverviewSummaryGetData = OverviewSummaryOut;
export type OvOverviewSummaryGetEnvelope = Envelope<OverviewSummaryOut>;

// ─── GET /ov_tenant/（op: list_tenants_controller_ov_tenant__get） ───
export interface OvTenantGetParams {
  q?: string | null;
}

// 信封响应（200：ResponseSchema[list[TenantListItem]]）：解包 payload + 外层信封
export type OvTenantGetData = TenantListItem[];
export type OvTenantGetEnvelope = Envelope<TenantListItem[]>;

// ─── POST /ov_tenant/（op: create_tenant_controller_ov_tenant__post） ───
// 请求体（application/json）
export type OvTenantPostRequest = TenantCreateRequest;

// 信封响应（201：TenantCreatedResponse）：解包 payload + 外层信封
export type OvTenantPostData = TenantCreatedOut;
export type OvTenantPostEnvelope = Envelope<TenantCreatedOut>;

// ─── GET /ov_tenant/{tenant_id}（op: get_tenant_controller_ov_tenant__tenant_id__get） ───
// 信封响应（200：ResponseSchema[TenantDetailOut]）：解包 payload + 外层信封
export type OvTenantTenantIdGetData = TenantDetailOut;
export type OvTenantTenantIdGetEnvelope = Envelope<TenantDetailOut>;

// ─── PATCH /ov_tenant/{tenant_id}（op: update_tenant_controller_ov_tenant__tenant_id__patch） ───
// 请求体（application/json）
export type OvTenantTenantIdPatchRequest = TenantUpdateRequest;

// 信封响应（200：ResponseSchema[TenantListItem]）：解包 payload + 外层信封
export type OvTenantTenantIdPatchData = TenantListItem;
export type OvTenantTenantIdPatchEnvelope = Envelope<TenantListItem>;

// ─── DELETE /ov_tenant/{tenant_id}（op: delete_tenant_controller_ov_tenant__tenant_id__delete） ───
// 请求体（application/json）
export type OvTenantTenantIdDeleteRequest = TenantDeleteRequest;

// 信封响应（200：ResponseSchema[NoneType]）：解包 payload + 外层信封
export type OvTenantTenantIdDeleteData = null;
export type OvTenantTenantIdDeleteEnvelope = Envelope<null>;

// ─── POST /ov_tenant/{tenant_id}/sync（op: sync_tenant_controller_ov_tenant__tenant_id__sync_post） ───
// 信封响应（200：ResponseSchema[TenantSyncReport]）：解包 payload + 外层信封
export type OvTenantTenantIdSyncPostData = TenantSyncReport;
export type OvTenantTenantIdSyncPostEnvelope = Envelope<TenantSyncReport>;

// ─── GET /ov_user/（op: list_users_controller_ov_user__get） ───
export interface OvUserGetParams {
  tenant_id?: number | null;
  keyword?: string | null;
}

// 信封响应（200：ResponseSchema[list[OVUserOut]]）：解包 payload + 外层信封
export type OvUserGetData = OVUserOut[];
export type OvUserGetEnvelope = Envelope<OVUserOut[]>;

// ─── POST /ov_user/（op: create_user_controller_ov_user__post） ───
// 请求体（application/json）
export type OvUserPostRequest = OVUserCreateRequest;

// 信封响应（201：OVUserCreatedResponse）：解包 payload + 外层信封
export type OvUserPostData = OVUserOut;
export type OvUserPostEnvelope = Envelope<OVUserOut>;

// ─── POST /ov_user/change-password（op: change_password_controller_ov_user_change_password_post） ───
// 请求体（application/json）
export type OvUserChangePasswordPostRequest = OVChangePasswordRequest;

// 信封响应（200：ResponseSchema[NoneType]）：解包 payload + 外层信封
export type OvUserChangePasswordPostData = null;
export type OvUserChangePasswordPostEnvelope = Envelope<null>;

// ─── GET /ov_user/me（op: me_controller_ov_user_me_get） ───
// 信封响应（200：ResponseSchema[OVMeOutSchema]）：解包 payload + 外层信封
export type OvUserMeGetData = OVMeOutSchema;
export type OvUserMeGetEnvelope = Envelope<OVMeOutSchema>;

// ─── DELETE /ov_user/{user_id}（op: delete_user_controller_ov_user__user_id__delete） ───
// 信封响应（200：ResponseSchema[NoneType]）：解包 payload + 外层信封
export type OvUserUserIdDeleteData = null;
export type OvUserUserIdDeleteEnvelope = Envelope<null>;

// ─── POST /ov_user/{user_id}/disable（op: disable_user_controller_ov_user__user_id__disable_post） ───
// 信封响应（200：ResponseSchema[NoneType]）：解包 payload + 外层信封
export type OvUserUserIdDisablePostData = null;
export type OvUserUserIdDisablePostEnvelope = Envelope<null>;

// ─── POST /ov_user/{user_id}/enable（op: enable_user_controller_ov_user__user_id__enable_post） ───
// 信封响应（200：ResponseSchema[NoneType]）：解包 payload + 外层信封
export type OvUserUserIdEnablePostData = null;
export type OvUserUserIdEnablePostEnvelope = Envelope<null>;

// ─── POST /ov_user/{user_id}/provision（op: provision_user_controller_ov_user__user_id__provision_post） ───
// 请求体（application/json）
export type OvUserUserIdProvisionPostRequest = OVUserProvisionRequest;

// 信封响应（200：ResponseSchema[OVUserOut]）：解包 payload + 外层信封
export type OvUserUserIdProvisionPostData = OVUserOut;
export type OvUserUserIdProvisionPostEnvelope = Envelope<OVUserOut>;

// ─── POST /ov_user/{user_id}/regenerate-key（op: regenerate_key_controller_ov_user__user_id__regenerate_key_post） ───
// 请求体（application/json）
export type OvUserUserIdRegenerateKeyPostRequest = OVKeyRegenerateRequest;

// 信封响应（200：ResponseSchema[OVUserOut]）：解包 payload + 外层信封
export type OvUserUserIdRegenerateKeyPostData = OVUserOut;
export type OvUserUserIdRegenerateKeyPostEnvelope = Envelope<OVUserOut>;

// ─── POST /ov_user/{user_id}/reset-password（op: reset_password_controller_ov_user__user_id__reset_password_post） ───
// 请求体（application/json）
export type OvUserUserIdResetPasswordPostRequest = OVUserResetPasswordRequest;

// 信封响应（200：ResponseSchema[NoneType]）：解包 payload + 外层信封
export type OvUserUserIdResetPasswordPostData = null;
export type OvUserUserIdResetPasswordPostEnvelope = Envelope<null>;

// ─── PATCH /ov_user/{user_id}/role（op: set_role_controller_ov_user__user_id__role_patch） ───
// 请求体（application/json）
export type OvUserUserIdRolePatchRequest = OVUserRoleRequest;

// 信封响应（200：ResponseSchema[OVUserOut]）：解包 payload + 外层信封
export type OvUserUserIdRolePatchData = OVUserOut;
export type OvUserUserIdRolePatchEnvelope = Envelope<OVUserOut>;

// ─── POST /ov_user/{user_id}/sync（op: sync_user_controller_ov_user__user_id__sync_post） ───
// 信封响应（200：ResponseSchema[OVUserSyncReport]）：解包 payload + 外层信封
export type OvUserUserIdSyncPostData = OVUserSyncReport;
export type OvUserUserIdSyncPostEnvelope = Envelope<OVUserSyncReport>;

// ─── POST /system/auth/login（op: login_for_access_token_controller_system_auth_login_post） ───
// 请求体（application/x-www-form-urlencoded（表单字段））
export type SystemAuthLoginPostRequest = Body_login_for_access_token_controller_system_auth_login_post;

// 【手工校正 M18 评审 Minor-1】快照 200 schema 声明为裸 LoginOutSchema，
// 运行期实际返回 ResponseSchema 信封（M18 smoke 断言信封五键 + data.access_token）；
// 根因：后端 response_model 声明滞后于运行期行为，此处按运行期信封形态生成。
export type SystemAuthLoginPostData = LoginOutSchema;
export type SystemAuthLoginPostEnvelope = Envelope<LoginOutSchema>;

// ─── POST /system/auth/logout（op: logout_controller_system_auth_logout_post） ───
// 请求体（application/json）
export type SystemAuthLogoutPostRequest = string;

// 信封响应（200：ResponseSchema[NoneType]）：解包 payload + 外层信封
export type SystemAuthLogoutPostData = null;
export type SystemAuthLogoutPostEnvelope = Envelope<null>;

// ─── GET /system/user/current/info（op: get_current_user_info_controller_system_user_current_info_get） ───
export interface SystemUserCurrentInfoGetParams {
  check_data_scope?: boolean;
}

// 信封响应（200：ResponseSchema[CurrentUserOutSchema]）：解包 payload + 外层信封
export type SystemUserCurrentInfoGetData = CurrentUserOutSchema;
export type SystemUserCurrentInfoGetEnvelope = Envelope<CurrentUserOutSchema>;
