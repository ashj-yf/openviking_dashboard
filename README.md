# OpenViking Dashboard

OpenViking 多租户管理后台与用户看板。对接 OpenViking Admin API（v0.4.x，auth_mode=api_key），
实现租户（account）管理、租户内用户与 api_key 管理、用户数据看板（memories / skills /
resources / sessions）以及全局总览（console summary + observer）。

## 架构

```
┌────────────────────┐     /api/v1      ┌───────────────────────────┐  Admin/Data API (api_key)  ┌──────────────┐
│  Vue3 SPA (FA web) │  ──────────────▶ │  FastAPI 后端（FA 基座）    │ ─────────────────────────▶ │  OpenViking  │
│  Element Plus      │ ◀──────────────  │  + OV 插件六域 42 操作      │                            │  Server      │
└────────────────────┘                  │  PostgreSQL + Redis       │ ◀───────────────────────── │              │
                                        └───────────────────────────┘                            └──────────────┘
```

> 以下为 FA 迁移后的现行架构（历史版本的 React SPA / SQLite 形态已废弃）。

- **前端**：Vue 3 + TypeScript + Vite + Element Plus + pnpm + hash Router（`frontend/`，基于 FA web 定制）
- **后端**：FastAPI Admin v3.4.1 基座（system/monitor 模块 + JWT 会话）+ OpenViking 插件
  六域（`app/plugin/module_ov_*`：ov_user / ov_tenant / ov_credential / ov_browse /
  ov_overview / ov_audit），共 42 个 OV 操作
- **存储**：PostgreSQL（alembic 迁移）+ Redis（会话/缓存）；开发/单测默认 SQLite 双库兼容
- **部署**：`deploy/` 四服务容器编排（Nginx / Backend / PostgreSQL / Redis，前端静态只读挂载），
  入口 `deploy/README.md`；仓库根 `Dockerfile` 已废弃不可用，仅留历史参考
- **身份模型**（与 OpenViking 一致）：
  - `ROOT`：root api_key 仅保存在后端 `.env`，用于 `/api/v1/admin/*`（账户/用户/密钥管理）
  - `ACCOUNT ADMIN`：创建租户时 OpenViking 返回的账户管理员 key，由后端**加密落库**，
    用于代理该账户的数据面 API（root key 访问数据面会 403）
  - `USER`：普通用户 key，签发后仅在界面展示一次，不入库
- **双链路**：管理操作走 Admin API（root key）；用户数据看板走数据面 API（账户 admin key
  + `X-OpenViking-Account` / `X-OpenViking-User` 头）

## 目录结构

> 历史参考：以下为 FA 迁移前的旧布局，现行布局为 `backend/app/{core,modules,plugin,common,utils}`
> 与 `frontend/src/{api,components,layouts,router,stores,views,utils}`（FA web 结构）。

```
backend/
  app/
    core/          # 配置、数据库、JWT、加密、依赖注入
    models/        # SQLAlchemy 模型：后台用户、租户、OV 用户映射、密钥记录、审计
    schemas/       # Pydantic 请求/响应模型
    services/
      openviking/  # OpenViking HTTP 客户端（admin.py / data.py / system.py）
      *.py         # 业务服务层（auth / tenant / key / overview / audit）
    api/v1/        # 路由：auth / tenants / users / keys / browse / overview / audit
frontend/
  src/
    api/           # axios 实例与各模块接口
    layouts/       # 主框架（侧边栏 + 顶栏）
    pages/         # overview / tenants / users / audit / login
    router/        # 路由表与权限守卫
    types/         # 与后端 schemas 对应的 TS 类型
```

## 启动

> 历史参考：以下启动方式为旧形态；现行部署走 `deploy/docker-compose.yml`（见 `deploy/README.md`），
> 本地开发后端 `uv run uvicorn app:create_app --factory`，前端 `pnpm dev`。

后端：

```bash
cd backend
uv sync
cp .env.example .env   # 填入 OPENVIKING_BASE_URL / OPENVIKING_ROOT_KEY / JWT_SECRET
uv run uvicorn app.main:app --reload --port 8000
# 首次启动自动建表并创建默认管理员 admin / admin123（请立即修改密码）
# API 文档: http://127.0.0.1:8000/docs
```

前端：

```bash
cd frontend
npm install
npm run dev            # http://127.0.0.1:5173 ，/api 自动代理到 8000
```

## 本地开发

前端（`frontend/`，Node 22 + npm）：

```bash
cd frontend
npm install
npm run dev          # http://localhost:5173；默认启用 MSW 模拟接口，无需后端
npm test             # Vitest 全量用例
npm run build        # 类型检查 + 生产构建
```

- 连接真实后端开发：`VITE_MOCK=false npm run dev`，Vite 将 `/api` 与 `/healthz`
  代理到 `http://localhost:8000`（后端在 `backend/` 下 `uv run uvicorn app.main:app --reload`）。
- 契约：`contract/openapi.json` 是前后端并行期间的唯一契约源；后端接口变更后先更新快照，
  `npm run gen:api` 重新生成 TS 类型。后端合并后执行
  `npm run contract:check` 做真实 `/openapi.json` 子集核对（join 门禁）。

## 对接的 OpenViking 端点（v0.4.x OpenAPI 实测）

| 用途 | 方法 & 路径 |
| --- | --- |
| 账户列表 / 创建 | `GET/POST /api/v1/admin/accounts` |
| 账户详情 / 删除 | `GET/DELETE /api/v1/admin/accounts/{account_id}` |
| 账户配置 / 设置 | `GET/PATCH .../configuration`、`GET/PATCH .../settings` |
| 用户列表 / 注册 | `GET/POST .../users` |
| 用户删除 | `DELETE .../users/{user_id}` |
| 密钥（重）签发 | `POST .../users/{user_id}/key`（body: `{"seed": "..."} `，seed 可确定性重建） |
| 角色设置 | `PUT .../users/{user_id}/role` |
| 全局看板 | `GET /api/v1/console/dashboard/summary`、`/console/audit`、`/console/tokens` |
| 组件状态 | `GET /api/v1/observer/{queue,models,retrieval,system,vikingdb,filesystem,lock}` |
| 用户数据 | `/api/v1/skills`、`/api/v1/resources`、`/api/v1/sessions`、`/api/v1/fs/*`、`/api/v1/search/*` |

> 注意：root key 不能访问数据面 API（403）；数据面请求按账户自动隔离。
