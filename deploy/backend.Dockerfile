# syntax=docker/dockerfile:1.7

# ============================================================================ #
# OpenViking Dashboard（FA 迁移后）后端镜像——M20 部署资产
#
# 形态沿自仓库根 Dockerfile 的 uv 安装惯例（Tsinghua PyPI 源、uv pinned 发布镜像），
# 入口改为 FA 应用工厂：uvicorn "app:create_app" --factory（M18/M19 实测唯一可用形态）。
# 参考（只读，不修改）：upstream/fastapiadmin-v3.4.1/docker/backend/Dockerfile——
# 其「整目录 COPY backend + 非 root 运行 + 预建运行期可写目录」的形态在此沿用。
#
# 构建上下文 = 仓库根（compose 里 build.context: ..），仓库根 .dockerignore 已排除
# .git / upstream 的 node_modules / .venv / .env 等无关与敏感内容。
# 注：upstream/ 参考树（约 37MB）仍在构建上下文内（评审 M-5）——仅增加构建传输
# 体积、无安全影响（实际 COPY 范围限定 backend/，upstream 不会进镜像）。
# ============================================================================ #

FROM docker.m.daocloud.io/library/python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=Asia/Shanghai \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    # PyPI 走清华源，与 uv.lock 中记录的 registry 保持一致（沿用根 Dockerfile 惯例）
    UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple

# 官方推荐的 uv 安装方式：从 pinned 发布镜像拷贝二进制（ghcr 走 DaoCloud 加速）。
# 保留 uv 于镜像内：真实部署时可 `docker compose exec backend uv run python scripts/...`
# 执行搬迁/自举脚本（M19 §6 指引的容器内等价形态）。
COPY --from=ghcr.m.daocloud.io/astral-sh/uv:0.5.11 /uv /uvx /bin/

WORKDIR /app

# 先装依赖（利用层缓存）。backend 为非打包项目（package=false），
# 从锁文件导出运行期需求（不含 dev 组），安装到系统 Python。
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv export --frozen --no-dev --no-emit-project -o /tmp/requirements.txt \
    && uv pip install --system --no-cache-dir -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt

# 后端整目录（app/、scripts/、sql/ 种子、data/ip2region、static/、alembic.ini、env/.env.example；
# .venv 与 .env 已由仓库根 .dockerignore 排除）
COPY backend/ ./

# 非 root 运行；运行期需要写的目录预先建好并交给运行用户
# （logs/ 由 core/logger 启动期兜底 mkdir，这里预建避免首启权限报错）
RUN mkdir -p /app/logs /app/static/upload \
    && groupadd --gid 10001 appuser \
    && useradd --uid 10001 --gid appuser \
        --home-dir /home/appuser --create-home appuser \
    && chown -R appuser:appuser /app

USER appuser

# 容器内端口固定 8001：对齐 upstream FA 惯例与 settings.SERVER_PORT 默认值，
# 宿主机不发布该端口（数据面只经 compose 内网被 nginx 访问）
EXPOSE 8001

CMD ["python", "-m", "uvicorn", "app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8001"]
