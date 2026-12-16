# OpenViking Dashboard - Backend

> **基线说明**：本目录由 FastapiAdmin v3.4.1 的 `backend/` 落盘而来，已裁剪 `app/modules/{ai,generator,ops,task}`、
> `app/plugin/module_example`、`app/core/ap_scheduler.py` 与代码生成模板；保留的 `app/modules/{system,monitor,common}`
> 与上游逐字节一致，OV 业务以 `app/plugin/module_ov_*` 插件形式挂载（`module_ov_tenant/user/credential/browse/overview/audit`
> 六业务域 + `module_ov_openviking` OV HTTP 客户端基座）。迁移方案见 `docs/superpowers/plans/2026-12-11-fastapiadmin-migration.md`。
>
> 下文已按本项目实际情况修订：AI / 代码生成 / 运维工具 / 定时任务（APScheduler）/ 对象存储 / 演示站点章节均不适用；
> 数据库支持 PostgreSQL（生产，配 pgvector 实例分库）与 SQLite（开发/单测），Redis 承担会话/缓存。
> **配置项与启动校验以 [`env/.env.example`](env/.env.example) 和 [`app/config/validation.py`](app/config/validation.py) 为准。**

基于 FastAPI 框架构建的企业级后端架构，为前端 Vue3 管理系统提供完整的 API 服务支持。

> **与仓库根文档的关系**：项目总览、一键前后端启动、演示账号、Docker 部署、架构图与默认端口等请以 [根目录 README.md](../README.md) 为准；**本文档**侧重 `backend/` 目录结构、迁移命令与后端开发约定。

## 技术栈

| 技术 | 版本 | 说明 |
|------|------|------|
| FastapiAdmin 基座 | v3.4.1 | 保留 `modules/{system,monitor,common}`，OV 业务走 `app/plugin/` |
| FastAPI | 0.138.2 | 现代 Web 框架（`app:create_app --factory`） |
| SQLAlchemy | 2.0.51 | ORM 框架（async） |
| Alembic | 1.18.4 | 数据库迁移工具 |
| Pydantic | 2.12.5+ | 数据验证与序列化 |
| redis-py | 7.1.0 | 会话/缓存存储（FA DB1 + `ov_dash:` 键前缀） |
| Uvicorn | 0.49.0 | ASGI 服务器 |
| PostgreSQL 驱动 | asyncpg 0.31.0 / psycopg 3.3.2 | 异步（`ASYNC_DB_URI`）与同步（`DB_URI`） |
| SQLite 驱动 | aiosqlite 0.22.1 | 开发/单测默认库 |
| httpx | 0.28.1 | OV 对接与测试 |
| cryptography | 50.0.0 | Fernet 加密（`OV_CRYPTO_SECRET`）：OV 用户 key 留存 |
| Python | >=3.12 | 运行环境（见 `pyproject.toml`） |
| pytest / ruff | 9.0.2 / 0.14.13 | 测试与静态检查（uv dev 组） |

## 项目结构

```txt
backend/
├── app/                     # 项目核心代码
│   ├── alembic/             # 数据库迁移管理
│   ├── api/                 # 路由装配层（routers.py 按域分组聚合各模块路由）
│   ├── modules/             # FA 基座模块（保留上游三模块）
│   │   ├── system/          #   系统管理（用户/角色/菜单/部门/字典/日志等）
│   │   ├── monitor/         #   系统监控（在线用户/服务器/缓存/操作日志）
│   │   └── common/          #   文件上传 / 公共能力
│   ├── common/              # 公共组件（常量、枚举、FA 响应信封）
│   ├── config/              # 配置加载与启动校验（setting.py / validation.py）
│   ├── core/                # 核心模块（数据库、Redis、安全、依赖注入、OV 身份桥接）
│   ├── plugin/              # OV 二开插件（对账注册表 ov_rbac.py）
│   │   ├── module_ov_tenant/     # 团队 = OV account
│   │   ├── module_ov_user/       # OV 用户开通/角色/密钥 + FA↔OV 桥接
│   │   ├── module_ov_credential/ # 我的凭证（揭示/复制/重签）
│   │   ├── module_ov_browse/     # 数据看板 15 操作
│   │   ├── module_ov_overview/   # 总览/observer/healthz
│   │   ├── module_ov_audit/      # 平台审计 + OV 审计
│   │   └── module_ov_openviking/ # OV HTTP 客户端基座（admin/data/system）
│   ├── scripts/             # 初始化与搬迁脚本（含 legacy SQLite → PG 迁移工具）
│   └── utils/               # 工具类（验证码、文件上传等）
├── tests/                   # pytest（按 ov_* 域分组 + 双方言迁移回归）
├── env/                     # 环境配置模板（.env.example → .env.dev/.env.prod）
├── logs/                    # 日志输出目录
├── sql/                     # SQL 初始化脚本
├── static/                  # 静态资源文件
├── main.py                  # CLI 入口（run 启动 / revision 生成迁移 / upgrade 应用迁移）
├── alembic.ini              # Alembic 迁移配置
├── requirements.txt         # 运行期依赖清单
├── pyproject.toml           # 项目配置（uv / ruff / pytest）
└── uv.lock                  # 锁定依赖（与 Docker 构建一致）
```

### 模块分层

每个业务模块采用统一的分层结构：

```txt
modules/<模块>/<子域>/
├── controller.py    # 控制器 - HTTP 请求处理
├── service.py       # 服务层 - 业务逻辑处理
├── crud.py          # 数据层 - 数据库操作
├── model.py         # ORM 模型 - 数据库表定义
├── schema.py        # Pydantic 模型 - 数据验证
└── param.py         # 参数模型 - 请求参数
```

分包理念（按业务竖切 vs 按技术层次分包）详见 [项目概述](https://service.fastapiadmin.com/guide/overview)。

## 快速开始

### 环境要求

- **Python**: >=3.12
- **数据库**: PostgreSQL（生产，推荐 pgvector:pg16 实例，FA 主库 `openviking_dashboard` 与 OV 向量库 `openviking` 分库） / SQLite（开发、单测默认，连接配置在 `env/.env.dev`；双方言兼容）
- **Redis**: 与 `.env.dev` 中配置一致（FA 默认 DB 1 + `ov_dash:` 前缀；与 OV 共用实例时 OV 用 DB 0）

### 第一次在本机跑起来

1. 复制 `env/.env.example` → `env/.env.dev`，填写数据库、Redis 等（先在 DB 中建好空库）。
2. 在 **`backend/` 目录下** 安装依赖：推荐 **`uv sync`**；或 `pip install -r requirements.txt`。
3. **启动**：`uv run main.py run --env=dev`（或 `python main.py run --env=dev`）。**首次启动会自动初始化数据库表与基础数据**，一般**无需**先执行 `upgrade`。接口文档示例：`http://127.0.0.1:8001/docs`（端口见 `.env.dev` 中 `SERVER_PORT`，默认 8001）。

### 测试命令

```bash
cd backend
uv run pytest -q                         # 全量用例（含双方言迁移回归）
uv run pytest -W error -q                # 零警告门禁
uv run pytest -q tests/test_m3_migration_dialects.py   # SQLite 双方言迁移回归
# PostgreSQL 方言复验（指向空的测试库）
TEST_DB_TYPE=postgres TEST_DB_HOST=... TEST_DB_PORT=5432 \
TEST_DB_USER=... TEST_DB_PASSWORD=... TEST_DB_NAME=... \
uv run pytest -q tests/test_m3_migration_dialects.py
uv run ruff check app/                   # 静态检查
```

### 数据库迁移命令（模型变更时使用）

日常**首次启动不必手动执行**；当你**修改了 ORM 模型**并需用 Alembic 管理结构变更时再使用：

```bash
# 生成迁移文件（模型变更后）
python main.py revision --env=dev
# 应用迁移
python main.py upgrade --env=dev

# 使用 uv 时
uv run main.py revision --env=dev
uv run main.py upgrade --env=dev
```

> **空库不要直接执行 `upgrade`**（根迁移面向 FastapiAdmin 旧库，空库直接执行会因对不存在的表做约束收敛而直接失败，并非建出孤儿表；新库一律走自举路径，依据 DEC-042a）：空库请启动一次应用完成自举，详见下方「迁移约定」。

### 安装依赖与启动服务

```bash
# 推荐使用 uv（与 pyproject.toml 一致）
uv sync
uv run main.py run --env=dev

# 或使用传统 pip / venv
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python main.py run --env=dev
```

### 代码格式化（ruff）

```bash
ruff check
ruff check --fix
ruff check --watch

# 使用 uv 时
uv run ruff check
uv run ruff check --fix
uv run ruff check --watch
```

## 迁移约定

本项目的库结构变更由 Alembic 管理，**SQLite（开发 / 单测）与 PostgreSQL（生产）必须同时通过**。

1. **空库一律通过启动一次应用完成自举。** 首次启动时 `InitializeData().init_db()` 按模型建全表，并把 Alembic 版本标记为 head。
   **不要对空库直接执行 `alembic upgrade head`**（即 `uv run main.py upgrade --env=dev`）：仓库随基座原样保留了两条上游迁移
   （`e082c18b2f01`、`a1b2c3d4e5f6`），它们面向的是 FastapiAdmin 的旧库，对空库直接执行会建出三张没有模型对应的 ops 表
   （`dbconsole_connection`、`ops_ssh_host`、`ops_ssh_snippet`）。新环境与容器初始化都走自举路径。
2. **两条上游迁移原样保留，不要修改它们的 DDL。** 根迁移除了建那三张 ops 表，还把 17 张表的审计列外键与索引收敛到当前模型
   （其中包含本项目保留的表）；第二条迁移建的 `sys_notice_read` 对应仍然保留的通知模型。
3. **OV 插件表的每次模型变更，随库提交一条 Alembic 迁移**（首条随 tenant 模型产生）。流程：改模型 →
   `uv run main.py revision --env=dev` 生成迁移文件 → 逐行审查自动生成的 DDL（SQLite 不支持部分 `ALTER`，走 batch 模式重建表）→
   迁移文件与模型变更放在同一个提交里。不提交空的占位迁移。
4. **每条迁移在两种方言上都验证后再提交。** 默认 `uv run pytest -q tests/test_m3_migration_dialects.py` 走 SQLite；
   再用 `TEST_DB_TYPE=postgres TEST_DB_HOST=… TEST_DB_PORT=… TEST_DB_USER=… TEST_DB_PASSWORD=… TEST_DB_NAME=…`
   指向一个**空的** PostgreSQL 库跑同一组用例（库被布局之后要复验「全新空库自举」，需换一个空库）。
5. **已有库的升级**走应用启动或 `uv run main.py upgrade --env=dev`。DEV 环境启动时若检测到模型与库有差异，会自动生成并应用迁移文件，
   提交前同样要审查。

回归测试：[`tests/test_m3_migration_dialects.py`](tests/test_m3_migration_dialects.py)（自举后版本为 head、模型与库零差异、
`env.py` 双方言约束、上游迁移未被改动）与上游自带的 [`tests/test_migrations.py`](tests/test_migrations.py)（autogenerate 零产出）。

## 用户导入的默认口令

「用户管理」页批量导入的用户，其初始口令取自配置项 `PASSWORD_IMPORT_DEFAULT`（导入逻辑随基座保留）：

- **未显式配置时，每次启动随机生成**，不保留任何固定默认值（上游默认是公开口令 `123456`，本项目不再提供）；
- 因此导入的用户**没有任何人能直接登录**：导入后由管理员在「用户管理」页用「重置密码」逐个下发口令；
- 确实需要固定默认口令时可以显式配置 `PASSWORD_IMPORT_DEFAULT`，但**生产环境的启动校验会拒绝公开口令**
  （`123456`、`admin123`、`password`，不区分大小写与首尾空白），配置了则应用拒绝启动。

## 后端约定（日期与序列化）

使用 **Pydantic v2** 与 **PostgreSQL（asyncpg）** 时：ORM 写入需要 Python 原生日期时间，JSON 输出需要可序列化字符串。

- 自定义 `DateStr` / `TimeStr` / `DateTimeStr`（`app/core/validator.py`）使用 **`PlainSerializer(..., when_used='json')`**
- `model_dump(mode='python')` 供 ORM 使用原生类型；JSON / Redis 使用 `model_dump(mode='json')`
- 统一 HTTP 响应见 `app/common/response.py` 中的 **`jsonable_encoder`**
- 写入 Redis 时请使用 **`model_dump(mode='json')`** 再序列化

## 相关链接

- **FastAPI 官方文档**: [https://fastapi.tiangolo.com/](https://fastapi.tiangolo.com/)
- **SQLAlchemy 文档**: [https://docs.sqlalchemy.org/](https://docs.sqlalchemy.org/)
- **Pydantic 文档**: [https://pydantic-docs.helpmanual.io/](https://pydantic-docs.helpmanual.io/)
