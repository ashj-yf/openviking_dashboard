# ============================================================================ #
# OpenViking 派生镜像：官方镜像 + psycopg2（vectordb pgvector 后端驱动）
#
# 基座经 DaoCloud 加速前缀拉取（ghcr.m.daocloud.io，条目同 ghcr.io/volcengine/openviking）。
# 官方基座（v0.5.5 实测）已含 psycopg2-binary
# 2.9.12，且其 venv 无 pip——本镜像按官方 extra 规格（psycopg2-binary<3,>=2.9）
# ensurepip 后显式安装：版本规格锁定 + 基座回归兜底。延续「构建即全量」纪律
# （up -d --build 产出，无宿主机人工前置步骤）。
# ============================================================================ #
ARG OPENVIKING_IMAGE_TAG=v0.5.5
FROM ghcr.m.daocloud.io/volcengine/openviking:${OPENVIKING_IMAGE_TAG}

RUN python -m ensurepip --upgrade \
 && python -m pip install --no-cache-dir \
      -i https://pypi.tuna.tsinghua.edu.cn/simple "psycopg2-binary>=2.9,<3"
