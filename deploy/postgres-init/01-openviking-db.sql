-- OV 向量库独立 database（与 FA 的 openviking_dashboard 分库同实例）。
-- 仅数据目录为空的首启执行（postgres 官方 entrypoint 语义）；
-- 存量数据目录的部署切换路径见 deploy/README.md。
CREATE DATABASE openviking;
\c openviking
CREATE EXTENSION IF NOT EXISTS vector;
