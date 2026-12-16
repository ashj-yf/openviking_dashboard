# deploy/ —— OpenViking Dashboard（FA 迁移后）部署资产（OV 服务引入）

8 项部署资产 + 真机验收记录。拓扑：**Nginx / Backend / PostgreSQL / Redis / OpenViking**
五服务容器 + 持久化：PG（FA 主库 `openviking_dashboard` + OV 向量库 `openviking` 分库）/
Redis（OV 与 FA 共用单实例）/ `deploy/data/` bind mount（无命名卷）。OV 向量数据落
PG 独立库，队列/缓存/锁/协调挂 Redis DB 0（四挂载点全挂）。
OpenViking 服务端运行在本编排内（官方 `ghcr.io/volcengine/openviking` 基座派生镜像，
见 `openviking.Dockerfile`），backend 经
`OPENVIKING_BASE_URL`（默认 `http://openviking:1933`）内网直连；需指向外部现网 OV
时经 env 覆写 BASE_URL（注意：覆写后本编排 `openviking` 服务仍会无条件启动、仍需
`deploy/data/openviking/ov.conf` 就位并通过健康检查——backend `depends_on` 硬依赖
其 healthy；root key 同值约束相应变为与外部 OV 一致）。

## 资产清单

| 文件 | 说明 |
| --- | --- |
| `docker-compose.yml` | 5 服务 + 内网；全 bind mount 无命名卷；全部敏感值经 `--env-file`/进程环境注入（`${VAR:?}` 硬校验） |
| `backend.Dockerfile` | 后端镜像：uv 装依赖（Tsinghua 源）+ `uvicorn "app:create_app" --factory`（容器内 8001，FA 惯例） |
| `nginx.conf` | `location = /healthz` 根路径精确透传（C1）+ `location ^~ /api/v1` 不 strip 前缀反代 + SPA fallback + 静态缓存 |
| `nginx.Dockerfile` | nginx 镜像多阶段构建：node 阶段 `pnpm --frozen-lockfile` + `vite build` 产出前端 → COPY 进 nginx 运行时（「构建即全量」：无宿主机人工前置构建） |
| `openviking.Dockerfile` | OV 派生镜像：官方基座 + psycopg2（官方基座 v0.5.5 实测已含 psycopg2-binary 2.9.12；派生层 ensurepip+安装为显式版本规格锁定 `>=2.9,<3` 与基座回归兜底——基座 venv 无 pip，ensurepip 必要） |
| `postgres-init/` | OV 向量库 init SQL：建独立库 `openviking` + vector 扩展，仅空数据目录首启执行 |
| `.env.production.example` | 环境变量模板（敏感值全部 change-me 占位） |
| `README.md` | 本文件 |

## 前缀形态（关键约定，M18 评审遗留项）

- FA 后端 OpenAPI paths **无前缀**（`/ov_user/me` 等）；运行期前缀由
  `settings.ROOT_PATH=/api/v1`（FastAPI `root_path`）承接；
- Nginx 对 `/api/v1` 反代时 `proxy_pass http://backend:8001;` **不带 URI**——
  前缀原样透传**不 strip**，由 backend 的 root_path 语义剥离；
- `/healthz` 保留根路径（红线 #5）：Nginx `location = /healthz` 精确透传，不经 `/api/v1`；
- `location = /openapi.json` 放行：contract-check（join 门禁）的快照拉取点形如
  `{base}/openapi.json`，放行它才能对栈零改动跑 `frontend/scripts/contract-check.mjs`。

## 启动步骤

```bash
# 0) 前置：Docker + Compose。前端产物由 nginx 镜像构建阶段自动产出
#    （deploy/nginx.Dockerfile 多阶段构建）——「构建即全量」：
#    up -d --build 一条命令完成全栈构建与启动，无需宿主机构建前端。

# 0.5) OV 服务端配置：在宿主机准备 deploy/data/openviking/ov.conf（bind mount 进
#      容器 /app/.openviking/ov.conf，容器以官方默认读取该路径）。完整骨架如下
#      （与本地 deploy/data/openviking/ov.conf 同形；其余段用官方默认，完整模板见
#      OV 仓库 examples/ov.conf.example）；
#      **server.root_api_key 必须与 env 的 OPENVIKING_ROOT_KEY 同值**：
```

```json
{
  "server": {"port": 1933, "root_api_key": "<与 OPENVIKING_ROOT_KEY 同值>"},
  "storage": {
    "vectordb": {
      "backend": "pgvector",
      "name": "context",
      "distance_metric": "cosine",
      "dimension": 1024,
      "pgvector": {"dsn_env": "OV_POSTGRES_DSN", "index_type": "flat"}
    },
    "agfs": {
      "backend": "local",
      "queuefs": {"backend": "cache"},
      "cachefs": {"backend": "cache"},
      "pathlock": {"provider": "cache"},
      "coordination": {"provider": "cache"}
    }
  },
  "cache": {
    "provider": "redis",
    "params": {
      "mode": "standalone",
      "endpoints": ["redis://redis:6379"],
      "password_env": "REDIS_PASSWORD",
      "db": 0
    }
  },
  "embedding": {"dense": {"provider": "volcengine", "model": "<模型名>",
                "api_key": "<ark api key>", "api_base": "https://ark.cn-beijing.volces.com/api/v3",
                "dimension": 1024}},
  "vlm": {"provider": "volcengine", "model": "<模型名>", "api_key": "<ark api key>",
          "api_base": "https://ark.cn-beijing.volces.com/api/v3"}
}
```

注记：`index_type` 官方默认 `flat`（数据量上量后可切 `hnsw`，dimension ≤ 2000）；
`db: 0` 为 D4 裁决 OV 侧 DB 落位（FA 用 DB 1）；expiry 分布式调度未启用（单副本
YAGNI，启用需派生镜像追加装 `redis` 包 + conf 开启
`memory.session_auto_commit.idle_backend` 或 `compile_api.scheduler_enabled`）。

```bash
# 1) 准备环境变量：复制模板到仓库外安全位置并填真实值（任何真实密钥不得进 git）
cp deploy/.env.production.example ~/secrets/openviking_dashboard.env   # 逐项替换 change-me

# 2) 起栈（唯一对外端口默认 18080（HTTP，仅回环），可用 openviking_dashboard_HTTP_PORT 覆写；
#    宿主机 80/8000 常被占用，默认位已避让）
docker compose -f deploy/docker-compose.yml --env-file ~/secrets/openviking_dashboard.env up -d --build

# 3) 就绪验证：五服务 healthy 后（compose ps），透传探活
curl http://localhost:18080/healthz     # 200 + {"status","db","openviking","version"} 四键

# 4) 登录（form-data，与 M18 contract-check 同形态）
curl -s -X POST http://localhost:18080/api/v1/system/auth/login \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  -d 'username=<FIRST_ADMIN_USERNAME>&password=<FIRST_ADMIN_PASSWORD>'
```

## M19 搬迁衔接（真实部署 / 验收通用）

目标库建议为**空库**；搬迁按 **M19 报告 §6** 指引执行（入口
`backend/scripts/migrate_legacy_sqlite_to_pg.py`，映射文档
`backend/scripts/legacy-migration-map.md`）：

1. 空库 schema 自举：启动一次应用（compose 起 backend 即自动走 create_all + stamp head，
   DEC-042a 官方空库路径），或搬迁命令加 `--setup-schema`；**不要对空库直接
   `alembic upgrade head`**（M19 §1-A 实证硬失败）；
2. 搬迁（PG 已不对宿主机发布端口，统一容器内 exec 形态）：
   `docker compose -f deploy/docker-compose.yml cp <现网副本.db> backend:/tmp/legacy.db`
   然后
   `docker compose -f deploy/docker-compose.yml exec -e M19_CRYPTO_SECRET=<现网旧 .env 的 SECRET_KEY 原值> \
     backend uv run python scripts/migrate_legacy_sqlite_to_pg.py \
     --source /tmp/legacy.db --target postgresql+asyncpg://<user>:<pass>@postgres:5432/<POSTGRES_DB> \
     [--dry-run | --replace | --verify]`；
3. `OV_CRYPTO_SECRET` 与搬迁验证口令**同为现网旧 `.env` 的 SECRET_KEY 原值**（零重加密兼容）；
4. **username 冲突**（M19 §6.4）：现网 `admin` 与 `FIRST_ADMIN_USERNAME` 同名时搬迁默认中止——
   部署时超管名必须与现网错开（推荐），或确认覆盖后加 `--allow-username-clash`；
5. 搬迁后重启 backend（`docker compose ... restart backend`）完成种子导入、超管同步
   （`sync_env_admin`）与 OV 角色对账（M9）；随后用前端登录验证 migrated 账号。

## 真实部署边界（验收数据形态 Ruling，简报 §1）

- M20 真机验收用 **FA 种子 + M19 合成搬迁数据**（seed=20261213）近似验收；
  **真实现网库的正式搬迁由用户在真实部署环境按 M19 报告 §6 执行**——本机验收
  不代表真库搬迁已完成；
- OV 运行在本编排内（openviking 服务）：服务端配置经 `deploy/data/openviking/ov.conf`
  （bind mount）提供；`OPENVIKING_BASE_URL` 默认 `http://openviking:1933`，指向外部
  现网 OV 时 env 覆写——但本编排 `openviking` 服务仍会无条件启动且 backend
  `depends_on` 要求其 healthy（纯外部 OV 形态需另行引入 compose profiles，当前不支持）；
  root key 同值约束相应变为与外部 OV 一致；OV 侧 401 → FA 返回 502 信封
  （DEC-051，防前端无限刷新循环）不变；
- Redis 为 **OV 与 FA 共用单实例**（D4 裁决）：FA 用 DB 1（`REDIS_DB_NAME=1`）
  + `ov_dash:` 前缀，OV 用 DB 0——OV 四挂载点（QueueFS/CacheFS/PathLock/Coordination）
  全走 `cache.provider=redis`；Redis 开 AOF（everysec）；淘汰策略保持 `noeviction`
  （D4 禁 allkeys-*；OV 大规模生产要求 volatile-lru，单副本小栈 noeviction 更保守
  ——内存满宁可报错不静默驱逐）；

### Redis 容量兜底与监控（D-05）

- **容量兜底**：`redis.command` 以 `--maxmemory "${REDIS_MAXMEMORY:-512mb}"` 设定上限，
  默认 `512mb`（宿主机 env / `.env.production.example` 的 `REDIS_MAXMEMORY=512mb` 可覆盖）；
  512mb 只是默认兜底，可按宿主机内存与 OV 规模调高。
- **容量隔离边界**：OV（DB 0）与 FA（DB 1 + `ov_dash:` 前缀）共用单实例，
  **共用 DB0/DB1 逻辑隔离不等于容量隔离**——`maxmemory` 约束的是两库总量，
  OV 队列/锁增长会挤占 FA 会话余量（反之亦然）。
- **策略固定 `noeviction`**：禁止改成 `allkeys-*` 淘汰策略（allkeys 前缀淘汰会静默驱逐
  OV 队列/锁或 FA 会话）；noeviction 下内存满时新写入会 OOM 报错而不是静默驱逐。
- **监控命令与阈值**（排障/巡检走 `docker compose exec`，Redis 不发布宿主机端口）：
  - `docker compose -f deploy/docker-compose.yml exec redis redis-cli -a "$REDIS_PASSWORD" info memory`
    —— 看 `used_memory / maxmemory`，**`>75%` 告警、`>85%` 严重**；
  - `docker compose -f deploy/docker-compose.yml exec redis redis-cli -a "$REDIS_PASSWORD" info stats`
    —— 看 `evicted_keys`，应为 **0**（非 0 说明策略被改坏，出现静默驱逐）。
- **扩容/拆分路径**：持续超阈值优先调高 `REDIS_MAXMEMORY`（确认宿主机余量）；
  仍不够再按 `REDIS_HOST` 留口拆分独立实例（OV 与 FA 各用独立 Redis，配置侧已保留
  `REDIS_HOST` 覆写位），拆分后各自独立设 `maxmemory` 与监控阈值。
- 容器健康检查用 `/openapi.json` 而**不是** `/healthz`：`/healthz` 每次调用会对 OV
  发真实探针（配了 root key 时一次两个请求）；OV 已在本编排内、探针不构成外部压力，
  但低频原则保留该形态；`/healthz` 只作显式探活（人工/外部监控），不作高频健康检查；
- **OV 对接存量切换路径**（存量部署接入本编排 PG/Redis 形态前逐条核对）：
  ① 数据目录非空的既有部署换 `pgvector/pgvector:pg16` 后 init 不重跑——手动执行
  `docker compose -f deploy/docker-compose.yml exec postgres sh -c 'psql -U "$POSTGRES_USER" -c "CREATE DATABASE openviking"'`
  与 `docker compose -f deploy/docker-compose.yml exec postgres sh -c 'psql -U "$POSTGRES_USER" -d openviking -c "CREATE EXTENSION IF NOT EXISTS vector"'`；
  ② OV 原本地 vectordb 数据（`deploy/data/openviking/data`）切换后弃用不迁移，
  存量数据需迁移时走 OV 官方迁移工具另行处理；
  ③ `POSTGRES_PASSWORD` 含空格等特殊字符时 `OV_POSTGRES_DSN`（libpq keyword/value
  形态）需按 libpq 引号规则书写；
  ④ Redis 由纯 RDB 切换为 AOF（`--appendonly yes`）后，Redis 7 启动优先加载 AOF
  ——存量部署 `deploy/data/redis` 若已有 `dump.rdb` 数据集，就地升级不会被加载；
  处置：接受该数据集丢弃（FA 会话/缓存级，重新登录即可）或在升级前经运行时
  `CONFIG SET appendonly yes` 完成 AOF 重写后再重启。

## 生产形态（ENVIRONMENT=prod）注意事项

- prod 下 `CustomHTTPSRedirectMiddleware` 强制 https：**必须边缘 TLS 终结**（nginx
  加 443 server 块并传 `X-Forwarded-Proto`，可参考 `upstream/fastapiadmin-v3.4.1/docker/nginx/`）
  ，否则纯 HTTP 访问全量 301；
- prod 下启动校验（`backend/app/config/validation.py`）要求：`FIRST_ADMIN_*` 成对、
  `SECRET_KEY`/`OV_CRYPTO_SECRET` 非示例值、`OPENVIKING_ROOT_KEY` 非空——
  本目录模板的 change-me 占位值必须全部替换；
- `CAPTCHA_ENABLE` 生产保持 true（默认）；验收/自动化联调注入 `false` 过滑块。
- `/openapi.json` 免鉴权放行（contract-check 对栈拉取点）使后端 162 paths 全量文档性
  暴露：生产可按需在 nginx 删除/注释 `location = /openapi.json` 关闭，contract-check
  需要时临时打开（评审 M-6 运维注记）。

## bind mount 与宿主机目录属主

- 全部持久化走宿主机目录 bind mount（`deploy/data/{postgres,redis,openviking}`），
  compose 不定义任何命名卷；`docker compose down` 不删数据，重置需手动删除目录；
- macOS / Docker Desktop 开箱即用；Linux 生产部署若容器内写挂载点报 EACCES，
  将宿主机目录属主对齐容器内运行用户（redis:7-alpine 为 uid 999：
  `sudo chown -R 999:999 deploy/data/redis`；postgres 镜像 entrypoint 会自举
  chown 一般无需干预；OV 以镜像默认用户运行，首次部署核对容器日志）；
- `deploy/data/` 已被仓库根 .gitignore（`data/` 规则）覆盖，运行时数据不会进 git；
- `deploy/postgres-init/` 为只读脚本挂载（:ro），无属主处理需求。

## 真机验收记录（M20.2，2026-12-13）

验收环境：本机 compose 全栈（`ENVIRONMENT=dev` + 临时值环境变量注入，验收后 `down -v`
清栈不留驻）；验收数据 = FA 种子 + M19 合成搬迁数据（seed=20261213，按 M19 报告 §6
指引三步执行）。OV 服务端用现网地址（环境变量注入，不落盘/不进 git），全程对现网
OV 共 **5 个只读请求**（恰卡 ≤5 预算上限；明细：步 2 healthz 探针 2 + 步 4
contract-check 自带 healthz smoke 2 + 步 5 observer 队列 1——评审 I-1 更正，原报
3 个系漏计步 4；contract-check 的 healthz smoke 计入预算，任何复跑将突破预算）。

数据准备（M19 §6 三步 + B 段自举）：

```
B 段｜自举路径终验（README 迁移约定 #1 + DEC-042a：create_all + stamp head）
[pg] 目标库已重建（fresh）：openviking_dashboard
[pg] create_all + stamp head 完成
[version] alembic_version: pg=b7c3e9f2a8d1 / sqlite=b7c3e9f2a8d1  ✓ 一致
[tables] sqlite=24 表 / pg=24 表  ✓ 集合一致
== B 段｜双库自举终验对账 总结果: PASS ==

== M19 搬迁（dry-run，不写库）==
  tenants            22 → tenants            22
  dashboard_users    26 → sys_user           26
                      → ov_user_profile    26（一拆二，FA 新表不保留现网 id）
  key_records        24 → key_records        24（dashboard_user_id→user_id，DEC-035）
  audit_logs         26 → audit_logs         26（tenant_id 按 DEC-033 派生）
  ldap_config        3 → （跳过，D6 裁决不迁；仅计数留痕）
audit_logs.tenant_id 派生成功行: 23/26（其余 NULL：操作者无团队或为空）

写入完成（单事务），目标行数: tenants 22 / sys_user 26 / ov_user_profile 26 /
key_records 24 / audit_logs 26 → [OK] 搬迁完成

[1] 行数比对（5 表逐行 ✓）  [2] 外键/约束校验（FK convalidated 8/8、孤儿行 0 ✓）
[3] 密文可解比对（18 行可解 18、解密失败 0 ✓）
== verify 总结果: PASS ==
```

验收 6 步（每步输出摘要；完整原样粘贴见
`.superpowers/sdd/2026-12-11-fa-migration/task-M20-report.md` §2）：

1. `docker compose -f deploy/docker-compose.yml up -d --build` → 四容器全部 Up 且
   healthy（postgres/redis/backend 依次 Healthy，nginx 经代理链路探活 Healthy）；
   backend 启动日志：`alembic upgrade head`（无操作）+ 种子写入 + `已按 .env 配置
   创建超管账号 openviking_dashboard_root` + `OV 权限对账完成：角色 +2、菜单 +23、授权 +20`。
2. `curl http://localhost:18080/healthz` → `HTTP 200`，
   `{"status":"degraded","db":true,"openviking":false,"version":null}`——根路径精确
   透传（C1）；`degraded` 为占位 root key 下 OV 探针降级的合法态，`db=true`。
3. 登录 → /me（经 Nginx）：`POST /api/v1/system/auth/login`（form-data）→
   `success=true code=0` 信封 `data.access_token`；`GET /api/v1/ov_user/me`（Bearer）
   → `HTTP 200`、信封 `data.username=openviking_dashboard_root`、`is_env_admin=true`。
4. contract-check 对栈（**脚本零改动**，base=`http://localhost:18080`）：
   paths/schemas/三段 smoke 全过，退出码 0。
5. OV 域冒烟：带 token `GET /api/v1/ov_overview/observer/queue`（占位 root key）→
   `HTTP 502`，信封 `{"code":502,...,"data":{"ov_status":401},"status_code":502,
   "success":false}`——DEC-051（OV 401 → FA 502，防前端无限刷新循环）精确命中。
6. `docker compose -f deploy/docker-compose.yml down -v` → 容器/卷/网络全部移除，
   本机无 openviking_dashboard 残留（既有 `openviking_dashboard-dev-pg` 为其他任务容器，未触碰）。

已知边界：真实现网库的正式搬迁按 M19 报告 §6 在真实部署环境执行（本机验收为
FA 种子 + 合成搬迁数据的近似验收，不代表真库搬迁已完成）；OV 运行在本编排内
（如需外部 OV 经 env 覆写 BASE_URL）；Redis 为 OV 与 FA 共用单实例拓扑（FA DB 1 / OV DB 0）。

## 真机验收记录（OV 引入，2026-12-14）

验收环境：本机 compose 全栈（`ENVIRONMENT=dev` + 临时值环境变量注入，验收后
`down` + 手动删除 `deploy/data/`，清栈不留驻）；OV 服务端首次运行在本编排内
（`ghcr.io/volcengine/openviking:v0.5.5`，验收 conf 的 `root_api_key` 与 env
`OPENVIKING_ROOT_KEY` 同值注入，embedding/vlm 用占位 key）。

验收 7 步（每步输出摘要）：

1. 前置：`frontend/dist` 现场构建产出；`docker pull ghcr.io/volcengine/openviking:v0.5.5` 成功。
2. 起栈 `up -d --build`：postgres / redis / openviking 依次 Healthy（OV 直达 Healthy，
   无 pending 503——conf 已就位）→ backend Healthy → nginx Started，五容器全 Up。
3. 拓扑断言（compose ps）：五容器 running + healthy；Ports 列**仅 nginx 行**有
   `127.0.0.1:18080->80/tcp`，postgres/redis/openviking/backend 仅内部 EXPOSE
   （8001/1933/5432/6379 tcp，无宿主机发布）——端口纪律精确命中。
4. `curl /healthz` → `HTTP 200`，`{"status":"ok","db":true,"openviking":true,"version":"v0.5.5"}`
   ——OV 探针在本编排内真实可达，`ok`（对比 M20.2 外部 OV 占位 key 的 `degraded`）。
5. 登录（form-data）→ Bearer `GET /api/v1/ov_overview/observer/queue` → **HTTP 200**
   信封 `code=0`，OV 队列状态真实返回（**对比 M20.2 外部 OV 形态同接口 502**——
   OV 进编排后 OV 域接口由"占位降级"变为真实打通，本断言为本次变更核心新验证点）。
6. bind mount 落盘：`deploy/data/postgres`（PG 数据文件齐全）/ `deploy/data/redis`
   （exec SET+SAVE 后 dump.rdb 落宿主机）/ `deploy/data/openviking`（ov.conf + data/）
   三目录实证；`git status --porcelain deploy/data` 为空（根 .gitignore `data/` 规则生效）。
7. 清栈 `down` + `rm -rf deploy/data`：容器/网络全部移除、无容器残留、数据目录清理完毕。

已知边界：本机为 macOS / Docker Desktop（bind mount 开箱即用）；Linux 生产部署的
挂载属主问题按 §bind mount 与宿主机目录属主 指引处理（本机未触发 EACCES）；
OV conf 的 embedding/vlm 为占位 key（/health 与队列探针不依赖其联通，生产部署按
§启动步骤 0.5 填真实值）。

## 真机验收记录（OV 对接 PG/Redis，2026-12-15）

验收环境：本机 compose 全栈（`ENVIRONMENT=dev` + 临时值环境变量注入，验收后
`down` + 手动删除 `deploy/data/{postgres,redis,openviking/data}`，清栈不留驻；
本地 `ov.conf` 保留）。ov.conf 按 §启动步骤 0.5 骨架全量落位：`server.root_api_key`
与 env `OPENVIKING_ROOT_KEY` 同值注入，embedding/vlm 占位 key。

验收六组断言（每步输出摘要）：

1. 拓扑（compose ps）：`up -d --build` 三镜像构建成功（backend / nginx 含前端多阶段 /
   openviking 派生）→ 五容器全 Up (healthy)；Ports 列**仅 nginx 行**有
   `127.0.0.1:18080->80/tcp`，postgres/redis/openviking/backend 仅内部 EXPOSE
   （8001/1933/5432/6379，无宿主机发布）——端口纪律命中；openviking 直达 Healthy
   （conf 通过官方启动校验，storage/cache 段生效）。
2. PG 独立库（exec psql -d openviking）：`SELECT extname … 'vector'` → 1 行；
   `\dt` → 3 张 OV 表（`_ov_collection_meta` / `_ov_index_context` / `context`）
   ——postgres-init 首启自举实证。
3. OV 派生镜像（exec python）：`psycopg2 2.9.12`（规格 `>=2.9,<3`，pgvector 驱动在位）。
4. Redis AOF（INFO persistence）：`aof_enabled:1`、`aof_last_write_status:ok`；
   `deploy/data/redis/appendonlydir/` 落 `appendonly.aof.1.base.rdb` / `.incr.aof` /
   `.manifest` 三文件（宿主机 bind mount 实证）。
5. Redis DB 0 keyspace（INFO keyspace）：`db0:keys=42,expires=8`（OV 侧队列/锁真实
   落位——OV 首启内部任务已入队，队列写入探针兜底未触发）；`db1:keys=19`（FA 侧
   惰性写，不作为断言条件）。
6. 业务三连：`GET /healthz` → 200 `{"status":"ok","db":true,"openviking":true,
   "version":"v0.5.5"}`；登录（form-data）→ `success=true, code=0`；Bearer
   `GET /api/v1/ov_overview/observer/queue` → HTTP 200 `code=0`，OV 队列表格真实返回
   （Embedding 队列 Errors=5 系占位 key 所致，见已知边界）。

清栈：`down` + 删 `deploy/data/{postgres,redis,openviking/data}`——五容器与网络全移除、
无 `openviking_dashboard` 残留容器；本地 `ov.conf` 保留（gitignored，不进任何提交）。

已知边界：embedding/vlm 为占位 key——OV 首启内部索引任务的 Embedding 解析允许失败
（队列 Errors/Requeued 列即来源于此），本验收断言点仅在任务记录落 redis DB 0 与
OV 域接口真实打通，不依赖解析成功；生产部署按 §启动步骤 0.5 填真实值。
