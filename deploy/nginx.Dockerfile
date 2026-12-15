# syntax=docker.m.daocloud.io/docker/dockerfile:1.7

# ============================================================================ #
# OpenViking Dashboard（FA 迁移后）Nginx 前端镜像——多阶段构建
#
# 构建纪律「构建即全量」：docker compose up -d --build 一条命令完成前端产物
# 构建与静态托管镜像组装，无宿主机人工前置构建步骤——宿主机陈旧 frontend/dist
# 经 bind mount 上线、旧前端打新后端 API 的 404 缺陷（2026-12-14 真机实录）
# 即「构建可部分完成」形态的实证，本镜像从机制上消除该坑。
#
# 阶段 1：node 构建——pnpm 版本由 frontend/package.json 的 packageManager
#         （pnpm@12.11.2）经 corepack 钉死；COREPACK_NPM_REGISTRY 与 install
#         registry 走 npmmirror 加速（与 backend 走清华 PyPI 同哲学）；
#         --frozen-lockfile 保证依赖与锁文件严格一致；产物 dist/。
# 阶段 2：nginx 运行时——产物 COPY 进 /usr/share/nginx/html（nginx.conf 属
#         运维可调配置，仍由 compose bind mount 提供，不进镜像）。
#
# 构建上下文 = 仓库根（compose 里 build.context: ..），仓库根 .dockerignore 已
# 排除 **/node_modules/ 与 frontend/dist/——产物单一事实源=源码，宿主机 dist
# 残留不影响镜像内容。
# ============================================================================ #

# ---- 阶段 1：前端构建（vue-tsc --noEmit 类型检查 + vite build） ----
FROM docker.m.daocloud.io/library/node:22-alpine AS frontend-build

ENV COREPACK_NPM_REGISTRY=https://registry.npmmirror.com
RUN corepack enable

WORKDIR /build
# 先拷依赖清单与 pnpm 配置装依赖（利用层缓存：仅源码变更时不触发重新 install）。
# pnpm-workspace.yaml 必须一并拷入：pnpm 10+ 的 overrides / allowBuilds 配置迁至此
# 文件，缺了它会与 lockfile 记录的 overrides 不匹配，--frozen-lockfile 直接拒绝安装
COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml frontend/.npmrc ./
RUN pnpm install --frozen-lockfile --registry=https://registry.npmmirror.com

COPY frontend/ ./
RUN pnpm run build

# ---- 阶段 2：nginx 运行时（版本与原编排 pin 一致：1.27.4-alpine） ----
FROM docker.m.daocloud.io/library/nginx:1.27.4-alpine

COPY --from=frontend-build /build/dist /usr/share/nginx/html
