# Task M20 报告：部署改造与真机验收（3.0 人日，收官件）

## §0 状态与基点

- **状态：DONE_WITH_CONCERNS**（5 项部署资产交付、真机验收 6 步全过、对现网 OV 5 个只读请求恰卡 ≤5 预算上限——评审 I-1 更正后口径，见文末修复轮 1 节；简报 2 处偏差按实拉裁定、若干非阻塞关切见 §6）
- 基点：`6008e09`（开工硬检查：worktree 根 `D:/python-workspace/openviking_dashboard/.claude/worktrees/agent-ad9423c2924718e5b` ✓ 非控制器工作区；HEAD 非 `6008e09` 时已 `git merge 6008e09 --no-edit` 对齐并复核 ✓；`git status --porcelain` 干净 ✓）
- 改动面：`deploy/`（5 个新文件）+ 本报告；`backend/app/`、`upstream/`、`docs/`、`frontend/src/`、`frontend/contract/`、`frontend/scripts/contract-check.mjs` **零改动**（contract-check 对栈零改动跑通，理由见 §6-3）；前端构建触发的两个自动生成 dts 已还原（`git checkout --`，未入提交）

## §1 拓扑实现说明（含 ROOT_PATH 前缀形态实测证据）

### 1.1 容器拓扑落地

简报 §2 枚举 5 项落地为 **4 服务容器 + 2 卷 + 1 内网**（简报第 5 项为「卷：PG data volume + 前端静态只读挂载」而非容器——「五容器」计数与枚举不一致，按枚举落地，验收以 4/4 healthy 记录，见 §6-1）：

| 服务 | 镜像 | 端口 | 健康检查 | 说明 |
| --- | --- | --- | --- | --- |
| nginx | nginx:1.27.4-alpine | `127.0.0.1:18080→80`（`openviking_dashboard_HTTP_PORT` 覆写） | `wget /openapi.json`（经代理链路） | 前端静态只读挂载 `../frontend/dist` + `./nginx.conf` |
| backend | openviking_dashboard-backend:latest（本仓库 `deploy/backend.Dockerfile` 构建，333MB） | 容器内 8001（FA 惯例，不发布宿主机） | `python urllib /openapi.json` | `uvicorn "app:create_app" --factory`，非 root（appuser 10001） |
| postgres | postgres:16-alpine | `127.0.0.1:55434→5432`（`openviking_dashboard_PG_PORT` 覆写，仅回环） | `pg_isready`（`$$POSTGRES_USER/DB` 容器内环境引用） | pg_data 卷；**与 openviking_dashboard-dev-pg（postgres:16-alpine）同口径** |
| redis | redis:7-alpine | 不发布（仅内网） | `redis-cli -a $$REDIS_PASSWORD ping` | **OV 与 FA 共用单实例**（D4）：FA `REDIS_DB_NAME=1` + `ov_dash:` 前缀，OV 侧 DB 0 |

- **OV 不进编排**（简报 §1）：backend 经 `OPENVIKING_BASE_URL` 指向现网地址（环境变量注入，不落 git/盘），`OPENVIKING_ROOT_KEY` 占位注入。
- **端口纪律**：宿主机 80/8000 常占用、55433=openviking_dashboard-dev-pg、6379=本机 Redis——选 18080/55434 非冲突位，README 与 compose 注释均注明；全部端口仅绑 `127.0.0.1`。
- **健康检查不用 `/healthz`**：`/healthz` 每次调用会对 OV 外部服务发真实探针（配 root key 时一次 2 个请求，`backend/app/plugin/module_ov_overview/health.py::_probe_openviking`），10s 间隔心跳会把现网生产 OV 打成靶子；改用 `/openapi.json`（零外部依赖、进程在即 200）。`/healthz` 只作验收步 2 与人工探活。

### 1.2 ROOT_PATH 前缀形态实测证据（M18 评审遗留项定死）

实现口径：FA OpenAPI paths 无前缀（`setting.py:49 ROOT_PATH="/api/v1"` → `FASTAPI_CONFIG.root_path`）；Nginx `location ^~ /api/v1` 反代 `proxy_pass http://backend:8001;` **不带 URI**——`/api/v1` 前缀原样透传**不 strip**，由 backend 的 FastAPI root_path 语义剥离后匹配无前缀路由。

实测（全栈运行中，宿主机 curl）：

```
$ curl -o /dev/null -w "%{http_code}" http://localhost:18080/api/v1/openapi.json
200                                  # 带前缀形态可达（经 nginx 不 strip → backend root_path 剥离）

$ curl http://localhost:18080/api/v1/openapi.json → servers: [{"url":"/api/v1"}]
                                     # backend 自我通告 root_path=/api/v1

$ curl http://localhost:18080/openapi.json → root openapi paths: 162
                                     # 无前缀形态同样可达（live 162 paths，快照 42 为其子集）

$ POST http://localhost:18080/api/v1/system/auth/login → {"code":0,...,"success":true}
$ GET  http://localhost:18080/api/v1/ov_user/me（Bearer） → HTTP 200, data.username=openviking_dashboard_root
                                     # 带前缀业务路径经 nginx 全链可达（信封完整）
```

另有两个免鉴权路由的专项落地：`location = /healthz` 根路径精确透传（C1，红线 #5，不经 `/api/v1`）与 `location = /openapi.json` 放行（contract-check 快照拉取点 `{base}/openapi.json`，脚本零改动的前提）——见 §3 配置摘录。

### 1.3 前端静态交付形态

按简报 §2「`frontend/dist` 构建产物挂载」：宿主机 `pnpm install --frozen-lockfile && pnpm run build`（本仓库前端为 pnpm——`pnpm-lock.yaml`，无 package-lock.json；仓库根旧版 Dockerfile 的 `npm ci` 形态不适用），nginx 只读挂载 `deploy/../frontend/dist`。SPA history fallback + 指纹产物长缓存（`js|css|img|fonts|media|webp` 六目录——vite `assetFileNames` 未列举扩展名按原样成目录，实测 dist 产出 `webp/`）+ 入口 index.html no-cache + `gzip_static on` 命中构建预压缩 .gz。

### 1.4 其他关键裁定落地

- **DEMO_ENABLE=false**：compose 硬编码注入（简报 §2）；技术事实：该开关实为 Redis 系统参数（`SysParamKey.DEMO_ENABLE`），pydantic-settings `extra="ignore"` 下环境变量仅作文档意图，运行期实际默认 False（`middlewares.py::_load_config` 缺省分支）——演示模式关闭成立（见 §6-6）。
- **CAPTCHA_ENABLE**：compose 默认 `true`（生产安全默认），验收注入 `false` 过滑块（M18 形态）。
- **搬迁衔接**：PG 发布 `127.0.0.1:55434` 供宿主机跑 M19 §6 脚本；容器内等价路径（`exec backend uv run ... --target ...@postgres:5432`）同样可行（镜像内保留 uv）。

## §2 验收序列输出原样粘贴（6 步全 + 数据准备）

### 2.0 数据准备（M19 报告 §6 指引；合成夹具 seed=20261213，密文口令=FA OV_CRYPTO_SECRET 同值，全部经环境变量注入不落盘；命令中凭据以 `<临时值>` 标注）

**前置自举（verify_fa_ddl_dual.py B 段，DEC-042a 官方空库路径，顺带产出验收库 DDL 对账证据）：**

```
$ uv run python scripts/verify_fa_ddl_dual.py --pg-url 'postgresql+asyncpg://openviking_dashboard:<临时值>@127.0.0.1:55434/openviking_dashboard' --skip-upgrade-attempt
========================================================================
B 段｜自举路径终验（README 迁移约定 #1 + DEC-042a：create_all + stamp head）
========================================================================
[pg] 目标库已重建（fresh）：openviking_dashboard
[pg] create_all + stamp head 完成
[sqlite] create_all + stamp head 完成
== B 段｜双库自举终验对账 ==
[version] alembic_version: pg=b7c3e9f2a8d1 / sqlite=b7c3e9f2a8d1  ✓ 一致
[tables] sqlite=24 表 / pg=24 表  ✓ 集合一致
[columns] 逐表列集对账（表名 × 两库列数 × 差异）：
  alembic_version                1 /   1 列  ✓
  audit_logs                    11 /  11 列  ✓
  key_records                   12 /  12 列  ✓
  ov_user_profile               10 /  10 列  ✓
  sys_dept                      15 /  15 列  ✓
  sys_dict_data                 16 /  16 列  ✓
  sys_dict_type                 10 /  10 列  ✓
  sys_login_log                 14 /  14 列  ✓
  sys_menu                      31 /  31 列  ✓
  sys_notice                    14 /  14 列  ✓
  sys_notice_read                9 /   9 列  ✓
  sys_operation_log             16 /  16 列  ✓
  sys_param                     12 /  12 列  ✓
  sys_position                  14 /  14 列  ✓
  sys_role                      15 /  15 列  ✓
  sys_role_depts                 2 /   2 列  ✓
  sys_role_menus                 2 /   2 列  ✓
  sys_ticket                    18 /  18 列  ✓
  sys_ticket_comment            11 /  11 列  ✓
  sys_user                      25 /  25 列  ✓
  sys_user_positions             2 /   2 列  ✓
  sys_user_roles                 2 /   2 列  ✓
  sys_version                   17 /  17 列  ✓
  tenants                        8 /   8 列  ✓
== B 段｜双库自举终验对账 总结果: PASS ==
```

**M19 §6 步骤 1｜dry-run（对空库先跑一次的 fail-fast 行为一并留证）：**

```
$ M19_CRYPTO_SECRET=<临时值> uv run python scripts/migrate_legacy_sqlite_to_pg.py \
    --source <临时目录>/m20_fixture_legacy.db --target 'postgresql+asyncpg://openviking_dashboard:<临时值>@127.0.0.1:55434/openviking_dashboard' --dry-run
[FAIL] 目标库还没有 FA schema（无 alembic_version）。请先按 README 迁移约定自举（启动一次应用或跑 scripts/verify_fa_ddl_dual.py 的 B 段），或加 --setup-schema 让本脚本代跑。
```

```
（B 段自举后重跑）
== M19 搬迁（dry-run，不写库）==
源库: C:\Users\Joker\AppData\Local\Temp\m20_accept\m20_fixture_legacy.db
目标: postgresql+asyncpg://openviking_dashboard:***@127.0.0.1:55434/openviking_dashboard  alembic_version=b7c3e9f2a8d1 (head=b7c3e9f2a8d1)
表映射与行数:
  tenants            22 → tenants            22
  dashboard_users    26 → sys_user           26
                      → ov_user_profile    26（一拆二，FA 新表不保留现网 id）
  key_records        24 → key_records        24（dashboard_user_id→user_id，DEC-035）
  audit_logs         26 → audit_logs         26（tenant_id 按 DEC-033 派生）
  ldap_config        3 → （跳过，D6 裁决不迁；仅计数留痕）
哨兵口令用户（现网 password_hash 为空，本地不可登录）: 3 行
audit_logs.tenant_id 派生成功行: 23/26（其余 NULL：操作者无团队或为空）
插入顺序: tenants → sys_user → ov_user_profile → key_records → audit_logs；显式 id + tenants, sys_user, key_records, audit_logs setval
（dry-run 未写任何数据）
```

**M19 §6 步骤 2｜真实搬迁（目标五表空，无需 --replace；username=openviking_dashboard_root 与夹具 admin 无冲突，未触发 §6.4 中止路径）：**

```
$ M19_CRYPTO_SECRET=<临时值> uv run python scripts/migrate_legacy_sqlite_to_pg.py \
    --source <临时目录>/m20_fixture_legacy.db --target 'postgresql+asyncpg://openviking_dashboard:<临时值>@127.0.0.1:55434/openviking_dashboard'
  tenants            22 → tenants            22
  dashboard_users    26 → sys_user           26
                      → ov_user_profile    26（一拆二，FA 新表不保留现网 id）
  key_records        24 → key_records        24（dashboard_user_id→user_id，DEC-035）
  audit_logs         26 → audit_logs         26（tenant_id 按 DEC-033 派生）
  ldap_config        3 → （跳过，D6 裁决不迁；仅计数留痕）
哨兵口令用户（现网 password_hash 为空，本地不可登录）: 3 行
audit_logs.tenant_id 派生成功行: 23/26（其余 NULL：操作者无团队或为空）
写入完成（单事务），目标行数:
  tenants           22
  sys_user          26
  ov_user_profile   26
  key_records       24
  audit_logs        26
[OK] 搬迁完成。建议立即跑 --verify 三项比对。
```

**M19 §6 步骤 3｜三项比对：**

```
$ M19_CRYPTO_SECRET=<临时值> uv run python scripts/migrate_legacy_sqlite_to_pg.py \
    --source <临时目录>/m20_fixture_legacy.db --target 'postgresql+asyncpg://openviking_dashboard:<临时值>@127.0.0.1:55434/openviking_dashboard' --verify
[1] 行数比对
  tenants           22 == tenants           22  ✓
  dashboard_users   26 == sys_user          26  ✓
  dashboard_users   26 == ov_user_profile   26  ✓
  key_records       24 == key_records       24  ✓
  audit_logs        26 == audit_logs        26  ✓
[2] 外键/约束校验
  PG FK 约束（五表）convalidated=true: 8/8  ✓
  孤儿行 key_records.user_id         0  ✓
  孤儿行 key_records.tenant_id       0  ✓
  孤儿行 key_records.issued_by       0  ✓
  孤儿行 audit_logs.actor_user_id    0  ✓
  孤儿行 audit_logs.tenant_id        0  ✓
  孤儿行 ov_user_profile.user_id     0  ✓
  孤儿行 ov_user_profile.tenant_id   0  ✓
[3] 密文可解比对（解密只在内存，输出不含明文）
  密文行: 18；可解: 18；解密失败: 0  ✓
  明文形态（仅元数据）: sk- 前缀 18/18；长度区间 [55, 55]
  明文形态口径: sk- 前缀为观察项不判失败（OV 签发 key 无前缀假定，证据见任务报告修复轮 1 / M-4）；失败判据 = 不可解或空明文
== verify 总结果: PASS ==
```

**M19 §6 步骤 4（搬迁后启动 FA 应用）由验收步 1 承接**：全栈首次启动即在搬迁后库上完成种子导入 + 超管同步 + OV 角色对账（输出见 2.1）。

### 2.1 验收步 1｜`up -d --build` 全部 healthy

```
$ ENVIRONMENT=dev POSTGRES_USER=openviking_dashboard POSTGRES_PASSWORD=<临时值> POSTGRES_DB=openviking_dashboard \
  REDIS_PASSWORD=<临时值> SECRET_KEY=<临时值> OV_CRYPTO_SECRET=<临时值> \
  OPENVIKING_BASE_URL=<现网OV地址> OPENVIKING_ROOT_KEY=<占位临时值> \
  FIRST_ADMIN_USERNAME=openviking_dashboard_root FIRST_ADMIN_PASSWORD=<临时值> CAPTCHA_ENABLE=false \
  docker compose -f deploy/docker-compose.yml up -d --build
 Container openviking_dashboard-redis-1 Starting
 Container openviking_dashboard-postgres-1 Waiting
 Container openviking_dashboard-postgres-1 Healthy
 Container openviking_dashboard-redis-1 Started
 Container openviking_dashboard-redis-1 Waiting
 Container openviking_dashboard-redis-1 Healthy
 Container openviking_dashboard-backend-1 Starting
 Container openviking_dashboard-backend-1 Started
 Container openviking_dashboard-backend-1 Waiting
 Container openviking_dashboard-backend-1 Healthy
 Container openviking_dashboard-nginx-1 Starting
 Container openviking_dashboard-nginx-1 Started

$ docker compose -f deploy/docker-compose.yml ps
NAME              IMAGE                                   COMMAND                   SERVICE    CREATED          STATUS          PORTS
openviking_dashboard-backend-1    docker.io/library/openviking_dashboard-backend:latest   "python -m uvicorn a…"   backend    25 seconds ago   Up 23 seconds   8001/tcp
openviking_dashboard-nginx-1      docker.io/library/nginx:1.27.4-alpine   "nginx -g daemon off;"    nginx      25 seconds ago   Up 11 seconds   127.0.0.1:18080->80/tcp
openviking_dashboard-postgres-1   docker.io/library/postgres:16-alpine    "postgres"                postgres   2 minutes ago    Up 2 minutes    127.0.0.1:55434->5432/tcp
openviking_dashboard-redis-1      docker.io/library/redis:7-alpine        "redis-server --requ…"    redis      25 seconds ago   Up 24 seconds   6379/tcp

（nginx 容器随后 healthcheck 转 healthy：nginx=healthy）
```

backend 启动日志要点（搬迁后库启动 = M19 §6 步骤 4：种子导入 + 超管同步 + OV 角色对账）：

```
✅ 数据库迁移已应用（alembic upgrade head）        # 非空库 → upgrade 无操作，正确
❎️ 未检测到模型变更，不生成迁移文件
✅️ 已向 sys_menu/sys_dept/sys_param/sys_role/sys_dict_type/sys_dict_data/sys_user_roles 写入初始化数据
已按 .env 配置创建超管账号 openviking_dashboard_root
OV 权限对账完成：角色 +2（ov_team_admin、ov_user），复活 0，菜单 +23，修复 0，授权 +20
Application startup complete. / Uvicorn running on http://0.0.0.0:8001
```

**判定：4 服务容器全部 Up 且 healthy ✓**（「五容器」计数偏差说明见 §6-1）

### 2.2 验收步 2｜healthz 根路径透传

```
$ curl -s -w "\nHTTP_STATUS=%{http_code}\n" http://localhost:18080/healthz
{"status":"degraded","db":true,"openviking":false,"version":null}
HTTP_STATUS=200
```

**判定 ✓**：200 四键（status/db/openviking/version），根路径精确透传不经 `/api/v1`；`degraded` 为合法态（占位 root key 下 OV 探针降级，`db=true`；M18 报告 §4-6 同口径）。

### 2.3 验收步 3｜登录 → /me smoke（经 Nginx）

```
$ curl -s -X POST http://localhost:18080/api/v1/system/auth/login \
    -H 'Content-Type: application/x-www-form-urlencoded' \
    --data-urlencode 'username=openviking_dashboard_root' --data-urlencode 'password=<临时值>'
envelope: success=true code=0 msg=登录成功
data.access_token: <Bearer JWT，长度 245>

$ curl -s -w "\nME_HTTP_STATUS=%{http_code}\n" -H "Authorization: Bearer <token>" \
    http://localhost:18080/api/v1/ov_user/me
{"code":0,"msg":"查询成功","data":{"id":27,"username":"openviking_dashboard_root","role":"admin","is_active":true,"tenant_id":null,"account_id":null,"ov_user_id":null,"ov_role":null,"has_ov_key":false,"key_synced_at":null,"must_change_password":false,"is_env_admin":true},"status_code":200,"success":true}
ME_HTTP_STATUS=200
```

**判定 ✓**：与 M18 contract-check 同形态（form-data → 信封 `data.access_token` → Bearer `/ov_user/me` → 信封 `data.username`）；带前缀业务路径经 nginx 不 strip 反代全链可达（ROOT_PATH 实测证据，§1.2）。

### 2.4 验收步 4｜contract-check 对栈（脚本零改动）

```
$ FIRST_ADMIN_USERNAME=openviking_dashboard_root FIRST_ADMIN_PASSWORD=<临时值> \
  node frontend/scripts/contract-check.mjs http://localhost:18080
✓ paths/methods：快照全部存在于真实后端
✓ schemas：字段与 required 约束均为真实后端的子集
✓ login → /me smoke 通过（FA form-data 登录，信封 data.access_token / data.username）
✓ healthz smoke 通过（status=degraded db=true openviking=false）
契约核对全部通过。
CONTRACT_CHECK_EXIT=0
```

**判定 ✓**：42-path 快照对栈全绿，退出码 0，`frontend/scripts/contract-check.mjs` **零改动**（适配靠 nginx 放行 `location = /openapi.json`，见 §6-3；M18 报告 §2 的「base 直连 backend 根」约束在栈上等价成立）。注意：本步自带的 healthz smoke（`contract-check.mjs:164` 无条件 `fetch ${base}/healthz`）对现网 OV 产生 2 个只读请求（healthz 探针），计入预算（评审 I-1）。

### 2.5 验收步 5｜OV 域冒烟（DEC-051 断言）

```
$ curl -s -w "\nOV_SMOKE_HTTP=%{http_code}\n" -H "Authorization: Bearer <token>" \
    http://localhost:18080/api/v1/ov_overview/observer/queue
{"code":502,"msg":"{\"status\":\"error\",\"result\":null,\"error\":{\"code\":\"UNAUTHENTICATED\",\"message\":\"Invalid API key format\",\"details\":{}},\"telemetry\":null,\"profile\":null}","data":{"ov_status":401},"status_code":502,"success":false}
OV_SMOKE_HTTP=502
```

**判定 ✓**：占位 root key 被现网 OV 拒绝（UNAUTHENTICATED）→ FA 侧 DEC-051 精确命中——HTTP 502 + `code=502` + `status_code=502` + `success=false` + `data.ov_status=401`（`module_ov_openviking/errors.py::openviking_error_handler`）。对现网 OV 全程共 **5 个只读 GET**（明细：步 2 healthz 探针 2 + 步 4 contract-check 自带 healthz smoke 2 + 本步 1），恰卡 ≤5 预算上限——评审 I-1 更正（原报 3 个系漏计步 4；contract-check 的 healthz smoke 计入预算，任何复跑将突破预算）。

**简报路径偏差**：简报 §2.5 写 `/api/v1/ov_overview/queue`——实拉无此路径；`queue` 为 Observer 七组件之一（queue/models/retrieval/system/vikingdb/filesystem/lock），实际路径 `/api/v1/ov_overview/observer/{component}`（契约快照在编），按 M18 先例实拉裁定取 `/ov_overview/observer/queue`。

### 2.6 验收步 6｜down -v 清栈

```
$ docker compose -f deploy/docker-compose.yml down -v
 Container openviking_dashboard-redis-1 Removed
 Container openviking_dashboard-postgres-1 Stopped
 Container openviking_dashboard-postgres-1 Removing
 Container openviking_dashboard-postgres-1 Removed
 Volume openviking_dashboard_redis_data Removing
 Volume openviking_dashboard_pg_data Removing
 Network openviking_dashboard_openviking_dashboard Removing
 Volume openviking_dashboard_redis_data Removed
 Network openviking_dashboard_openviking_dashboard Removed
 Volume openviking_dashboard_pg_data Removed

$ docker ps --format "{{.Names}}" | grep openviking_dashboard
openviking_dashboard-dev-pg            # 既有 dev 容器（其他任务资产，未触碰）；无 openviking_dashboard 残留容器
$ docker volume ls | grep openviking_dashboard → NO-openviking_dashboard-VOLUMES-LEFT
```

**判定 ✓**：容器/卷/网络全部移除不留驻；验收临时文件目录（夹具库所在临时目录）已删除，不留盘。

## §3 部署资产清单与关键配置摘录

### 3.1 清单（`deploy/`，提交 hash）

| 文件 | 提交 | 说明 |
| --- | --- | --- |
| `deploy/backend.Dockerfile` | `0f6ed41` | uv 装依赖（Tsinghua 源/pinned uv 镜像，沿仓库根 Dockerfile 惯例）+ `uvicorn "app:create_app" --factory` 容器内 8001 + 非 root；整目录 COPY backend（sql 种子/data/ip2region/alembic 随镜像）；镜像内保留 uv 供容器内跑 M19 脚本 |
| `deploy/nginx.conf` | `cc89788` | `location = /healthz` 根路径精确透传（C1）+ `location ^~ /api/v1` 不 strip 反代 + `location = /openapi.json` contract-check 拉取点 + SPA fallback + 指纹产物长缓存 + gzip_static |
| `deploy/docker-compose.yml` | `3f00217` | 4 服务 + pg_data/redis_data 卷 + 前端静态只读挂载 + 内网；`${VAR:?}` 硬校验环境注入；DEMO_ENABLE=false 硬编码；健康检查用 /openapi.json（保护 OV 请求预算） |
| `deploy/.env.production.example` | `e794a35` | 敏感值全 change-me 占位 + 填值纪律（真实值不放回仓库）+ username 冲突/prod TLS 两项前提标注 |
| `deploy/README.md` | 随本报告提交 | 启动步骤 + M19 搬迁衔接（含容器内等价路径）+ 真实部署边界 + 真机验收记录 |

### 3.2 关键配置摘录

```yaml
# docker-compose.yml（节选）
  redis:
    image: redis:7-alpine
    command: ["redis-server", "--requirepass", "${REDIS_PASSWORD}"]   # compose 插值直填（exec 形式无 shell）
  backend:
    environment:
      ROOT_PATH: /api/v1                    # 前缀形态定死：nginx 不 strip，由 root_path 语义承接
      DATABASE_TYPE: postgres
      DATABASE_HOST: postgres               # compose 内 service 名互通
      REDIS_HOST: redis
      REDIS_DB_NAME: "1"                    # 共用单实例，FA 落 DB 1（D4）
      OPENVIKING_BASE_URL: "${OPENVIKING_BASE_URL:?...}"   # 外部服务，不进编排
      DEMO_ENABLE: "false"
      CAPTCHA_ENABLE: ${CAPTCHA_ENABLE:-true}   # 生产默认开；验收注入 false
    healthcheck:
      test: ["CMD-SHELL", "python -c \"...urllib.request.urlopen('http://127.0.0.1:8001/openapi.json'...\""]
      # ↑ 不用 /healthz：避免心跳打外部 OV
```

```nginx
# nginx.conf（节选）
location = /healthz      { proxy_pass http://backend:8001; }  # C1：根路径精确透传
location = /openapi.json { proxy_pass http://backend:8001; }  # contract-check {base}/openapi.json
location ^~ /api/v1      { proxy_pass http://backend:8001; }  # 无 URI → 前缀不 strip
location /               { try_files $uri $uri/ /index.html; }# SPA history fallback
```

## §4 裁定确认（验收数据形态 Ruling）

- **裁定原文**（简报 §1）：真实现网库副本不在本机（远程部署），真机验收用 **FA 种子 + M19 合成搬迁数据**近似验收（compose 起 PG → 自举 → 搬迁合成库 → smoke 全链）；真实现网库的正式搬迁由用户在真实部署环境按 M19 报告 §6 指引执行；OV 服务端用现网地址（`OPENVIKING_BASE_URL` 配置，OV 不进本编排）。
- **M20 执行确认**：按裁定逐条落地——夹具 `make_legacy_fixture_db.py --seed 20261213`（22 团队/26 用户/24 key/26 审计，可复现）；schema 自举走 DEC-042a 官方空库路径（B 段，24 表对账 PASS）；搬迁三步（dry-run/搬迁/--verify）按 M19 §6 全 PASS；OV 用现网地址 + 占位 root key（5 个只读请求，步 2=2、步 4=2、步 5=1，验证 DEC-051 透传语义；评审 I-1 更正后口径）。**真实现网库搬迁不在本任务完成**（边界见 §5）。

## §5 已知边界与真实部署待办

### 5.1 真实部署待办清单（用户在真实部署环境执行）

1. **真实现网库正式搬迁**：按 M19 报告 §6 执行（前置 6 项 + 执行序列 4 步；真库副本只读、目标库自举、`M19_CRYPTO_SECRET`=`OV_CRYPTO_SECRET`=现网旧 `.env` SECRET_KEY 原值、搬迁后重启应用完成种子/超管/对账）。本机验收用的合成数据随 `down -v` 清除，不构成真库搬迁。
2. **prod 前置**：`ENVIRONMENT=prod` 必须配边缘 TLS 终结（HTTPSRedirectMiddleware 强制 https，纯 HTTP 全量 301）——nginx.conf 需加 443 server 块并传 `X-Forwarded-Proto`（可参考 `upstream/fastapiadmin-v3.4.1/docker/nginx/nginx.conf`）；本机验收用 `ENVIRONMENT=dev`（无 TLS 形态），prod 中间件（HTTPSRedirect/TrustedHost）未在验收栈激活，属已知保真度边界。
3. **M19 关切 #3（LDAP 恢复路径）落地记录**：搬迁中 LDAP 绑定用户（夹具 3 行哨兵）本地口令为哨兵不可登录、`auth_source/ldap_username/ldap_dn/bound_at` 四列丢弃（D6 裁决）——恢复登录路径 = FA 侧重新走绑定/改密流程；**FA 的 LDAP 能力不在 M19/M20 范围**，真实部署若需 LDAP 登录须另行立项。验收输出已留痕（dry-run/搬迁均打印「哨兵口令用户: 3 行」）。
4. **M19 关切 #5（username 冲突 §6.4）落地记录**：脚本默认命中即中止零写入（TRUNCATE 前快照检查）。本验收选 `FIRST_ADMIN_USERNAME=openviking_dashboard_root` 与夹具现网 `admin` 错开，未触发中止路径；真实部署两选一——`.env` 权威超管名与现网 `admin` 错开（推荐，让超管行由现网行承载），或确认接受覆盖时显式加 `--allow-username-clash`（警告后同名行随 TRUNCATE 清除并以现网行覆盖）。`.env.production.example` 与 README 均已标注。
5. **OV 真实凭据**：`OPENVIKING_BASE_URL`/`OPENVIKING_ROOT_KEY` 真实值由部署者填入仓库外 env 文件；本机验收的占位 key 会恒得 502 信封（行为正确，见步 5）。
6. **前端构建产物**：部署机需执行 `pnpm install --frozen-lockfile && pnpm run build` 产出 `frontend/dist`（挂载形态交付，简报 §2 第 5 项；无前端镜像）。

### 5.2 边界声明

- 验收栈为 `ENVIRONMENT=dev` + 临时凭据（全环境变量注入、临时文件在仓库外并已删除）；`change-me` 模板值未在 prod 校验下实测（prod 校验逻辑见 `backend/app/config/validation.py`，非本任务改动面）。
- 对现网 OV 的观察仅限 5 个只读 GET 的响应码/信封形态（步 2=2、步 4=2、步 5=1）；未对现网做任何写操作。

## §6 非阻塞关切

1. **简报「五容器」计数与 §2 枚举不一致**：§2 枚举第 5 项为「卷」非容器——按枚举落地 4 服务容器 + 2 卷，验收以 4/4 healthy 记录（步 1）。未擅自增补第 5 容器（避免引入非必要镜像，简报 §4）。
2. **简报 §2.5 冒烟路径漂移**：`/api/v1/ov_overview/queue` 实拉不存在，取 `/api/v1/ov_overview/observer/{component}` 契约路径的 `queue` 组件（七组件之一），DEC-051 断言不受影响（M18 先例：路径以实拉为准）。
3. **contract-check 零改动的适配落点在 nginx**：脚本形态 `{base}/openapi.json` + `{base}/api/v1/...`（M18 §2）要求栈上同时可达两者——以 `deploy/nginx.conf` 放行 `location = /openapi.json` 解决（部署资产内决策，非脚本改动）；`/docs`/`/redoc` 未放行（SPA fallback 接管，需要时人工加 location 或直连 backend 容器内端口）。
4. **容器健康检查与 `/healthz` 语义解耦**：`/healthz` 配 root key 时每次 2 个外部 OV 请求，不宜作高频健康检查——健康检查改 `/openapi.json`（backend 直探 + nginx 代理链探）；代价是健康检查不再覆盖 DB 探针（DB 已有独立 pg_isready healthcheck，Redis 同理，覆盖面等价）。
5. **前端包管理器为 pnpm**：仓库根旧版 Dockerfile 的 `COPY frontend/package-lock.json + npm ci` 形态对本前端不成立（无 package-lock.json，有 pnpm-lock.yaml）；README 启动步骤用 `pnpm install --frozen-lockfile`。旧版根 Dockerfile/compose（SQLite 时代）不在本任务改动面，未触碰。
6. **DEMO_ENABLE 环境变量实为文档意图**：pydantic-settings `extra="ignore"` 会忽略该 env（实际开关为 Redis 系统参数，缺省 False）；compose 硬编码注入以对齐简报 §2 的字面要求并保留显式语义，演示模式关闭成立。
7. **backend 镜像 333MB**：`uv pip install --system` 形态无独立 venv 层可复用缩减；依赖安装层已按锁文件先 COPY 缓存（代码改动不触发重装）。若需进一步瘦身可改多阶段 venv 拷贝，收益约百 MB 级，未在本任务展开（简报未设镜像体积约束）。
8. **B 段自举对验收库做 DROP/CREATE**：`verify_fa_ddl_dual.py --pg-url` 会重建目标库（脚本自述行为）；M20 验收序列在其上跑搬迁，时序为「B 段自举 → 搬迁 → 全栈启动」，与 DEC-042a 自举口径一致；真实部署请勿将该脚本指向已落数据的库（脚本与 M19 §6 均有警示）。

## §7 提交清单

| 提交 | 内容 |
| --- | --- |
| `0f6ed41` | feat(deploy): 后端镜像构建文件——uv 装依赖 + FA 工厂入口非 root 运行 |
| `cc89788` | feat(deploy): Nginx 配置——/healthz 根路径透传、/api/v1 不 strip 反代、SPA fallback |
| `3f00217` | feat(deploy): docker compose 编排——4 服务容器 + 双卷，敏感值全环境变量注入 |
| `e794a35` | feat(deploy): 生产环境变量模板——敏感值 change-me 占位与填值纪律 |
| 随本报告 | docs(deploy): README 启动/搬迁衔接/边界 + 真机验收记录 + M20 报告 |

## 修复轮 1（评审 `task-M20-review.md`：Needs fixes，1 Important + 6 Minor；全部落地）

### I-1（Important，必修）：OV 请求预算计数更正——3 → 5

- **承认漏计**：验收步 4 contract-check 自带 healthz smoke（`contract-check.mjs:164` 无条件 `fetch ${base}/healthz`）计入预算——评审证据链核实无误（`health.py:84-114` 每次 /healthz = `GET /api/v1/debug/health` + `GET /health` 2 个 OV 外部请求；`client.py:296-308` root_client() 对非空 key 无本地短路）。本报告 §6-4 关切（healthz 每调用 2 个 OV 请求）与预算计数同源知识，后者漏用。
- **更正后计数：5 个**（步 2 healthz 探针 2 + 步 4 contract-check healthz smoke 2 + 步 5 observer 队列 1），恰卡 ≤5 预算上限；**contract-check 的 healthz smoke 计入预算，任何复跑将突破预算**。
- **落点**：报告 §0 状态行、§2.4 判定行（补计数说明）、§2.5 判定行、§4 执行确认、§5.2 边界声明、`deploy/README.md` 验收记录段——六处全部更正为 5 并列明细。验收结论与部署资产不受影响（评审同判定）。

### Minor 逐项处置

| 项 | 处置 |
| --- | --- |
| M-1 | `deploy/docker-compose.yml` redis command 显式追加 `--maxmemory-policy noeviction`（禁 allkeys-* 红线不再靠默认值隐式满足）；config 干跑渲染确认 `--maxmemory-policy` 进 redis 命令 |
| M-2 | backend `REDIS_HOST: redis` → `${REDIS_HOST:-redis}`（D4 拆分独立实例配置口显式留出）；config 干跑渲染确认模板未定义时回落 `redis` |
| M-3 | `.env.production.example` 开关节补注记：「ROOT_PATH（=/api/v1）与 DEMO_ENABLE（=false）已在 docker-compose.yml 定死，勿在本 env 文件设置」；compose 硬编码形态保持不变 |
| M-4 | `deploy/nginx.conf` `location = /healthz` 与 `location = /openapi.json` 各补 `proxy_http_version 1.1;`（与 `^~ /api/v1` 一致）；静态一致性（compose config 不校验 nginx.conf），另以 `nginx -t` 容器静态校验兜底（见下） |
| M-5 | `deploy/backend.Dockerfile` 头注补注记：upstream/ 参考树（约 37MB）仍在构建上下文内，仅增构建传输体积、无安全影响（COPY 范围限定 backend/，upstream 不进镜像） |
| M-6 | `deploy/README.md` §生产形态 补运维注记：`/openapi.json` 免鉴权放行使 162 paths 全量文档性暴露，生产可按需删除/注释该 location，contract-check 需要时临时打开 |

### 覆盖验证（修复纪律 1）

```
$ cd deploy && docker compose -f docker-compose.yml --env-file .env.production.example config --quiet; echo "CONFIG_DRYRUN_EXIT=$?"
CONFIG_DRYRUN_EXIT=0                       # M-1/M-2/M-3 触及 compose/env 解析 → exit 0 ✓

$ docker run --rm --add-host=backend:127.0.0.1 \
    -v deploy/nginx.conf:/etc/nginx/nginx.conf:ro nginx:1.27.4-alpine nginx -t
nginx: the configuration file /etc/nginx/nginx.conf syntax is ok
nginx: configuration file /etc/nginx/nginx.conf test is successful   # M-4 静态校验兜底 ✓
```

config 干跑同时渲染复核：redis 命令含 `--requirepass change-me-redis-password --maxmemory-policy noeviction`（M-1）、backend env `REDIS_HOST: redis`（M-2，模板未定义键回落默认值成立）。未复跑全栈验收（I-1 证实预算已卡 5 上限，不宜再耗现网 OV 请求；本轮改动均为配置显式化与文档更正，无运行时行为变化）。
