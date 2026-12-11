# upstream · 上游框架基线快照

本目录存放**第三方框架的发行包原样快照**，作为迁移/替换类工作的基线参照。只读用途，不在本仓修改。

## fastapiadmin-v3.4.1

| 项 | 值 |
| --- | --- |
| 上游仓库 | https://github.com/fastapiadmin/FastapiAdmin |
| 发行页 | https://github.com/fastapiadmin/FastapiAdmin/releases/tag/v3.4.1 |
| 发行标题 | v3.4.1 — Security, CSS trend chart, unified UI |
| Tag | `v3.4.1` |
| Tag 对象 SHA | `9c98b14d006ba356685a495f8ea308da418be138`（annotated tag） |
| 解析后 commit | `27569a9980ed86c177ae8ca8f19a0e3b3aa488f4` |
| 下载地址 | `https://codeload.github.com/fastapiadmin/FastapiAdmin/tar.gz/refs/tags/v3.4.1` |
| tarball SHA-256 | `4b410c43a28bd5cf8f3060b66c48aa4adaee26d4b4994b1f9f0b238d18d59766` |
| 快照规模 | 1,935 个文件 / 约 36 MB |
| 许可 | MIT（见 `LICENSE`） |

### 纳入方式

解压后整体拷入 `upstream/fastapiadmin-v3.4.1/`，**与发行包逐字节一致，未做任何裁剪或改写**。

由于本仓根 `.gitignore` 含全局生效的 `data/`、`dist/` 规则（会误伤发行包内的 `backend/data/`、构建产物目录等），本目录在入库时使用 `git add -f` 强制纳入。**这是有意为之**：基线快照必须完整，否则无法据此复现上游行为。

### 与迁移方案的关系

迁移方案见 [docs/superpowers/plans/2026-12-11-fastapiadmin-migration.md](../docs/superpowers/plans/2026-12-11-fastapiadmin-migration.md)。

- 方案 §1.3 要求「锁 commit，不跟随上游」——本目录即为锁定版本，后续不随上游更新。
- P1 阶段以 `backend/` 为基座落盘；P5 阶段以 `frontend/web/` 为前端壳。
- 上游的 `frontend/app/`（UniApp 移动端）、`modules/ai/`、`modules/generator/` 按方案 §2.4 不引入。

### 已核验事项（对应方案附录 C，本快照实测）

| 待核验项 | 本快照结论 | 证据 |
| --- | --- | --- |
| FA 是否含多租户实现 | **无** | `backend/app/` 全目录检索 `tenant`（忽略大小写）：**命中 0 处** |
| 插件注册机制 | **目录约定扫描**，非 `BasePlugin` 接口 | `backend/app/core/discover.py`：从 `app.plugin` 起扫描顶级目录名以 `module_` 开头的包，定位其中的 `controller.py` 动态 import；`plugin.toml` 仅为文档/运维元数据，不参与运行时 |
| `sys_config` / 字典缓存是否无 TTL | **确定无 TTL**（与 RuoYi 同源） | `backend/app/modules/system/dict/service.py` 第 122 / 177 / 329 / 397 行均为 `expire=None`；`app/core/redis_crud.py:126` 的 `set()` 默认 `expire=None` 时走不带 `ex` 的写入 |
| `data_scope` 是否可作团队级数据范围 | 未核验 | 需进一步读 `app/core/permission.py` |

> 对迁移方案的影响：附录 C 第 1、2、4（原第 3 项）条已关闭——**多租户必须自建**（方案 R3 成立，P3 不减人日）；**插件按目录约定实现**（`module_` 前缀即可，无需实现上游所称的 `BasePlugin` 接口）；**字典缓存无 TTL 问题在 FA 上确定存在**（方案 R6 由推断转为确定）。

### 安全说明

- 快照内 `frontend/web/.env`、`frontend/app/.env.*` 为上游公开发行包自带文件，仅含前端可见配置（应用标题、端口、代理前缀、锁屏密钥 `VITE_LOCK_ENCRYPT_KEY` 等）。**该锁屏密钥随上游公开仓库发布，非本仓私密凭据。**
- 快照内 `backend/env/.env.example`、`docker/.env.example` 均为模板，不含实际密钥。
- 已扫描 `AKIA` / 私钥头 / `sk-` 形态字符串，无真实凭据（仅一处 SSH 私钥**占位提示文本**）。
- 部署本快照时，务必按 `backend/env/.env.example` 自行生成 JWT 密钥、数据库口令与 Redis 配置，**不得沿用任何上游默认值**。
