# ============================================================================ #
# OpenViking 派生镜像：官方镜像 + psycopg2（vectordb pgvector 后端驱动）
#
# 官方 ghcr.io/volcengine/openviking 仅装 base+bot+gemini extras，不含 psycopg2
# （pgvector extra 驱动，规格 psycopg2-binary<3,>=2.9）——本镜像按同规格补装，
# 延续「构建即全量」纪律（up -d --build 产出，无宿主机人工前置步骤）。
# 运行态 /app/.venv 由 uv 管理、可能无 pip：先 ensurepip 兜底再安装（Tsinghua 源）。
# ============================================================================ #
ARG OPENVIKING_IMAGE_TAG=v0.5.5
FROM ghcr.io/volcengine/openviking:${OPENVIKING_IMAGE_TAG}

RUN python -m ensurepip --upgrade \
 && python -m pip install --no-cache-dir \
      -i https://pypi.tuna.tsinghua.edu.cn/simple "psycopg2-binary>=2.9,<3"
