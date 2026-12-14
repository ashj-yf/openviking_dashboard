# Task M9 报告：权限点挂载、三角色矩阵与 `module_ov_audit`

- 日期：2026-12-12
- 执行者：M9 实现 agent（worktree `agent-a1f4736182f206745`，HEAD 起点对齐 `ad0b5be`）
- 简报：`task-M9-brief.md`（对账表 3.2 / DEC-036 / DEC-037 / DEC-038 / DEC-044 / DEC-044a 已逐条核对）

## 1. 交付清单

| 项 | 文件 | 说明 |
| --- | --- | --- |
| M9.0 种子清理 | `backend/sql/sys_menu.json` | 裁到保留集：系统管理（菜单/字典/参数/角色/用户/日志）+ 监控管理（在线用户），55 个种子节点；52 个权限点全部属于保留页；无 `module_ai:`/`module_generator:`/`module_ops:`/`module_task:` 前缀权限点，无指向已裁模块的 `component_path` |
| M9.0 种子清理 | `backend/sql/sys_param.json` | 13 个 `config_value` 按简报表格改写（logo/favicon/login_bg 站内路径、版权、备案号与四个外链置空、sys_name/login_title/login_subtitle/version）；`demo_enable`/`ip_*`/`ip_location_enable` 未动；`keep_record` 的 description 一并去 ICP 字样（见关切 5） |
| M9.0 种子清理 | `backend/sql/sys_user.json` | 三个种子用户 avatar → `/api/v1/static/image/avatar.png`，其余字段不动 |
| M9.0 种子清理 | `backend/sql/sys_version.json` | 置空 `[]`——代码与测试不依赖种子行（`test_integration_version_pg.py` 自建自清；`InitializeData` 对空数据跳过导入） |
| M9.1 注册表 | `backend/app/plugin/ov_rbac.py`（新） | 常量与对账函数：`OVUserRole`、`RoleSpec`/`ov_roles_specs()`、`OvMenuRow`/`MENU_REGISTRY`（23 行）、`ALL_PERMISSIONS`（19）、`OV_TEAM_ADMIN_ALLOWED`/`OV_USER_ALLOWED`、`ENDPOINT_PERMISSION_MATRIX`（42 操作）、`OVRbacSyncReport`、`sync_ov_rbac(db)`。不 import `app.modules.*` 模型为模块级依赖（函数内延迟导入） |
| M9.2 启动对账 | `backend/app/scripts/ov_bootstrap.py` | 新增 `sync_ov_rbac_on_startup()`（自带事务，`sync_env_admin()` 之后调用）；`backend/app/__init__.py` lifespan 在 `await sync_env_admin()` 之后接 `await sync_ov_rbac_on_startup()` |
| M9.3 审计端点 | `backend/app/plugin/module_ov_audit/schema.py`（新）、`service.py`（加查询）、`controller.py`（新） | `GET /ov_audit/logs`（#30）与 `GET /ov_audit/ov`（#31）；`parse_detail` / `list_logs` 移植现网口径；路由类沿用 `OperationLogRoute`（GET 不落操作日志） |
| M9.4 测试 | `backend/tests/ov_rbac/`（新包，40 例） | `conftest.py`（每模块独立 app+库、种子自举、真实登录、OV 测试传输层缝）+ registry / seeds / sync / endpoint_matrix / gate_sweeps 五个测试文件 |
| M9.4 测试 | `backend/tests/ov_audit/`（新包，15 例） | #30 分页/筛选/字面匹配/时区/排序/范围/detail 三形态/422，#31 成功透传/503 信封/403，GET 不进操作日志 |
| 基线测试修订 | `backend/tests/test_menu_permissions.py` | 原「详情权限存在」「ops 按钮存在」断言的是 DEC-044 裁剪掉的种子行（`module_monitor:cache:detail`、13 个 `module_ops:*`），随裁剪同步修订为反向断言 |
| 基线测试补丁 | `backend/tests/test_app_lifespan_unit.py`、`backend/tests/ov_domain/test_ov_dep.py` | lifespan 单元测试补 `patch("app.scripts.ov_bootstrap.sync_ov_rbac_on_startup")`（这两个测试 mock 了全部启动依赖、测试库未必已建表，新启动步骤必须同样 mock） |

提交（Conventional Commits，按逻辑单元）：

1. `8f14a45` feat(backend): M9.0 种子裁剪到保留集
2. `fa50e7e` feat(backend): M9.1/M9.2 权限与菜单注册表 + 启动对账
3. `bbd8aa8` feat(backend): M9.3 module_ov_audit 两端点
4. `d3b7967` test(backend): M9.4 三角色 HTTP 权限矩阵与横切守护扫描

## 2. 19 权限点 × 三角色矩阵核对表

平台管理员（`admin`）不设角色行，靠 `sys_user.is_superuser` 直通（`LoginService._collect_permissions` 返回空集、`AuthPermission` 放行）。矩阵转写自对账表 3.2，测试以硬编码对照锁定（`test_m9_registry.py::test_role_matrix_matches_contract_32`）：

| # | 权限点 | admin | `ov_team_admin` | `ov_user` | 播种落点（行数） |
| --- | --- | :---: | :---: | :---: | --- |
| 1 | `ov:tenant:query` | 允许 | 禁止 | 禁止 | `/tenants` 页面行 |
| 2 | `ov:tenant:create` | 允许 | 禁止 | 禁止 | 按钮（/tenants） |
| 3 | `ov:tenant:update` | 允许 | 禁止 | 禁止 | 按钮（/tenants） |
| 4 | `ov:tenant:delete` | 允许 | 禁止 | 禁止 | 按钮（/tenants） |
| 5 | `ov:tenant:sync` | 允许 | 禁止 | 禁止 | 按钮（/tenants） |
| 6 | `ov:user:query` | 允许 | 允许（本团队） | 禁止 | `/users` 页面行 |
| 7 | `ov:user:create` | 允许 | 允许（本团队普通成员） | 禁止 | 按钮（/users） |
| 8 | `ov:user:provision` | 允许 | 禁止 | 禁止 | 按钮（/users） |
| 9 | `ov:user:role` | 允许 | **禁止（M6 评审转交，admin 专属）** | 禁止 | 按钮（/users） |
| 10 | `ov:user:reset_password` | 允许 | 允许（本团队普通成员） | 禁止 | 按钮（/users） |
| 11 | `ov:user:status` | 允许 | 允许（本团队普通成员） | 禁止 | 按钮（/users） |
| 12 | `ov:user:regenerate_key` | 允许 | 允许（本团队普通成员） | 禁止 | 按钮（/users） |
| 13 | `ov:user:delete` | 允许 | 允许（本团队普通成员） | 禁止 | 按钮（/users） |
| 14 | `ov:credential:view` | 允许（超管直通，未绑 OV 409） | 允许 | 允许 | `/credentials` 页面行 |
| 15 | `ov:audit:query` | 允许 | 允许（本团队，DEC-038） | 禁止 | `/audit-logs` 页面行 |
| 16 | `ov:audit:ov` | 允许 | 禁止 | 禁止 | 按钮（/audit-logs） |
| 17 | `ov:overview:summary` | 允许 | 允许（本团队收窄） | 禁止 | `/overview` 页面行（M10 交付端点） |
| 18 | `ov:overview:observer` | 允许 | 禁止 | 禁止 | 按钮（/overview，M10 交付端点） |
| 19 | `ov:browse:view` | 允许 | 允许 | 允许 | `/browse/{skills,search,resources,sessions}` 四个页面行（M11 交付端点） |

授权行实测（`test_sync_first_run_counts_and_links`）：`ov_team_admin` 14 条 = 10 个允许权限点落在 14 行上（`ov:browse:view` ×4 + 9 个独占行 + 1）+ `/browse` 目录行；`ov_user` 6 条 = `/credentials` + browse 四页 + `/browse` 目录。目录行必须授权否则树里孤儿（简报已核）。

经 FA 真实代码路径复验：`_collect_permissions` 的集合 = 上述允许集（`test_collect_permissions_matches_matrix_via_real_fa_path`，直接驱动 FA 收集函数）+ 真实登录全链路 HTTP 矩阵（`test_http_three_role_matrix`）。侧栏树契约由修复轮 1 补测背书（`test_load_menus_tree_via_real_fa_path`，经 `/system/user/current/info` 真实读路径断言）：`_load_menus()` 对 `ov_user` 恰好返回「我的凭证」页 + 「数据看板」目录 + 四个 browse 子页——首轮报告曾把该句写进「已复验」清单而无测试背书（评审 I-1 指出），已如实修正。

## 3. 端点–权限点对账结果

`ENDPOINT_PERMISSION_MATRIX` 共 42 操作（#3、#4 记「无需权限点」；集合路由按 DEC-058 用实际路由路径带尾斜杠）：

- **路由层对账**（`test_route_table_matches_endpoint_matrix`）：遍历 `create_app()` 路由表（FastAPI 0.138 的 `_IncludedRouter` 惰性树递归展开，辅助函数 `tests/ov_rbac/conftest.py::iter_api_routes`），24 个已实现操作（tenant 6 / user 12 / credential 4 / audit 2）全部注册且 `AuthPermission` 实参与矩阵逐条一致；overview 3 + browse 15 在 `PENDING_OPERATIONS` 显式标注为待补（出现则必须一致）。
- **越界扫描**（`test_no_unregistered_ov_permissions`）：任何 `ov_*` 路由绑定的权限点都在 19 个标识内且与矩阵一致。
- **HTTP 层**（`test_http_three_role_matrix`）：24 操作 × 3 角色发最小合法请求——「禁止」组合 403 且 `msg == "无权限操作"`；「允许」组合不出现权限点拒绝（业务校验 / 422 / OV 测试传输层兜底）。`/ov_user/me`、`/ov_user/change-password` 三角色均 200。
- M6 评审转交锁定（`test_team_admin_role_endpoint_is_admin_only`）：播种后 team_admin 调 `PATCH /ov_user/{id}/role` 得权限门禁 403（`msg == "无权限操作"`），非业务文案——矩阵 #9 admin 专属收束。
- 现有端点权限点绑定修改：**无**（M5/M6/M7 的 `AuthPermission(...)` 实参与对账表一致，未改动）。

## 4. 验收命令原样输出

```
$ uv run ruff check app/
All checks passed!
$ uv run ruff check tests/ov_rbac tests/ov_audit
All checks passed!

$ uv run pytest -q            （基线 1065 passed / 103 skipped + 本任务新增）
1120 passed, 103 skipped in 198.19s (0:03:18)

$ uv run pytest -q tests/ov_rbac tests/ov_audit
55 passed in 30.89s                                   （ov_rbac 40 例 + ov_audit 15 例，SQLite）

$ git diff ad0b5be --stat
23 files changed, 2890 insertions(+), 3390 deletions(-)
 改动面 = backend/app/plugin/ov_rbac.py、backend/app/plugin/module_ov_audit/{controller,schema,service}.py、
 backend/app/scripts/ov_bootstrap.py、backend/app/__init__.py、backend/sql/{sys_menu,sys_param,sys_user,sys_version}.json、
 backend/tests/（ov_rbac、ov_audit 新包 + test_menu_permissions 修订 + 两个 lifespan 单测补 patch）与本报告——无越界文件。
```

`pytest -W error -q` 与 PG 专项结果见 §7（跑完后补充的原始输出）。

## 5. 非阻塞关切（简报口径与实现事实的偏差，供审计裁定）

1. **菜单行数 20 vs 23**：简报 M9.1 正文写「菜单行（20 行：19 行带权限点 + 1 个目录行）」，但其逐行枚举表格是 23 行——19 个权限点 ≠ 19 行（`ov:browse:view` 按 DEC-036 落在四个 browse 页面行上）。**以表格为准（23 行）**；`test_m9_registry` / `test_m9_sync` 按 23 断言并在 docstring 写明依据。授权 14/6 的数字与简报一致，可交叉印证。
2. **启动序列位次**：简报要求 `sync_ov_rbac`「`sync_env_admin()` 之后、`ensure_env_admin_profile()` 之前」——但 M3 的实际实现把 `ensure_env_admin_profile` 合并进 `sync_env_admin` 内部调用，该位次不可满足。落点：lifespan 在 `await sync_env_admin()` 返回之后调用 `sync_ov_rbac_on_startup()`（功能上两者只写不相交的表，无依赖）。
3. **`/browse` 目录行补 `redirect="/browse/skills"`**：FA 的菜单读路径校验（`app/core/validator.py::menu_request_validator`，经 `MenuTreeOutSchema` 在 `/system/user/current/info` 等接口触发）要求 type=1 目录行必须有 `redirect`，否则**所有用户**的菜单树接口 400「目录类型必须填写重定向地址」。简报表格未列 redirect；补上后是 FA 结构硬约束，非展示字段。
4. **团队隔离扫描口径**（`test_m9_gate_sweeps.py` 文件头 docstring 同步说明）：
   - `GET /ov_user`（#16）与 `GET /ov_audit/logs` 对 team_admin 无「跨团队请求形态」（现网即本团队强制收窄）：断言 200 且不含团队 B 数据，而非 403；
   - `POST /ov_user/{id}/provision`（#18）与 `PATCH /ov_user/{id}/role`（#19）对 team_admin 是**权限点** 403（admin 专属），属矩阵断言而非业务隔离扫描；
   - `GET /ov_audit/logs` 对 team_admin 是 200 本团队收窄（DEC-038），「非超管且没有所属团队时 403」在 `tests/ov_audit` 用持 `ov_team_admin` 角色、无档案行的用户覆盖（此时 403 文案为业务「团队」文案，非「无权限操作」）。
   其余 6 个用户端点（#20–#25）对团队 B 目标一律 403 业务文案，且零 OV 调用、本地数据无变化——与简报一致。
5. **`sys_param.json` 的 `keep_record.description`**：原文「ICP备案号」与 M9.0.5 硬门禁（任何 sql 文件不得含 ICP 字样）冲突，与「只改 config_value」不能同时成立；按硬门禁改写为「网站备案号展示位（置空即不展示）」。
6. **保留行内容未动导致的遗留**：系统管理目录行 `redirect="/system/dept"` 指向已裁剪的部门管理页（简报明确「保留行的内容不改动」）。FA 后端无感知；前端侧 `/system` 目录的跳转行为留给 M15（路由守卫）/M18 关注，必要时由 M12+ 顺手改掉该 redirect。
7. **`ENDPOINT_PERMISSION_MATRIX` 的路径口径**：集合路由用实际路由路径（`/ov_tenant/`，DEC-058 尾斜杠），对账表原文无尾斜杠。M10/M11/M18 引用常量时以实际路由路径为准（对账表已由 DEC-058 备注修订）。

## 6. 给 M10 / M11 / M16 / M18 的备注

**M10（overview）/ M11（browse）：**
- 权限点绑定直接引用 `app/plugin/ov_rbac.py` 的 `ENDPOINT_PERMISSION_MATRIX`（42 操作）与 `ALL_PERMISSIONS`；控制器写法参照 `module_ov_audit/controller.py` 的 `Annotated[AuthSchema, Security(AuthPermission([...]))]`。
- `tests/ov_rbac/test_m9_endpoint_matrix.py` 里 `IMPLEMENTED_OPERATIONS` 按路径前缀白名单圈定当前 24 个操作；M10/M11 交付时把 `/ov_overview`、`/ov_browse` 两个前缀加入该白名单、删除 `PENDING_OPERATIONS` 的对应条目，简报要求把「已存在则一致」升级为「必须存在」——`test_pending_operations_documented` 会提示还剩多少待补。
- 三个角色的登录账号、OV 测试传输层缝（`set_test_transport` / `ov_mock` / `ov_calls`）已在 `tests/ov_rbac/conftest.py::accounts` 就位，HTTP 矩阵可直接扩展；browse 的 `?as_user_id=` 代看与 413/422 细节仍归 M11 自己的用例。
- 启动对账把 `/overview`、`/audit-logs`、browse 四页的菜单行与授权已写进库——前端视图路径已按 DEC-036 就位（`frontend/src/views/ov/*` 已存在并被 `test_seed_component_paths_map_to_frontend_views` 校验）。
- `sync_fa_roles`（M6）在 M9 播种后已能真正建角色关联：经 API 创建的 team_admin / 普通用户登录即拿到对应权限点（本任务的 accounts 夹具即走此语义验证）。

**M16（终审）：**
- M7 转交裁定项原样保留：`/ov_credential/regenerate` 请求体 `seed` 仍随操作日志请求体落库（响应体不落库），M9 未增补 `_SENSITIVE_KEYS`。
- 审计口径提示（M6/M7 转交 + M9 实测）：补偿审计 `user.create.fail` / `user.provision.fail` 的 `target_id` 用 `username`，其余 `user.*` 用 `str(user.id)`；自助面 `key.view/copy/regenerate` 与管理面 `user.key.regenerate` 并存——审计页筛选按 `action + target_id` 联合定位。
- #31 透传的 OV 401 由全局处理器映射为 HTTP 502（DEC-051），`data.ov_status` 仍为 401——契约快照注意。

**M18（契约与集成）：**
- `openapi` 新增 `/ov_audit/logs`、`/ov_audit/ov`（插件路径）；#30 查询参数名与现网一致（`actor` 是 `actor_name` 的请求别名）；#31 为 `ResponseSchema[Any]`。
- 404 分支：`GET /ov_audit/ov` 未配置 `OPENVIKING_ROOT_KEY` 时 503（`get_root_admin_api` 缝），契约侧注意 503 是合法响应。
- 空库自举路径新增一步 `sync_ov_rbac_on_startup`（DEC-037）：非空库升级时启动即补齐 19 个权限点、2 角色、授权——M20 容器初始化无需额外 SQL。

## 7. 验收命令补充输出（`-W error` 双跑与 PG 专项）

```
$ uv run pytest -W error -q
1120 passed, 103 skipped in 191.34s (0:03:11)        （退出码 0，零 warning）
```

最后一轮 `-W error` 复跑（`c1d4412` 后全部改动就位，含 stamp 修复与时间边界断言补强）：

```
$ uv run pytest -W error -q
1120 passed, 103 skipped in 192.57s (0:03:12)        （退出码 0，零 warning）

$ docker exec openviking_dashboard-dev-pg psql -U postgres -c "DROP DATABASE IF EXISTS m9;" -c "CREATE DATABASE m9;"
NOTICE:  database "m9" does not exist, skipping
DROP DATABASE
CREATE DATABASE

$ TEST_DB_TYPE=postgres TEST_DB_HOST=127.0.0.1 TEST_DB_PORT=55433 TEST_DB_USER=postgres \
  TEST_DB_PASSWORD=gate TEST_DB_NAME=m9 uv run pytest -q tests/ov_rbac tests/ov_audit tests/ov_user tests/ov_credential
（PG 专项结果见下方追加记录）
```

**PG 专项备注（第一轮发现并修复的问题）**：第一轮 PG 跑出 `ov_rbac/ov_audit` 55 passed 全绿、
`ov_user/ov_credential` 124 ERROR——根因是本包在共享 `m9` 库上 `create_all` 后未
``stamp`` alembic head，后续包的根应用 lifespan 走 `alembic upgrade head` 从零跑上游迁移、
撞上已裁剪模块的 `example_demo` 表。修复（`c1d4412`）：包内自举对齐 FA 空库自举路径
（create_all → stamp head → 种子导入）。第二轮全绿：

```
$ docker exec openviking_dashboard-dev-pg psql -U postgres -c "DROP DATABASE IF EXISTS m9;" -c "CREATE DATABASE m9;"
DROP DATABASE / CREATE DATABASE

$ TEST_DB_TYPE=postgres TEST_DB_HOST=127.0.0.1 TEST_DB_PORT=55433 TEST_DB_USER=postgres \
  TEST_DB_PASSWORD=gate TEST_DB_NAME=m9 uv run pytest -q tests/ov_rbac tests/ov_audit tests/ov_user tests/ov_credential
179 passed in 156.51s (0:02:36)                      （退出码 0；PG 共享库审计断言按 action+target_id 联合定位口径沿用）
```

## 8. 测试隔离设计说明（供后续任务复用）

`tests/ov_rbac` 与 `tests/ov_audit` 不复用根 conftest 的 session 级 app：每个测试模块经 `seeded_env` / `audit_env` 夹具获得**独立的应用实例与独立的临时 SQLite 库**（PG 专项跑 `TEST_DB_NAME` 指定的库，每个模块 `drop_all + create_all` 重置），按真实启动顺序「建表 → FA 种子导入（`InitializeData._InitializeData__init_data`）→（按需）`sync_ov_rbac`」；请求会话经 `app.dependency_overrides[db_getter]` 指向本包会话工厂，认证走真实登录（Redis 经根 conftest 的 `Redis.from_url` 全局 patch 缝取 mock）。模块级隔离的原因：种子断言要观察「未对账」状态、对账断言要精确的首次计数，共享 session 级库会互相污染。

## 9. 修复轮 1（评审 `task-M9-review.md`：Needs fixes，1 Important + 4 Minor；7 条自行裁定全部维持）

提交：`8bd968f`（fix1）。§1/§4/§7 的数字是首轮交付的历史记录，本轮后的全量门禁数字见下。

### 9.1 I-1（Important）：`_load_menus()` 树形断言补测 + 报告 §2 表述修正

- 新增 `tests/ov_rbac/test_m9_sync.py::test_load_menus_tree_via_real_fa_path`：对 `ov_user` 会话请求 `/system/user/current/info`（真实读路径，覆盖 `get_current_user` → `UserService._load_menus` → `traversal_to_tree` → `MenuTreeOutSchema` 读校验链全链），断言菜单树恰好是「我的凭证」页（type 2、`ov:credential:view`、无子节点）+「数据看板」目录（type 1、`redirect="/browse/skills"`）下挂四个 browse 子页（按注册表 order 排序、`ov:browse:view`、无按钮节点）——不含系统管理 / 监控 / 任何其他节点；目录行授权缺失导致的子页孤儿化也由此用例拦住。补测首轮即绿（行为与静态推演一致），此后简报 M9.4-2 的侧栏树契约有测试背书。
- 报告 §2 的「经 FA 真实代码路径复验」一句改为如实表述：权限集合与 HTTP 矩阵本有测试；`_load_menus` 树形断言属修复轮 1 补测（首轮报告该句无测试背书，评审 I-1 指出）。

### 9.2 M-1（Minor）：`sync_ov_rbac` 角色查找的软删除语义修正 + 专项断言

- **对评审处方的实测偏离（需审计裁定）**：处方为「查找补 `is_deleted` 过滤（对齐 `_grant_super_admin_role`）、软删除行不复用」——按此实现后 TDD RED 实测为 `IntegrityError: UNIQUE constraint failed: sys_role.code`（`RoleModel.code` 为含软删除行的全局唯一约束，「过滤后重建同名行」必然撞库）。按处方意图（**授权不得落到不可见角色**）实现为**复活**：按 `code` 全量查找角色行，命中软删除行时 `is_deleted` 置回 False（对齐 `ov_bootstrap` 刷新超管账号的写法），计入新增的 `OVRbacSyncReport.roles_revived`；既有用户绑定与授权行随 id 保留，活跃行照旧不改任何字段（管理员刻意停用角色仍走 `status`，对账不碰）。
- TDD 证据：修复前对账把软删除行当普通「已存在」行复用（行保持不可见、`roles_revived` 不存在），断言失败；过滤-重建方案撞唯一约束（IntegrityError）；复活方案全绿。
- 新增 `test_sync_does_not_reuse_soft_deleted_role`（排在本文件最后，改动模块库状态）：软删除活跃 `ov_user` 行 → 重对账 → 断言 `roles_created == 0`、`roles_revived == 1`、`links_added == 0`、`menus_created == 0`，且同一行复活为可见（id 不变）、既有授权原样保留。`test_sync_is_idempotent` 的零计数断言补入 `roles_revived`。
- `tests/ov_rbac` 现 42 例（40 + 2）。

### 9.3 台账（评审 M-2/M-3/M-4，本轮不修）

- **M-2**：`sys_menu.json` 全文件键序重排（六个字段从 `children` 之后移到之前）——评审逐节点逐字段比对 0 值差异；回排键序会再产生一次全量 diff 噪音，维持现状。后续任务改种子时保持单一序列化形态。
- **M-3**：HTTP 矩阵「允许」组合的测试强度备注——admin 的 `DELETE /ov_tenant/{tenant_del_id}` 级联清理靶子团队后，部分 `/ov_user/{id}` 操作落到 404，「非权限点拒绝」断言仍成立但业务路径未触达。留给 M10/M11 扩展矩阵时把用户操作靶子与团队删除靶子进一步隔离。
- **M-4**：对账汇总日志打印四个计数 + 角色编码，简报写「三个计数」——多不打少，不改。本轮新增「复活」计数后日志打五项，同样多不打少。

### 9.4 修复轮门禁输出（全部原样）

```
$ uv run ruff check app/
All checks passed!
$ uv run ruff check tests/ov_rbac tests/ov_audit
All checks passed!

$ uv run pytest -q tests/ov_rbac tests/ov_audit
57 passed in 31.24s                                   （55 + 修复轮新增 2 例）

$ uv run pytest -q
1122 passed, 103 skipped in 192.16s (0:03:12)         （退出码 0；1120 首轮 + 2）

$ uv run pytest -W error -q
1122 passed, 103 skipped in 192.75s (0:03:12)         （退出码 0，零 warning）

$ docker exec openviking_dashboard-dev-pg psql -U postgres -c "DROP DATABASE IF EXISTS m9;" -c "CREATE DATABASE m9;"
DROP DATABASE
CREATE DATABASE

$ TEST_DB_TYPE=postgres TEST_DB_HOST=127.0.0.1 TEST_DB_PORT=55433 TEST_DB_USER=postgres \
  TEST_DB_PASSWORD=gate TEST_DB_NAME=m9 uv run pytest -q tests/ov_rbac tests/ov_audit tests/ov_user tests/ov_credential
181 passed in 161.52s (0:02:41)                       （退出码 0；179 首轮 + 2）
```
