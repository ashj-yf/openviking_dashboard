# FastapiAdmin 迁移权威契约对账表（旧 44 Paths × 49 Operations → FA `/ov_*` + 信封规范）

| 项 | 值 |
| --- | --- |
| 文档路径 | `.superpowers/plans/2026-12-11-fa-contract-mapping.md` |
| 对应任务 | Task M1（P0：基线锚点与契约对账） |
| 现网基线 | 主仓 commit `00420934fabe6ade90dd5ee41f649ccec853c7f8`（tag `pre-fa-migration`）；接口面 **44 paths / 49 operations**（与 `frontend/contract/openapi.json` 及现网 `app.openapi()` 100% 一致） |
| 上游基线 | `upstream/fastapiadmin-v3.4.1/`（FastapiAdmin `v3.4.1`，commit `27569a9`，只读核验） |
| 裁决依据 | 2026-12-12 拍板裁决 D1–D7、C1–C4、A1–A2（见 `.superpowers/plans/2026-12-11-fa-migration.md`） |

---

## 一、核心规范与上游源码核验摘要

### 1.1 路由发现与前缀规则（C1 裁决，核自 `discover.py` & `setting.py`）

- **内置系统/监控模块**：`upstream/fastapiadmin-v3.4.1/backend/app/api/v1/routers.py` 定义 `DOMAIN_CONTROLLERS`，将 `AuthRouter` (`/auth`)、`UserRouter` (`/user`)、`LogRouter` (`/log`) 等挂在 `/system` 前缀下，将 `OnlineRouter` (`/online`)、`HealthRouter` (`/health`) 等挂在 `/monitor` 前缀下。
- **插件自动发现**：`upstream/fastapiadmin-v3.4.1/backend/app/core/discover.py:45-70` 扫描 `app/plugin/module_*/**/controller.py`，截去目录前缀 `module_` 得 `suffix`，创建容器路由 `APIRouter(prefix=f"/{suffix}")` 并自动挂载顶层 `APIRouter` 实例；目录无 `module_` 前缀将被静默忽略。
- **对外 `/api/v1` 前缀**：`upstream/fastapiadmin-v3.4.1/backend/app/config/setting.py:48,409` 设置 `ROOT_PATH: str = "/api/v1"` 并传入 `FastAPI(root_path="/api/v1")`，Nginx（`docker/nginx/nginx.conf:147`）代理 `location /api/v1` 至后端。FastAPI `root_path="/api/v1"` 同时匹配内部路径与 `/api/v1` 前缀路径：`app.openapi()` 中 `paths` 键均为内部路径（离线直接调用 `app.openapi()` 时 `servers` 为 `None`，通过 HTTP 拉取 `GET /openapi.json` 或 `GET /api/v1/openapi.json` 时 FastAPI 自动注入 `servers: [{"url": "/api/v1"}]`；**M18 `contract-check.mjs` 适配须同时留意离线导出与在线拉取差异**）。
- **根路径 `/healthz` 保留（红线 #5）**：挂载在根 FastAPI 实例 `@app.get("/healthz")`，Nginx 显式配置 `location = /healthz { proxy_pass http://backend:8001; }` 透传，不经 `/api/v1`、不套信封。
- **本批次插件目录与前缀约定**：
  - `app/plugin/module_ov_openviking/` → 纯内部 OV 客户端与数据面/管理面封装（无 `controller.py`）
  - `app/plugin/module_ov_tenant/controller.py` → 内部 `/ov_tenant/...`（对外 `/api/v1/ov_tenant/...`）
  - `app/plugin/module_ov_user/controller.py` → 内部 `/ov_user/...`（对外 `/api/v1/ov_user/...`）
  - `app/plugin/module_ov_credential/controller.py` → 内部 `/ov_credential/...`（对外 `/api/v1/ov_credential/...`）
  - `app/plugin/module_ov_audit/controller.py` → 内部 `/ov_audit/...`（对外 `/api/v1/ov_audit/...`）
  - `app/plugin/module_ov_overview/controller.py` → 内部 `/ov_overview/...`（对外 `/api/v1/ov_overview/...`）
  - `app/plugin/module_ov_browse/controller.py` → 内部 `/ov_browse/...`（对外 `/api/v1/ov_browse/...`）
  - `app/plugin/module_ov_ldap/` → **D6 首期不建**，预留远期增量恢复前缀 `/ov_ldap/...`（对外 `/api/v1/ov_ldap/...`）

### 1.2 响应信封与错误映射（C2 裁决，核自 `response.py` & `exceptions.py`）

- **标准成功信封 `ResponseSchema[T]`**（核自 `upstream/fastapiadmin-v3.4.1/backend/app/common/response.py:59-66`）：
  ```json
  {
    "code": 0,
    "msg": "成功",
    "data": "<T | null>",
    "status_code": 200,
    "success": true
  }
  ```
  精确字段：`code: int`（默认 `RET.OK.code = 0`）、`msg: str`（默认 `RET.OK.msg = "成功"`）、`data: T | None`、`status_code: int`（默认 `200`）、`success: bool`（默认 `True`）。由 `SuccessResponse(data=..., msg=..., status_code=...)` 输出。
  > 原现网返回 `204 No Content` 的写接口（注销、改密、删团队、重置密码、启停用户、删用户）迁移至 FA 规范后统一返回 HTTP `200` + `ResponseSchema[None]`（`data: null, success: true`）；创建类接口（`POST /ov_tenant`、`POST /ov_user`）保持 HTTP `201` + `ResponseSchema[T]`（`status_code: 201`）。
- **标准错误信封 `ErrorResponse`**（核自 `response.py:97-118`）：
  ```json
  {
    "code": 1,
    "msg": "<错误说明>",
    "data": null,
    "status_code": 400,
    "success": false
  }
  ```
  - **`OpenVikingError` 专项处理器（M3 必落）**：注册独立 `@app.exception_handler(OpenVikingError)`，返回 `ErrorResponse(msg=exc.message, code=exc.status_code, status_code=exc.status_code, data={"ov_status": exc.status_code})` **修订（DEC-051）**：当 `exc.status_code == 401` 时对外返回 HTTP `502`、`code=502`，`data` 仍为 `{"ov_status": 401}`——FA 前端的 HTTP 拦截器把任何 HTTP 401 当作会话失效，执行「刷新令牌 + 重放请求」且没有重试上限，透传 OV 的 401 会让浏览器无限循环；其余状态码照旧透传。
  - **关键源码陷阱提示（供 M3）**：FA 上游 `custom_exception_handler`（`app/core/exceptions.py:166-181`，第 180 行）在 `ENVIRONMENT == PROD` 时会强制置 `expose_data = None`！因此 `OpenVikingError` **绝不可**降级复用 `CustomException` 抛出，必须走独立 `OpenVikingError` handler，确保生产环境始终透传 `data={"ov_status": exc.status_code}`。
- **信封豁免项（仅 2 处）**：
  1. `GET /healthz`：原样 JSON `{status, db, openviking, version}`，HTTP `200`（`db=true`）或 `503`（`db=false`）。
  2. `GET /api/v1/ov_browse/content/download`：`StreamResponse` 二进制真流式透传（`client.stream()` 不落盘），不经 JSON 序列化；若上游 OV 抛 `OpenVikingError` 或视角校验失败，在流启动前仍走 `ErrorResponse`。

### 1.3 迁移分类图例

| 分类 | 含义 | 落点 |
| --- | --- | --- |
| **`P`** | Plugin 新增/自建插件端点（含 FA 内置接口无法 100% 覆盖契约而建的 OV 域端点） | `app/plugin/module_ov_<域>/controller.py` |
| **`R`** | Reuse 直接复用 FA 内置端点（`app/modules/` 零改动） | `app/modules/system/*` 或 `app/modules/monitor/*` |
| **`N`** | Native 根路径保留端点 | 根 `FastAPI` 实例 `/healthz`（Nginx 透传） |
| **`S`** | Skip 首期跳过（仅限 D6 裁决首期不迁的 4 个 LDAP 端点） | 首期不实现；远期预留 `module_ov_ldap` |

---

## 二、全量 44 Paths × 49 Operations 逐条映射对账表

> **说明**：表中「目标 FA 路径」同时给出 **内部路由路径**（`app.openapi()` 键）与 **对外完整路径**（经 `ROOT_PATH="/api/v1"` + Nginx 暴露）。`OperationLogRoute` 在 FA 中默认拦截 `OPERATION_RECORD_METHOD = ["POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]`（核自 `setting.py:176-183`），凡标 **C3 禁响应体落库** 的 `POST` 端点必须脱离 `OperationLogRoute` 响应体采集（如使用 `APIRoute` 或 `NoResponseBodyOperationLogRoute`）。

| # | 现网 Method + Path | 现网 OperationId / 所属 Router | 分类 | 目标 FA 路径（内部 → 对外） | 响应格式（C2） | 权限点与角色矩阵 | 安全与红线标注（C3/C4/红线 3–5） |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `GET /healthz` | `healthz_healthz_get` (`app/main.py`) | **`N`** | `/healthz` → `/healthz`（根路径保留，不替代内置 `/monitor/health/check`） | **豁免信封**：原样 `{status, db, openviking, version}`（`db=true` 200 / `false` 503） | 公开免鉴权 | 红线 #5：DB `SELECT 1` + OV `/api/v1/debug/health` + OV 根 `/health` 取版本；Nginx 显式透传 `/healthz`；不走 `OperationLogRoute` |
| 2 | `POST /api/v1/auth/login` | `login_api_v1_auth_login_post` (`api/v1/auth.py`) | **`R`** | `POST /system/auth/login` → `POST /api/v1/system/auth/login`（FA `modules/system/auth/controller.py`） | `ResponseSchema[LoginOutSchema]`（Swagger Referer 返裸模型；`data` 含 `access_token`/`refresh_token`/`token_type`/`expires_in`/`user_info`） | 公开免鉴权 | 请求体改 `application/x-www-form-urlencoded`（`CustomOAuth2PasswordRequestForm`）；写 Redis `user_session` + `sys_login_log`；**M3 须扩展 `PwdUtil` 兼容现网 `bcrypt` 存量哈希**；D6 无 `must_bind`/`bind_token`；`OperationLogRoute` 已脱敏 `password`/`access_token`/`refresh_token` |
| 3 | `GET /api/v1/auth/me` | `me_api_v1_auth_me_get` (`api/v1/auth.py`) | **`P`** | `GET /ov_user/me` → `GET /api/v1/ov_user/me`（`module_ov_user`；**并行复用** FA `GET /api/v1/system/user/current/info` 加载菜单/权限树） | `ResponseSchema[OVMeOutSchema]`（聚合 `sys_user` + `ov_user_profile` + `is_env_admin`，仅返 `has_ov_key: bool`） | 登录态（`admin` / `team_admin` / `user`） | **不可纯复用依据**：FA `CurrentUserOutSchema` 不含 `role`/`tenant_id`/`account_id`/`ov_user_id`/`ov_role`/`has_ov_key`/`key_synced_at`/`must_change_password`/`is_env_admin`，且 `app/modules/` 零改动。须入 `must_change_password` 改密门禁白名单；永不返密文/明文 key |
| 4 | `POST /api/v1/auth/change-password` | `change_password_api_v1_auth_change_password_post` (`api/v1/auth.py`) | **`P`** | `POST /ov_user/change-password` → `POST /api/v1/ov_user/change-password`（`module_ov_user`；不以 FA `PUT /system/user/password/change` 替代） | `ResponseSchema[None]`（HTTP 200，原 204） | 登录态（`admin` / `team_admin` / `user`） | **不可纯复用依据**：FA `UserService.change_password` 不清 `ov_user_profile.must_change_password`、无 `is_env_admin` 禁改守卫、不拦新旧相同。须入改密门禁白名单；校验旧密（兼容 bcrypt）、禁新旧同密、禁 `.env` 超管 UI 改密、成功后置 `must_change_password=False`；`OperationLogRoute` 脱敏 `old_password`/`new_password` |
| 5 | `POST /api/v1/auth/logout` | `logout_api_v1_auth_logout_post` (`api/v1/auth.py`) | **`R`** | `POST /system/auth/logout` → `POST /api/v1/system/auth/logout`（FA `modules/system/auth/controller.py`） | `ResponseSchema[None]`（HTTP 200，原 204） | 登录态（`Depends(get_current_user)`，全角色） | 请求体为**裸 JSON 字符串** `"<access_token>"`（`auth/controller.py:85` `payload: Annotated[str, Body()]`，**非** `{"token": "..."}` 对象）；`LoginService.logout()`（`auth/service.py:539-541`）删除 3 个 Redis 键（`access_token:{sid}`、`refresh_token:{sid}`、`user_session:{sid}`，优于现网无状态 JWT）；须入改密门禁白名单；**C3 安全缺口（M3 必补）**：FA 原生 `OperationLogRoute._redact_sensitive()`（`router_class.py:37-41,97`）仅脱敏 `dict` 键而不处理裸字符串，会导致 `/system/auth/logout` 与 `/system/auth/token/refresh` 明文 JWT 以 `{"body": "eyJ..."}` 泄露进 `sys_operation_log.request_payload`，因 `app/modules/` 零改动，M3 须在 `app/core/router_class.py` 对两路径的裸字符串 JWT 请求体做脱敏/禁落明文 |
| 6 | `POST /api/v1/auth/ldap/bind` | `ldap_bind_api_v1_auth_ldap_bind_post` (`api/v1/auth.py`) | **`S`** | **首期跳过**（远期预留 `module_ov_ldap`：`POST /ov_ldap/bind` → `/api/v1/ov_ldap/bind`） | 首期不实现（远期 `ResponseSchema[None]`） | 远期 `bind_token` 专用鉴权 | **D6 裁决首期不迁 LDAP**，仅保留本地认证；C3 已提前在 `_SENSITIVE_KEYS` 预留 `bind_token` |
| 7 | `GET /api/v1/auth/ldap-config` | `get_ldap_config_api_v1_auth_ldap_config_get` (`api/v1/auth.py`) | **`S`** | **首期跳过**（远期预留 `module_ov_ldap`：`GET /ov_ldap/config` → `/api/v1/ov_ldap/config`） | 首期不实现（远期 `ResponseSchema[LdapConfigOut]`） | 原 `admin` only（`ov:ldap:manage` 首期不建） | **D6 裁决首期不迁 LDAP**；老库 `ldap_config` 表归档不迁移 |
| 8 | `PUT /api/v1/auth/ldap-config` | `update_ldap_config_api_v1_auth_ldap_config_put` (`api/v1/auth.py`) | **`S`** | **首期跳过**（远期预留 `module_ov_ldap`：`PUT /ov_ldap/config` → `/api/v1/ov_ldap/config`） | 首期不实现（远期 `ResponseSchema[LdapConfigOut]`） | 原 `admin` only（`ov:ldap:manage` 首期不建） | **D6 裁决首期不迁 LDAP**；C3 已提前在 `_SENSITIVE_KEYS` 预留 `bind_password` |
| 9 | `POST /api/v1/auth/ldap-config/test` | `test_ldap_config_api_v1_auth_ldap_config_test_post` (`api/v1/auth.py`) | **`S`** | **首期跳过**（远期预留 `module_ov_ldap`：`POST /ov_ldap/config/test` → `/api/v1/ov_ldap/config/test`） | 首期不实现（远期 `ResponseSchema[LdapTestResult]`） | 原 `admin` only（`ov:ldap:manage` 首期不建） | **D6 裁决首期不迁 LDAP**；C3 已提前在 `_SENSITIVE_KEYS` 预留 `bind_password` |
| 10 | `GET /api/v1/tenants` | `list_tenants_api_v1_tenants_get` (`api/v1/tenants.py`) | **`P`** | `GET /ov_tenant` → `GET /api/v1/ov_tenant`（`module_ov_tenant`） | `ResponseSchema[list[TenantListItem]]` | `ov:tenant:query`（`admin`） | 支持 `?q=` 模糊筛选；`team_admin`/`user` 403；ORM 继承 `MappedBase` 且落 `model.py`（C4） |
| 11 | `POST /api/v1/tenants` | `create_tenant_api_v1_tenants_post` (`api/v1/tenants.py`) | **`P`** | `POST /ov_tenant` → `POST /api/v1/ov_tenant`（`module_ov_tenant`） | `ResponseSchema[TenantCreatedOut]`（HTTP 201） | `ov:tenant:create`（`admin`） | 同步创建 OV account + 初始 `team_admin`（`sys_user` + `ov_user_profile` + `KeyRecord`，C4 `OV_CRYPTO_SECRET` 加密）；**C3 `_SENSITIVE_KEYS` 必脱敏请求体 `admin_password`**；OV 错误走 `ErrorResponse(data={"ov_status": ...})` |
| 12 | `GET /api/v1/tenants/{tenant_id}` | `get_tenant_api_v1_tenants__tenant_id__get` (`api/v1/tenants.py`) | **`P`** | `GET /ov_tenant/{tenant_id}` → `GET /api/v1/ov_tenant/{tenant_id}`（`module_ov_tenant`） | `ResponseSchema[TenantDetailOut]` | `ov:tenant:query`（`admin`） | 不存在 404；OV account/configuration/settings 分节失败降级 `ov_error` |
| 13 | `PATCH /api/v1/tenants/{tenant_id}` | `update_tenant_api_v1_tenants__tenant_id__patch` (`api/v1/tenants.py`) | **`P`** | `PATCH /ov_tenant/{tenant_id}` → `PATCH /api/v1/ov_tenant/{tenant_id}`（`module_ov_tenant`） | `ResponseSchema[TenantListItem]` | `ov:tenant:update`（`admin`） | 仅更新本地 `display_name`/`remark`；不存在 404；写操作由 `OperationLogRoute` 落 `sys_operation_log` |
| 14 | `DELETE /api/v1/tenants/{tenant_id}` | `delete_tenant_api_v1_tenants__tenant_id__delete` (`api/v1/tenants.py`) | **`P`** | `DELETE /ov_tenant/{tenant_id}` → `DELETE /api/v1/ov_tenant/{tenant_id}`（`module_ov_tenant`） | `ResponseSchema[None]`（HTTP 200，原 204） | `ov:tenant:delete`（`admin`） | 删除守卫：请求体须 `{"confirm": true}`（否则 400）；级联清理 OV account 与本地关联用户/会话 |
| 15 | `POST /api/v1/tenants/{tenant_id}/sync` | `sync_tenant_api_v1_tenants__tenant_id__sync_post` (`api/v1/tenants.py`) | **`P`** | `POST /ov_tenant/{tenant_id}/sync` → `POST /api/v1/ov_tenant/{tenant_id}/sync`（`module_ov_tenant`） | `ResponseSchema[TenantSyncReport]` | `ov:tenant:sync`（`admin`） | 核对 OV 成员与本地 `ov_user_profile` 差异并刷新 `synced_at`；OV 错误映射 `ErrorResponse(data={"ov_status": ...})` |
| 16 | `GET /api/v1/users` | `list_users_api_v1_users_get` (`api/v1/users.py`) | **`P`** | `GET /ov_user` → `GET /api/v1/ov_user`（`module_ov_user`；聚合 `sys_user` + `ov_user_profile`） | `ResponseSchema[list[OVUserOut]]` | `ov:user:query`（`admin` / `team_admin`） | **R3 显式 `tenant_id` 隔离**：`team_admin` 在 CRUD/Service 层强制限定 `ov_user_profile.tenant_id == actor.tenant_id`（禁用 FA `data_scope`）；`admin` 支持 `?tenant_id=&keyword=`；`user` 403；永不返密文/明文 key |
| 17 | `POST /api/v1/users` | `create_user_api_v1_users_post` (`api/v1/users.py`) | **`P`** | `POST /ov_user` → `POST /api/v1/ov_user`（`module_ov_user`） | `ResponseSchema[OVUserOut]`（HTTP 201） | `ov:user:create`（`admin` / `team_admin`） | 支持两段式开通（`admin` 可不选 `tenant_id` 建本地未开通账号；`team_admin` 强制本团队 + `role="user"`）；禁与 `.env` 超管同名；写 `sys_user` + `ov_user_profile` + `KeyRecord`（双库部分唯一索引 A1 + C4 `OV_CRYPTO_SECRET`）；脱敏 `password`；D6 无 LDAP 封锁 |
| 18 | `POST /api/v1/users/{user_id}/provision` | `provision_user_api_v1_users__user_id__provision_post` (`api/v1/users.py`) | **`P`** | `POST /ov_user/{user_id}/provision` → `POST /api/v1/ov_user/{user_id}/provision`（`module_ov_user`） | `ResponseSchema[OVUserOut]` | `ov:user:provision`（`admin`） | **D6 保留说明**：`c4f12af` 已泛化为两段式本地未开通用户的通用开通入口，非 LDAP 专属；为无团队用户补全 `tenant_id`/`ov_user_id`/`ov_role` 并在 OV 签发托管 key（C4 加密 + `KeyRecord`） |
| 19 | `PATCH /api/v1/users/{user_id}/role` | `set_user_role_api_v1_users__user_id__role_patch` (`api/v1/users.py`) | **`P`** | `PATCH /ov_user/{user_id}/role` → `PATCH /api/v1/ov_user/{user_id}/role`（`module_ov_user`） | `ResponseSchema[OVUserOut]` | `ov:user:role`（`admin`） | `is_env_admin` 禁改 403；团队最后一位 `team_admin` 不可降级 409；同步更新 OV 侧角色、`ov_user_profile.ov_role` 与 `sys_user_roles` |
| 20 | `POST /api/v1/users/{user_id}/reset-password` | `reset_user_password_api_v1_users__user_id__reset_password_post` (`api/v1/users.py`) | **`P`** | `POST /ov_user/{user_id}/reset-password` → `POST /api/v1/ov_user/{user_id}/reset-password`（`module_ov_user`） | `ResponseSchema[None]`（HTTP 200，原 204） | `ov:user:reset_password`（`admin` 全权 / `team_admin` 限本团队普通成员） | `is_env_admin` 禁改 403；显式 `tenant_id` 越权 403；重置后置 `must_change_password=True`；支持可选 `regenerate_key` 联动重签（C4）；脱敏 `new_password` |
| 21 | `POST /api/v1/users/{user_id}/disable` | `disable_user_api_v1_users__user_id__disable_post` (`api/v1/users.py`) | **`P`** | `POST /ov_user/{user_id}/disable` → `POST /api/v1/ov_user/{user_id}/disable`（`module_ov_user`） | `ResponseSchema[None]`（HTTP 200，原 204） | `ov:user:status`（`admin` 全权 / `team_admin` 限本团队普通成员） | 禁自操作 400；`is_env_admin` 禁改 403；最后活跃平台 `admin` 不可禁用 409；显式 `tenant_id` 隔离；同步置 `sys_user.status=1` 并踢出 Redis 在线会话 |
| 22 | `POST /api/v1/users/{user_id}/enable` | `enable_user_api_v1_users__user_id__enable_post` (`api/v1/users.py`) | **`P`** | `POST /ov_user/{user_id}/enable` → `POST /api/v1/ov_user/{user_id}/enable`（`module_ov_user`） | `ResponseSchema[None]`（HTTP 200，原 204） | `ov:user:status`（`admin` 全权 / `team_admin` 限本团队普通成员） | `is_env_admin` 禁改 403；显式 `tenant_id` 隔离；同步置 `sys_user.status=0` |
| 23 | `POST /api/v1/users/{user_id}/regenerate-key` | `regenerate_user_key_api_v1_users__user_id__regenerate_key_post` (`api/v1/users.py`) | **`P`** | `POST /ov_user/{user_id}/regenerate-key` → `POST /api/v1/ov_user/{user_id}/regenerate-key`（`module_ov_user`） | `ResponseSchema[OVUserOut]`（不含明文 key） | `ov:user:regenerate_key`（`admin` 全权 / `team_admin` 限本团队普通成员） | `is_env_admin` 禁改 403；显式 `tenant_id` 隔离；调 OV 重签后用 `OV_CRYPTO_SECRET`（C4）加密留存并旋转 `KeyRecord`（双库部分唯一索引 `is_current`） |
| 24 | `DELETE /api/v1/users/{user_id}` | `delete_user_api_v1_users__user_id__delete` (`api/v1/users.py`) | **`P`** | `DELETE /ov_user/{user_id}` → `DELETE /api/v1/ov_user/{user_id}`（`module_ov_user`） | `ResponseSchema[None]`（HTTP 200，原 204） | `ov:user:delete`（`admin` 全权 / `team_admin` 限本团队普通成员） | 禁自删 400；`is_env_admin` 禁删 403；最后 `team_admin`/最后活跃 `admin` 守卫 409；显式 `tenant_id` 隔离；同步删 OV 用户并清理 Redis 在线会话 |
| 25 | `POST /api/v1/users/{user_id}/sync` | `sync_user_api_v1_users__user_id__sync_post` (`api/v1/users.py`) | **`P`** | `POST /ov_user/{user_id}/sync` → `POST /api/v1/ov_user/{user_id}/sync`（`module_ov_user`） | `ResponseSchema[UserSyncReport]` | `ov:user:query`（`admin` 全权 / `team_admin` 限本团队普通成员） | 只读核对 OV 侧用户存在性与角色一致性；`is_env_admin` 拒绝 403；无 OV 身份 409；显式 `tenant_id` 隔离 |
| 26 | `GET /api/v1/credentials` | `get_credentials_api_v1_credentials_get` (`api/v1/credentials.py`) | **`P`** | `GET /ov_credential` → `GET /api/v1/ov_credential`（`module_ov_credential`） | `ResponseSchema[CredentialView]`（仅返打码 `key_masked` 与 `key_hint`，永不含明文 key） | `ov:credential:view`（`team_admin` / `user`；未绑 OV 身份 409） | C4 经 `OV_CRYPTO_SECRET` 解密后打码（`mask_key`）；GET 不触发 `OperationLogRoute` |
| 27 | `POST /api/v1/credentials/reveal` | `reveal_key_api_v1_credentials_reveal_post` (`api/v1/credentials.py`) | **`P`** | `POST /ov_credential/reveal` → `POST /api/v1/ov_credential/reveal`（`module_ov_credential`） | `ResponseSchema[RevealedKeyOut]`（含明文 `key`） | `ov:credential:view`（`team_admin` / `user`；未绑/未托管 409） | **C3 硬红线**：**禁止响应体落 `sys_operation_log`** + `_SENSITIVE_KEYS` 增补 `key`/`ov_user_key`；业务层显式双写 `key.view` 语义审计（detail 不含 key/密文）；C4 `OV_CRYPTO_SECRET` 解密 |
| 28 | `POST /api/v1/credentials/copy` | `copy_key_api_v1_credentials_copy_post` (`api/v1/credentials.py`) | **`P`** | `POST /ov_credential/copy` → `POST /api/v1/ov_credential/copy`（`module_ov_credential`） | `ResponseSchema[RevealedKeyOut]`（含明文 `key`） | `ov:credential:view`（`team_admin` / `user`；未绑/未托管 409） | **C3 硬红线**：**禁止响应体落 `sys_operation_log`** + `_SENSITIVE_KEYS` 增补 `key`/`ov_user_key`；业务层显式双写 `key.copy` 语义审计；C4 `OV_CRYPTO_SECRET` 解密 |
| 29 | `POST /api/v1/credentials/regenerate` | `regenerate_own_key_api_v1_credentials_regenerate_post` (`api/v1/credentials.py`) | **`P`** | `POST /ov_credential/regenerate` → `POST /api/v1/ov_credential/regenerate`（`module_ov_credential`） | `ResponseSchema[RevealedKeyOut]`（含新签明文 `key`） | `ov:credential:view`（`team_admin` / `user`；未绑 OV 身份 409） | **C3 硬红线**：**禁止响应体落 `sys_operation_log`** + `_SENSITIVE_KEYS` 增补 `key`/`ov_user_key`；业务层显式写 `key.regenerate` 语义审计；C4 `OV_CRYPTO_SECRET` 加密并旋转 `KeyRecord`（双库部分唯一索引） |
| 30 | `GET /api/v1/audit-logs` | `list_audit_logs_api_v1_audit_logs_get` (`api/v1/audit.py`) | **`P`** | `GET /ov_audit/logs` → `GET /api/v1/ov_audit/logs`（`module_ov_audit`；**并行复用** FA `GET /api/v1/system/log/operation/list` & `/login/list` 供平台系统日志页） | `ResponseSchema[AuditLogPageOut]`（`{items, total, page, page_size}`） | `ov:audit:query`（`admin` 全量 / `team_admin` 限本团队成员 / `user` 403） | **不可纯复用依据**：FA `OperationLogModel` 缺 `action`/`target_type`/`target_id` 字段且不支持按 `browse.`/`key.`/`tenant.`/`user.`/`auth.` 前缀筛选，且 `OperationLogCRUD` 走 `data_scope` 不可作 `team_admin` 显式 `tenant_id` 隔离；承接 C3 显式双写语义动作（`browse.impersonate`/`key.view`/`key.copy`）与 M19 历史 `audit_logs` 迁移查询 |
| 31 | `GET /api/v1/audit-logs/ov` | `list_ov_audit_logs_api_v1_audit_logs_ov_get` (`api/v1/audit.py`) | **`P`** | `GET /ov_audit/ov` → `GET /api/v1/ov_audit/ov`（`module_ov_audit`） | `ResponseSchema[Any]`（透传 OV `GET /api/v1/console/audit`） | `ov:audit:ov`（`admin`） | FA 内置无 OV 审计透传能力；OV 错误统一走 `ErrorResponse(data={"ov_status": exc.status_code})` |
| 32 | `GET /api/v1/overview/summary` | `get_summary_api_v1_overview_summary_get` (`api/v1/overview.py`) | **`P`** | `GET /ov_overview/summary` → `GET /api/v1/ov_overview/summary`（`module_ov_overview`） | `ResponseSchema[OverviewSummaryOut]` | `ov:overview:summary`（`admin` 全量 / `team_admin` 本团队收窄 / `user` 403） | `team_admin` 时 `tenant_count=null`、跳过 `ov.dashboard_summary()` 网络调用、仅统计本团队用户；OV 分节失败降级 `ov_error` 不拖垮页面 |
| 33 | `GET /api/v1/overview/observer` | `get_observer_aggregate_api_v1_overview_observer_get` (`api/v1/overview.py`) | **`P`** | `GET /ov_overview/observer` → `GET /api/v1/ov_overview/observer`（`module_ov_overview`） | `ResponseSchema[ObserverAggregateOut]` | `ov:overview:observer`（`admin`） | 七组件（`queue`/`models`/`retrieval`/`system`/`vikingdb`/`filesystem`/`lock`）`asyncio.gather` 并发聚合，单组件失败降级不影响其余 |
| 34 | `GET /api/v1/overview/observer/{component}` | `get_observer_component_api_v1_overview_observer__component__get` (`api/v1/overview.py`) | **`P`** | `GET /ov_overview/observer/{component}` → `GET /api/v1/ov_overview/observer/{component}`（`module_ov_overview`） | `ResponseSchema[ObserverComponentOut]` | `ov:overview:observer`（`admin`） | 非法组件名 404；OV 错误走 `ErrorResponse(data={"ov_status": exc.status_code})` |
| 35 | `GET /api/v1/browse/skills` | `browse_skills_api_v1_browse_skills_get` (`api/v1/browse.py`) | **`P`** | `GET /ov_browse/skills` → `GET /api/v1/ov_browse/skills`（`module_ov_browse`） | `ResponseSchema[Any]` | `ov:browse:view`（`admin` / `team_admin` / `user`） | 红线 #4：`?as_user_id=` 代看权限（admin 任意 / team_admin 本团队显式 `tenant_id` / user 仅本人，越权 403；目标无身份/无 key 409），仅代看他人且 OV 成功写 `browse.impersonate`；C4 解密目标用户 key；可选 `node_limit` |
| 36 | `GET /api/v1/browse/skills/{skill_name}` | `browse_skill_detail_api_v1_browse_skills__skill_name__get` (`api/v1/browse.py`) | **`P`** | `GET /ov_browse/skills/{skill_name}` → `GET /api/v1/ov_browse/skills/{skill_name}`（`module_ov_browse`） | `ResponseSchema[Any]` | `ov:browse:view`（`admin` / `team_admin` / `user`） | 红线 #4：`?as_user_id=` 代看 + `browse.impersonate` 审计；参数白名单 `include_content`/`include_files`/`include_source`/`level` |
| 37 | `GET /api/v1/browse/fs/tree` | `browse_fs_tree_api_v1_browse_fs_tree_get` (`api/v1/browse.py`) | **`P`** | `GET /ov_browse/fs/tree` → `GET /api/v1/ov_browse/fs/tree`（`module_ov_browse`） | `ResponseSchema[Any]` | `ov:browse:view`（`admin` / `team_admin` / `user`） | 红线 #3：`uri` 必填且匹配 `^viking://`（否则 422）；`level_limit=2`；红线 #4 代看 + 审计；`0042093` 扁平数组组装嵌套树与 `has_more` 截断提示 |
| 38 | `GET /api/v1/browse/fs/ls` | `browse_fs_ls_api_v1_browse_fs_ls_get` (`api/v1/browse.py`) | **`P`** | `GET /ov_browse/fs/ls` → `GET /api/v1/ov_browse/fs/ls`（`module_ov_browse`） | `ResponseSchema[Any]` | `ov:browse:view`（`admin` / `team_admin` / `user`） | 红线 #3：`uri` 必填 `^viking://`（422）；红线 #4 代看 + `browse.impersonate` 审计 |
| 39 | `GET /api/v1/browse/fs/stat` | `browse_fs_stat_api_v1_browse_fs_stat_get` (`api/v1/browse.py`) | **`P`** | `GET /ov_browse/fs/stat` → `GET /api/v1/ov_browse/fs/stat`（`module_ov_browse`） | `ResponseSchema[Any]` | `ov:browse:view`（`admin` / `team_admin` / `user`） | 红线 #3：`uri` 必填 `^viking://`（422）；红线 #4 代看 + `browse.impersonate` 审计 |
| 40 | `GET /api/v1/browse/fs/attrs` | `browse_fs_attrs_api_v1_browse_fs_attrs_get` (`api/v1/browse.py`) | **`P`** | `GET /ov_browse/fs/attrs` → `GET /api/v1/ov_browse/fs/attrs`（`module_ov_browse`） | `ResponseSchema[Any]` | `ov:browse:view`（`admin` / `team_admin` / `user`） | 红线 #3：`uri` 必填 `^viking://`（422）；红线 #4 代看 + `browse.impersonate` 审计 |
| 41 | `GET /api/v1/browse/content/read` | `browse_content_read_api_v1_browse_content_read_get` (`api/v1/browse.py`) | **`P`** | `GET /ov_browse/content/read` → `GET /api/v1/ov_browse/content/read`（`module_ov_browse`） | `ResponseSchema[Any]`（`0042093` 兼容裸字符串与 `{content}/{text}`） | `ov:browse:view`（`admin` / `team_admin` / `user`） | 红线 #3：`uri` 必填 `^viking://`（422）；**单次序列化响应 > 1MB（`1048576` B）返回 413** `CONTENT_TOO_LARGE`；可选 `offset`/`limit`/`raw`；红线 #4 代看 + 审计 |
| 42 | `GET /api/v1/browse/content/download` | `browse_content_download_api_v1_browse_content_download_get` (`api/v1/browse.py`) | **`P`** | `GET /ov_browse/content/download` → `GET /api/v1/ov_browse/content/download`（`module_ov_browse`） | **豁免信封**：`StreamResponse` 二进制真流式（不经 JSON 序列化；错误仍走 `ErrorResponse`） | `ov:browse:view`（`admin` / `team_admin` / `user`） | 红线 #3：`uri` 必填 `^viking://`（422）；**M10 升级 `client.stream()` 真流式不落盘**；`Content-Disposition: attachment; filename*=UTF-8''...`；红线 #4 代看成功写 `browse.impersonate` |
| 43 | `GET /api/v1/browse/sessions` | `browse_sessions_api_v1_browse_sessions_get` (`api/v1/browse.py`) | **`P`** | `GET /ov_browse/sessions` → `GET /api/v1/ov_browse/sessions`（`module_ov_browse`） | `ResponseSchema[Any]` | `ov:browse:view`（`admin` / `team_admin` / `user`） | 红线 #4 代看 + 审计；`0042093` 真机契约（`session_id`/`uri`/`mod_time`） |
| 44 | `GET /api/v1/browse/sessions/{session_id}` | `browse_session_detail_api_v1_browse_sessions__session_id__get` (`api/v1/browse.py`) | **`P`** | `GET /ov_browse/sessions/{session_id}` → `GET /api/v1/ov_browse/sessions/{session_id}`（`module_ov_browse`） | `ResponseSchema[Any]` | `ov:browse:view`（`admin` / `team_admin` / `user`） | 红线 #4 代看 + 审计；`0042093` 真机契约 |
| 45 | `GET /api/v1/browse/sessions/{session_id}/context` | `browse_session_context_api_v1_browse_sessions__session_id__context_get` (`api/v1/browse.py`) | **`P`** | `GET /ov_browse/sessions/{session_id}/context` → `GET /api/v1/ov_browse/sessions/{session_id}/context`（`module_ov_browse`） | `ResponseSchema[Any]` | `ov:browse:view`（`admin` / `team_admin` / `user`） | 红线 #4 代看 + 审计；`0042093` `context.messages[].parts[].text` |
| 46 | `GET /api/v1/browse/sessions/{session_id}/tool-results` | `browse_session_tool_results_api_v1_browse_sessions__session_id__tool_results_get` (`api/v1/browse.py`) | **`P`** | `GET /ov_browse/sessions/{session_id}/tool-results` → `GET /api/v1/ov_browse/sessions/{session_id}/tool-results`（`module_ov_browse`） | `ResponseSchema[Any]` | `ov:browse:view`（`admin` / `team_admin` / `user`） | 红线 #4 代看 + 审计；`0042093` 解 `{tool_results}` 包装 |
| 47 | `POST /api/v1/browse/search/find` | `browse_search_find_api_v1_browse_search_find_post` (`api/v1/browse.py`) | **`P`** | `POST /ov_browse/search/find` → `POST /api/v1/ov_browse/search/find`（`module_ov_browse`） | `ResponseSchema[Any]` | `ov:browse:view`（`admin` / `team_admin` / `user`） | 红线 #3：`FindBody` 强制 `extra="forbid"`（未知字段 422；白名单 `query`/`limit`/`score_threshold`/`filter`/`tags`/`level`/`read_content`）；**C3 硬红线：禁响应体落 `sys_operation_log`**；红线 #4 代看 + 审计 |
| 48 | `POST /api/v1/browse/search/grep` | `browse_search_grep_api_v1_browse_search_grep_post` (`api/v1/browse.py`) | **`P`** | `POST /ov_browse/search/grep` → `POST /api/v1/ov_browse/search/grep`（`module_ov_browse`） | `ResponseSchema[Any]` | `ov:browse:view`（`admin` / `team_admin` / `user`） | 红线 #3：`GrepBody` 强制 `extra="forbid"` + `uri` 匹配 `^viking://`（422；白名单 `pattern`/`uri`/`exclude_uri`/`case_insensitive`/`node_limit`/`level_limit`/`tags`/`include_tags`/`before_context`/`after_context`）；**C3 硬红线：禁响应体落 `sys_operation_log`**；红线 #4 代看 + 审计 |
| 49 | `POST /api/v1/browse/search/glob` | `browse_search_glob_api_v1_browse_search_glob_post` (`api/v1/browse.py`) | **`P`** | `POST /ov_browse/search/glob` → `POST /api/v1/ov_browse/search/glob`（`module_ov_browse`） | `ResponseSchema[Any]` | `ov:browse:view`（`admin` / `team_admin` / `user`） | 红线 #3：`GlobBody` 强制 `extra="forbid"` + `uri` 匹配 `^viking://`（422；白名单 `pattern`/`uri`/`node_limit`/`extra_fields`/`tags`/`include_tags`）；**C3 硬红线：禁响应体落 `sys_operation_log`**；红线 #4 代看 + 审计 |

---

## 三、汇总与总计校验

### 3.1 数量精确对账（零遗漏、零重复）

| 分类 | 含义 | 现网 Paths 数 | 现网 Operations 数 | 明细说明 |
| --- | --- | ---: | ---: | --- |
| **`P`** | Plugin 自建插件端点 | **38** | **42** | `module_ov_user`(11 paths / 12 ops，含 `/me` 与 `/change-password`)、`module_ov_tenant`(3 / 6)、`module_ov_credential`(4 / 4)、`module_ov_audit`(2 / 2)、`module_ov_overview`(3 / 3)、`module_ov_browse`(15 / 15) |
| **`R`** | Reuse 复用 FA 内置端点 | **2** | **2** | `POST /system/auth/login`、`POST /system/auth/logout`（另并行复用 `/system/user/current/info`、`/system/log/*` 及 6 个系统管理模块） |
| **`N`** | Native 根路径保留 | **1** | **1** | `GET /healthz`（根路径无信封，Nginx 透传） |
| **`S`** | Skip 首期跳过（D6 LDAP） | **3** | **4** | `POST /auth/ldap/bind`、`GET /auth/ldap-config`、`PUT /auth/ldap-config`、`POST /auth/ldap-config/test`（远期恢复插件 `module_ov_ldap`） |
| **合计** | **现网全量基线** | **44** | **49** | **38 + 2 + 1 + 3 = 44 paths**；**42 + 2 + 1 + 4 = 49 operations**（有效首期迁移 **41 paths / 45 operations**） |

> 注：现网共 4 个 path 承载多方法——`/api/v1/auth/ldap-config`（GET/PUT，2 ops）、`/api/v1/tenants`（GET/POST，2 ops）、`/api/v1/tenants/{tenant_id}`（GET/PATCH/DELETE，3 ops）、`/api/v1/users`（GET/POST，2 ops），合计多出 `1 + 1 + 2 + 1 = 5` 个 operations，故 `44 + 5 = 49`。

### 3.2 `ov:*` 权限点汇总（共 19 个，首期不含 LDAP，供 M9 直接建种子）

| # | 权限点标识 | 归属插件 | `admin` | `team_admin` | `user` | 覆盖端点与隔离说明 |
| --- | --- | --- | :---: | :---: | :---: | --- |
| 1 | `ov:tenant:query` | `module_ov_tenant` | 允许 | 禁止 | 禁止 | `GET /ov_tenant`、`GET /ov_tenant/{tenant_id}` |
| 2 | `ov:tenant:create` | `module_ov_tenant` | 允许 | 禁止 | 禁止 | `POST /ov_tenant` |
| 3 | `ov:tenant:update` | `module_ov_tenant` | 允许 | 禁止 | 禁止 | `PATCH /ov_tenant/{tenant_id}` |
| 4 | `ov:tenant:delete` | `module_ov_tenant` | 允许 | 禁止 | 禁止 | `DELETE /ov_tenant/{tenant_id}` |
| 5 | `ov:tenant:sync` | `module_ov_tenant` | 允许 | 禁止 | 禁止 | `POST /ov_tenant/{tenant_id}/sync` |
| 6 | `ov:user:query` | `module_ov_user` | 允许 | 允许（本团队） | 禁止 | `GET /ov_user`、`POST /ov_user/{user_id}/sync`（显式 `tenant_id`） |
| 7 | `ov:user:create` | `module_ov_user` | 允许 | 允许（本团队普通成员） | 禁止 | `POST /ov_user` |
| 8 | `ov:user:provision` | `module_ov_user` | 允许 | 禁止 | 禁止 | `POST /ov_user/{user_id}/provision` |
| 9 | `ov:user:role` | `module_ov_user` | 允许 | 禁止 | 禁止 | `PATCH /ov_user/{user_id}/role` |
| 10 | `ov:user:reset_password` | `module_ov_user` | 允许 | 允许（本团队普通成员） | 禁止 | `POST /ov_user/{user_id}/reset-password` |
| 11 | `ov:user:status` | `module_ov_user` | 允许 | 允许（本团队普通成员） | 禁止 | `POST /ov_user/{user_id}/disable`、`/enable` |
| 12 | `ov:user:regenerate_key` | `module_ov_user` | 允许 | 允许（本团队普通成员） | 禁止 | `POST /ov_user/{user_id}/regenerate-key` |
| 13 | `ov:user:delete` | `module_ov_user` | 允许 | 允许（本团队普通成员） | 禁止 | `DELETE /ov_user/{user_id}` |
| 14 | `ov:credential:view` | `module_ov_credential` | 超管放行（超管按 `is_superuser` 放行，未绑 OV 409） | 允许 | 允许 | `GET /ov_credential`、`POST /reveal`、`/copy`、`/regenerate` |
| 15 | `ov:audit:query` | `module_ov_audit` | 允许 | 允许（本团队） | 禁止 | `GET /ov_audit/logs`（显式 `tenant_id`） |
| 16 | `ov:audit:ov` | `module_ov_audit` | 允许 | 禁止 | 禁止 | `GET /ov_audit/ov` |
| 17 | `ov:overview:summary` | `module_ov_overview` | 允许 | 允许（本团队收窄） | 禁止 | `GET /ov_overview/summary` |
| 18 | `ov:overview:observer` | `module_ov_overview` | 允许 | 禁止 | 禁止 | `GET /ov_overview/observer`、`/observer/{component}` |
| 19 | `ov:browse:view` | `module_ov_browse` | 允许（任意代看） | 允许（本团队代看） | 允许（仅本人） | 全部 15 条 `/ov_browse/*` 端点 |

> 自助接口 `GET /ov_user/me`、`POST /ov_user/change-password`、`POST /system/auth/logout` 及 `GET /system/user/current/info` 仅需登录态（`get_current_user`），且全部纳入 `must_change_password` 初始改密门禁白名单。远期 D6 恢复 `module_ov_ldap` 时再增补第 20 个权限点 `ov:ldap:manage`。

---

## 四、FA 内置复用清单与 M3 关键技术核验结论

### 4.1 FA 内置可复用页面与后端接口清单（供 M12 直接复用，均经 `upstream/fastapiadmin-v3.4.1/` 源码核实）

| 复用页（D7 保留 6 个系统页） | 前端视图源码路径（`upstream/.../frontend/web/src/views/`） | 后端核心路由（对外 `/api/v1/...`） | FA 内置权限点 | 备注 / 裁剪要点 |
| --- | --- | --- | --- | --- |
| **认证与壳子** | 登录页 / 改密页（M12 重做壳，不含 LDAP 弹窗） | `POST /api/v1/system/auth/login`、`POST /api/v1/system/auth/token/refresh`、`POST /api/v1/system/auth/logout`、`GET /api/v1/system/auth/captcha/get`、`POST /api/v1/system/auth/captcha/slider/complete`、`GET /api/v1/system/user/current/info` | 登录态 / 公开 | OAuth 第三方登录与微信小程序端点（`wx-*`）前端不暴露；改密与 OV 身份走 `module_ov_user` |
| **系统用户** | `module_system/user/index.vue` | `GET /api/v1/system/user/list`、`GET /detail/{id}`、`POST /create`、`PUT /update/{id}`、`DELETE /delete`、`PATCH /status/batch`、`PUT /password/reset/{id}`、`POST /export` | `module_system:user:{query,detail,create,update,delete,patch,export}` | 仅平台 `admin` 可见；OV 团队用户与 key 管理走自建「OV 用户」页（`/ov_user`） |
| **角色管理** | `module_system/role/index.vue` | `GET /api/v1/system/role/list`、`GET /detail/{id}`、`POST /create`、`PUT /update/{id}`、`DELETE /delete`、`PATCH /status/batch`、`PUT /permission`、`GET /options` | `module_system:role:{query,detail,create,update,delete,patch,permission,export}` | 仅平台 `admin`；承载三档种子角色与 19 个 `ov:*` 权限点授权 |
| **菜单管理** | `module_system/menu/index.vue` | `GET /api/v1/system/menu/tree`、`GET /detail/{id}`、`POST /create`、`PUT /update/{id}`、`DELETE /delete`、`PATCH /status/batch` | `module_system:menu:{query,detail,create,update,delete,patch}` | 仅平台 `admin`；M12 裁剪掉 `ai`/`generator`/`ops`/`task`/`demo`/`dept`/`position`/`notice`/`ticket`/`version` 无关菜单 |
| **字典管理** | `module_system/dict/index.vue` | `GET /api/v1/system/dict/type/list`、`POST /type/create`、`PUT /type/update/{id}`、`DELETE /type/delete`、`GET /data/list`、`GET /data/info/{dict_type}` 等 | `module_system:dict_type:*`、`module_system:dict_data:*` | 仅平台 `admin`；注意 R6 字典缓存无 TTL（M20 加 Redis keyspace 监控兜底） |
| **在线用户** | `module_monitor/online/index.vue` | `GET /api/v1/monitor/online/list`、`GET /current`、`DELETE /delete`、`DELETE /clear`、`GET /stats` | `module_monitor:online:{query,delete}`、`module_monitor:dashboard:query` | 仅平台 `admin`；基于 Redis `user_session` 强制下线 |
| **操作日志 / 登录日志** | `module_system/log/index.vue` | `GET /api/v1/system/log/operation/list`、`GET /operation/detail/{id}`、`DELETE /operation/delete`、`POST /operation/export`、`GET /api/v1/system/log/login/list`、`GET /login/detail/{id}`、`DELETE /login/delete` | `module_system:log:{query,detail,delete,export}`、`module_system:login_log:{query,delete}` | 供 `admin` 查平台 HTTP 操作与登录日志；`team_admin` 团队审计与 OV 语义/透传审计走 `module_ov_audit` |

> **明确不引入/裁剪的上游模块**（M2/M12 执行）：`modules/ai/`、`modules/generator/`、`modules/ops/`、`modules/task/`、`plugin/module_example/`、`frontend/app/`（UniApp）、前端 `views/fastlink/*` 与无关演示视图。

### 4.2 现网 `/auth/me`、`/auth/change-password`、`audit` 与 FA 内置接口差异汇总

| 现网接口 | FA 对应内置接口 | 经源码核验的契约缺口 | 最终决策 |
| --- | --- | --- | --- |
| `GET /api/v1/auth/me` | `GET /api/v1/system/user/current/info` | `CurrentUserOutSchema`（`app/modules/system/user/schema.py:240-250`）缺少 `role`/`tenant_id`/`account_id`/`ov_user_id`/`ov_role`/`has_ov_key`/`key_synced_at`/`must_change_password`/`is_env_admin`；且 `app/modules/` 零改动 | **双轨协同**：`GET /api/v1/system/user/current/info` 供 FA 壳子加载菜单/权限；新增 `GET /api/v1/ov_user/me`（`P`）返回完整 OV 上下文 |
| `POST /api/v1/auth/change-password` | `PUT /api/v1/system/user/password/change` | `UserService.change_password`（`app/modules/system/user/service.py:281-292`）不清 `ov_user_profile.must_change_password`、无 `.env` 超管禁改守卫、不拦新旧相同 | 新增 `POST /api/v1/ov_user/change-password`（`P`），统一承接改密与初始密码门禁解除，前端改密页只调此端点 |
| `GET /api/v1/audit-logs` & `/audit-logs/ov` | `GET /api/v1/system/log/operation/list` | `OperationLogModel` 无 `action`/`target_type`/`target_id`、`OperationLogQueryParam` 无 `action` 前缀过滤、`OperationLogCRUD` 走 `data_scope` 不可按 `tenant_id` 隔离 `team_admin`、无 OV `/console/audit` 透传 | 新增 `module_ov_audit`（`GET /api/v1/ov_audit/logs` 与 `/ov_audit/ov`，`P`）承接业务语义审计与 OV 审计；平台系统操作/登录日志页并行复用 `system/log/*` |

### 4.3 密码哈希算法与存量密文兼容核验结论（供 M3 & M19 直接使用）

1. **密码哈希算法不兼容（高危必改项，核自两仓真实源码）**：
   - **现网实现**（`backend/app/core/security.py:12-23`）：使用 **`bcrypt`**（`bcrypt.hashpw(plain.encode(), bcrypt.gensalt())`），库中哈希形态为 `$2b$12$<53-char>`（4 段 `$` 分隔）。
   - **FA v3.4.1 实现**（`upstream/fastapiadmin-v3.4.1/backend/app/utils/password_util.py:12-62`）：使用标准库 **`pbkdf2-sha256`**（600,000 次迭代，16 字节盐），形态为 `$pbkdf2-sha256$600000$<salt_b64>$<dk_b64>`（5 段 `$` 分隔）。
   - **直接后果**：FA `LoginService.authenticate_user`（`modules/system/auth/service.py:225`）与 `UserService.change_password` 均调用 `PwdUtil.averify_password()`；该函数按 `split("$")` 强拆 5 段并校验 `label == "pbkdf2-sha256"`，**碰到现网 M19 迁移入 `sys_user.password` 的 `bcrypt` 哈希会直接抛 `ValueError` 并返回 `False`，导致所有存量用户无法登录！**
   - **M3 落地要求（必做）**：
     - 在 `app/utils/password_util.py`（位于 `app/utils/`，不违反 `app/modules/` 零改动红线；M2 `pyproject.toml` 已保留 `bcrypt>=4.2`）的 `PwdUtil.verify_password()` 中增加 `bcrypt` 兼容分支：当 `password_hash.startswith(("$2a$", "$2b$", "$2y$"))` 时调用 `bcrypt.checkpw(plain_password.encode(), password_hash.encode())`；
     - 可选增强：登录验密通过后若命中 bcrypt 分支，可于 `module_ov_user` 改密或登录桥接处透明升级为 `$pbkdf2-sha256$` 哈希（或在 M3 单测锁定双格式验密均通过）；
     - **口令复杂度差异提示**：FA `PwdUtil.check_password_strength()`（`password_util.py:74-87`）要求至少覆盖「字母 / 数字 / 符号」两类，而现网 `ChangePasswordRequest` 仅约束 `min_length=8, max_length=128`。M3 须明确 `module_ov_user` 改密/建用户口令校验规则，避免现网存量 8 位纯字母/纯数字旧密码无法通过 `old_password` 校验（FA `UserChangePasswordSchema.validate_old_password` 已设 `check_strength=False`，插件侧须沿用此策略）。
2. **存量 OV 用户密钥加密隔离（C4 裁决，核自 `backend/app/core/crypto.py` & `upstream/.../app/utils/crypto_util.py`）**：
   - **现网实现**（`backend/app/core/crypto.py:16-22`）：Fernet 密钥由现网 `SECRET_KEY` 经 `urlsafe_b64encode(hashlib.sha256(secret_key.encode()).digest())` 派生。
   - **FA `CryptoUtil` 陷阱**（`upstream/.../app/utils/crypto_util.py:34-54`）：若配置了 `DATA_ENCRYPTION_KEY`，`CryptoUtil._key_ring()` 仅对 `DATA_ENCRYPTION_KEY` 走 HKDF-SHA256（info=`b"fastapiadmin:data-encryption:v1"`），其 `_legacy_key()`（直接 SHA-256）**仅作用于 FA `SECRET_KEY` 而不作用于 `DATA_ENCRYPTION_KEY`**！若运维把现网原 `SECRET_KEY` 错填入 FA `DATA_ENCRYPTION_KEY`，存量 `ov_user_key_encrypted` 将 100% 不可解。
   - **M3 / M19 落地要求**：新增独立配置 `OV_CRYPTO_SECRET` 承接现网原 `SECRET_KEY`，`module_ov_*` 密钥加解密封装严格使用 `SHA-256(OV_CRYPTO_SECRET)` 派生 Fernet，与 FA JWT `SECRET_KEY` 和 `DATA_ENCRYPTION_KEY` 彻底解耦，确保 M19 零重加密全量可解。
3. **C3 操作日志脱敏与禁落库（核自 `upstream/.../app/core/router_class.py:15-41,94-116`）**：
   - 上游 `OperationLogRoute._SENSITIVE_KEYS` 现有 15 键（`password`/`passwd`/`old_password`/`new_password`/`confirm_password`/`captcha_key`/`token`/`access_token`/`refresh_token`/`api_key`/`apikey`/`secret`/`client_secret`/`secret_key`/`authorization`），**缺失 5 个关键 OV/LDAP 键**；M3 必须补齐：`key`、`ov_user_key`、`bind_password`、`admin_password`、`bind_token`。
   - **裸字符串 JWT 请求体泄露缺口（M3 必补）**：FA 内置 `POST /system/auth/logout`（`auth/controller.py:85`）与 `POST /system/auth/token/refresh`（`auth/controller.py:57`）均接收裸 JSON 字符串 `payload: Annotated[str, Body()]`（如 `"eyJ..."`），而 `OperationLogRoute._redact_sensitive()`（`router_class.py:37-41,97`）仅对 `dict` 键做脱敏、对顶层裸字符串原样放行，导致明文 JWT 以 `{"body": "eyJ..."}` 落入 `sys_operation_log.request_payload`。因 `app/modules/` 零改动，M3 必须在 `app/core/router_class.py` 中对 `/system/auth/logout` 与 `/system/auth/token/refresh`（或顶层裸字符串令牌请求体）强制脱敏/屏蔽 `request_payload`。
   - 对 6 个高敏 `POST` 端点（`ov_credential/reveal`、`ov_credential/copy`、`ov_credential/regenerate`、`ov_browse/search/find`、`ov_browse/search/grep`、`ov_browse/search/glob`）禁用响应体写入 `sys_operation_log.response_json`。
