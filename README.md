# OpenViking Dashboard

OpenViking 多租户管理后台与用户数据看板。后端基于 FastAPIAdmin（FA）基座，前端为 FA web
形态的 Vue3 单页应用，对接 OpenViking Admin API / Data API（api_key 认证），实现租户
（account）管理、租户内用户与 API Key 管理、用户数据看板与全局总览审计。

## 项目定位

- **租户管理**：OpenViking 账户的创建、详情、配置/设置读取、删除
- **用户与密钥**：账户内用户注册、角色变更、密钥（重）签发（seed 可确定性重建）；账户
  admin key 由后端加密落库，普通用户 key 仅签发时展示一次
- **用户数据看板**：skills、sessions（含 context / tool-results）、资源文件树（`viking://`，
  资源根 `viking://resources`）、内容读取与下载、语义检索（find / grep / glob）
- **全局总览**：console dashboard summary、token 用量、context commits、observer 组件状态
- **审计**：OV 控制台审计接入 + 后端自身操作审计落库
- **基座能力**（FastAPIAdmin）：后台用户/角色/菜单、系统监控、JWT 会话、验证码、首个超管
  经 `FIRST_ADMIN_USERNAME` / `FIRST_ADMIN_PASSWORD` 注入（项目不提供任何默认口令）

## 架构总览

```
浏览器
  │ HTTP —— 唯一对外端口：compose 部署默认 127.0.0.1:18080；本地开发为 Vite :5173 代理
  ▼
Nginx —— Vue3 SPA 静态托管（frontend/dist 只读挂载）
  ├── /api/v1 反代 backend:8001（proxy_pass 不带 URI：前缀透传，backend 按 root_path 剥离）
  ├── /healthz 根路径精确透传（探活返回 status / db / openviking / version 四键）
  └── /openapi.json 放行（contract-check join 门禁的拉取点）
  ▼
FastAPI 后端（FastAPIAdmin 基座 + OV 插件）
  ├── PostgreSQL —— 业务库（alembic 迁移；开发/单测兼容 SQLite 双库）
  ├── Redis —— 会话/缓存（FA 用 DB 1 + ov_dash: 键前缀，OV 用 DB 0，共用单实例）
  └──▶ OpenViking Server —— Admin API（root key）+ Data API（账户 key）
       （默认运行在编排内 openviking 服务 :1933，可经 env 覆写 BASE_URL 指向外部现网）
```

- **前端**：Vue 3 + TypeScript + Vite + Element Plus + pnpm + hash Router（`frontend/`，
  基于 FA web 定制）
- **后端**：FastAPIAdmin v3.4.1 基座（system / monitor 模块、JWT 会话、统一响应信封）
  + OpenViking 插件：六业务域 `module_ov_{tenant,user,credential,browse,overview,audit}`
  （controller / service / model / schema 分层）+ `module_ov_openviking`（OV HTTP 客户端
  基座：admin / data / system 三面 + 认证约定、OV 错误映射、测试注入缝）
- **存储**：PostgreSQL（生产，alembic 迁移）+ Redis（会话/缓存）；开发/单测默认 SQLite
  双库兼容，双方言迁移门禁见 `backend/README.md`
- **部署**：`deploy/` 五服务容器编排（Nginx / Backend / PostgreSQL / Redis / OpenViking），
  全量 bind mount、无命名卷——详见 `deploy/README.md`

## 目录速览

```
backend/
  main.py                 # CLI 入口：run 启动 / revision 生成迁移 / upgrade 应用迁移
  env/                    # 环境配置（.env.example → .env.dev）
  app/
    core/                 # 数据库、安全、中间件等核心设施
    config/               # 配置加载与启动校验（validation.py）
    modules/              # FA 基座模块：system（用户/角色/菜单）· monitor · common
    plugin/               # OV 二开插件
      module_ov_{tenant,user,credential,browse,overview,audit}
                          #   六业务域（controller / service / model / schema 分层）
      module_ov_openviking/
                          #   OV HTTP 客户端基座（admin / data / system / client）
    api/v1/routers.py     # 路由装配（按域分组聚合各模块路由）
    alembic/              # 迁移（空库走启动自举，约定见 backend/README.md）
    scripts/              # 初始化与搬迁脚本（含 legacy SQLite → PG 搬迁工具）
  tests/                  # pytest（按 ov_* 域分组 + 双方言迁移回归）
frontend/
  contract/openapi.json   # 契约快照（join 门禁基准）
  scripts/                # generate-api.mjs（TS 类型生成）· contract-check.mjs（join 门禁）
  src/
    api/                  # axios 模块（module_system / module_monitor / ov/*）
                          #   + generated/（契约生成的 TS 类型）
    views/                # 页面：ov/{tenant,user,credential,browse,overview,audit,change-password} 等
    store/                # Pinia（app / user / menu / dict / setting 等）
    router/ layouts/ components/ locales/ mock/
deploy/
  docker-compose.yml      # 五服务编排（postgres / redis / openviking / backend / nginx）
  backend.Dockerfile · nginx.conf · .env.production.example
  README.md               # 部署主文档（启动步骤 / env / 搬迁 / 真机验收记录）
docs/superpowers/         # 设计文档与任务报告（specs / plans / sdd）
```

## 快速启动

### 后端（`backend/`，Python 3.12+，uv）

```bash
cd backend
uv sync                                 # PG / SQLite 驱动已含核心依赖，无需 extra
cp env/.env.example env/.env.dev        # 填 PostgreSQL / Redis 连接（先建好空库）
uv run main.py run --env=dev            # 默认 127.0.0.1:8001
# API 文档：http://127.0.0.1:8001/docs
```

- 首次启动自动建表 + 写入种子数据，并按 `FIRST_ADMIN_USERNAME` / `FIRST_ADMIN_PASSWORD`
  创建首个超管（生产启动校验强制非示例值，项目不提供任何默认口令）。
- **空库不要直接执行 `upgrade head`**：启动一次应用即完成自举（create_all + stamp head），
  缘由与完整迁移约定见 `backend/README.md`。

### 前端（`frontend/`，Node ≥ 20.19，pnpm）

```bash
cd frontend
pnpm install --frozen-lockfile          # 包管理器锁定为 pnpm（packageManager 字段）
cp .env.development.example .env.development
pnpm dev                                # http://localhost:5173
```

- dev 模式将 `/api` 与 `/healthz` 代理到 `VITE_API_BASE_URL`——注意与后端 `SERVER_PORT`
  对齐（后端默认 8001，示例文件中的 8000 为占位值）。

## 测试与契约门禁

```bash
# 后端（backend/ 下）
uv run pytest -q                # 全量用例（含双方言迁移回归 tests/test_m3_migration_dialects.py）

# 前端（frontend/ 下）
pnpm test                       # Vitest 全量用例
pnpm ts:check                   # vue-tsc 类型检查
pnpm lint                       # eslint + prettier + stylelint
```

契约工作流（前后端并行开发的对齐机制）：

1. `frontend/contract/openapi.json` 为唯一契约快照源，后端接口变更后先更新快照；
2. `node scripts/generate-api.mjs` 重新生成 `src/api/generated/api.generated.ts`
   （信封 `Envelope<T>` / Params / Request / Data 类型，幂等输出，快照 sha256 写入文件头）；
3. 后端合入后执行 `pnpm contract:check`：以快照为真实后端 `/openapi.json` 的**子集**
   做核对 + 三段 smoke（join 门禁；栈上经 Nginx `location = /openapi.json` 放行）。

## 身份模型与双链路

与 OpenViking 对齐的三级 key 模型：

| 角色 | 来源与存放 | 用途 |
| --- | --- | --- |
| ROOT | `OPENVIKING_ROOT_KEY` 仅存后端 env；编排内部署时必须与 OV conf `server.root_api_key` 同值 | `/admin/*` 与 `/console/*` 管理操作；访问数据面返回 403 |
| ACCOUNT ADMIN | 创建租户时 OpenViking 返回的账户管理员 key，后端 Fernet 加密落库（`OV_CRYPTO_SECRET`） | 代理该账户的数据面 API |
| USER | 普通用户 key，签发后仅在界面展示一次，不入库 | 用户自持的数据面访问 |

- **双链路**：管理操作走 Admin API（root key）；用户数据看板走数据面 API（账户 admin key
  + `X-OpenViking-Account` / `X-OpenViking-User` 头，请求按账户自动隔离，非 ROOT 密钥不可跨账户检索）。
- **失败约定**：OV 侧 401 → 后端返回 502 信封（DEC-051，防前端无限刷新循环）。

## 对接的 OpenViking 端点

对照 `backend/app/plugin/module_ov_openviking/` 客户端实现整理（v0.4.x–v0.5.x OpenAPI 实测）。

管理面（root key，`Authorization: Bearer`，服务端亦接受 `X-API-Key`）：

| 用途 | 方法 & 路径 |
| --- | --- |
| 账户列表 / 创建 | `GET` / `POST /api/v1/admin/accounts` |
| 账户详情 / 删除 | `GET` / `DELETE /api/v1/admin/accounts/{account_id}` |
| 账户配置 / 设置读取 | `GET .../configuration` · `GET .../settings` |
| 账户用户列表 / 注册 | `GET` / `POST .../users`（注册即签发密钥，body 可带 `seed` / `user_config`） |
| 用户删除 | `DELETE .../users/{user_id}` |
| 角色变更 | `PUT .../users/{user_id}/role` |
| 密钥（重）签发 | `POST .../users/{user_id}/key`（`seed` 可确定性重建） |

控制台（root key）：

| 用途 | 方法 & 路径 |
| --- | --- |
| 全局总览 | `GET /api/v1/console/dashboard/summary` |
| 控制台审计 | `GET /api/v1/console/audit` |
| Token 用量 | `GET /api/v1/console/tokens` |
| Context Commits | `GET /api/v1/console/context-commits` |
| Observer 组件状态 | `GET /api/v1/observer/{component}` |
| 健康探针 | `GET /api/v1/debug/health` |

数据面（账户 admin key / 用户 key + `X-OpenViking-Account` / `X-OpenViking-User` 头）：

| 用途 | 方法 & 路径 |
| --- | --- |
| Skills | `GET /api/v1/skills` · `GET /api/v1/skills/{skill_name}` |
| Sessions | `GET /api/v1/sessions` · `GET /api/v1/sessions/{session_id}`（`/context` · `/tool-results`） |
| 资源文件系统 | `GET /api/v1/fs/{tree,ls,stat,attrs}` |
| 语义检索 | `POST /api/v1/search/{find,grep,glob}` |
| 内容读取 / 下载 | `GET /api/v1/content/read` · `GET /api/v1/content/download` |
| ACL | `GET /api/v1/acl` |

> root key 访问数据面返回 403；数据面请求按账户自动隔离。

## 部署与文档索引

- **部署主文档 `deploy/README.md`**：五服务编排启动步骤、`.env.production.example` 说明、
  OV conf 最小骨架（root key 同值约束）、SQLite → PG 搬迁指引（M19）、bind mount 属主、
  prod 形态注意事项与真机验收记录。
- **后端约定 `backend/README.md`**：目录结构、迁移命令与迁移约定、双方言验证、口令策略、
  FA 基线裁剪说明。
- **设计与任务报告 `docs/superpowers/`**（specs / plans / sdd）。
- 上游基座：FastAPIAdmin v3.4.1（裁剪范围见 `backend/README.md` 基线注记）。
