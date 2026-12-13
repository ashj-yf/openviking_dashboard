# syntax=docker/dockerfile:1.7
#
# ⚠️ 已废弃（FA 迁移终审 Minor-1）——本文件是 FA 迁移前的历史构建入口，不再维护：
# stage 1 仍是 React/npm 时代形态（COPY frontend/package-lock.json + npm ci），而前端
# 自 M12 起已迁移为 pnpm + Vue3，package-lock.json 已不存在，本文件构建必然失败。
# 新部署路径见 deploy/（docker-compose.yml + backend.Dockerfile + nginx.conf，
# 使用说明见 deploy/README.md）。本文件仅作历史参考保留，请勿基于它构建。

# ---------- stage 1: frontend ----------
FROM docker.m.daocloud.io/library/node:22-alpine AS frontend
WORKDIR /build

# 先拷贝包清单以利用层缓存
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build

# ---------- stage 2: runtime ----------
FROM docker.m.daocloud.io/library/python:3.12-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    # PyPI 走清华源，与 uv.lock 中记录的 registry 保持一致
    UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple \
    # 容器内 SQLite 固定落 /app/data（compose 绑定挂载；可被 .env 覆盖）
    DATABASE_URL=sqlite+aiosqlite:////app/data/dashboard.db

# 官方推荐的 uv 安装方式：从 pinned 发布镜像拷贝二进制（ghcr 走 DaoCloud 加速）
COPY --from=ghcr.m.daocloud.io/astral-sh/uv:0.5.11 /uv /uvx /bin/

WORKDIR /app

# 先装依赖（利用层缓存）。backend 为非打包项目（package=false），
# 从锁文件导出运行期需求（不含 dev 组），安装到系统 Python。
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv export --frozen --no-dev --no-emit-project -o /tmp/requirements.txt \
    && uv pip install --system --no-cache-dir -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt

# 后端代码
COPY backend/app ./app

# 前端静态产物到固定目录（与 app.main.STATIC_DIR 对齐）
COPY --from=frontend /build/dist ./static

# 非 root 运行；数据目录归属运行用户以便挂载卷写入
RUN mkdir -p /app/data \
    && groupadd --gid 10001 appuser \
    && useradd --uid 10001 --gid appuser \
        --home-dir /home/appuser --create-home appuser \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
