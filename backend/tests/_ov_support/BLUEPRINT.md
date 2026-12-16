# M16.1 提炼蓝图：七包 conftest 差异矩阵 → `_ov_support/` 共享件

> 本文是 M16 换装的对账基准：逐夹具 × 逐包映射（哪个包的哪段实现对应共享件的哪个导出、
> 参数如何取值）。换装回归以此逐项核对：包内用例计数 ±0，夹具语义零变化。
>
> 基点：集成分支 72be703（2026-12-13）。七包 conftest 合计 2258 行（简报 1709 行为七包口径，
> 本基点含 M10 的 ov_browse 549 行）。

## 0. 包形态与行数基线

| 包 | 形态 | conftest 行数 | 换装后角色 |
| --- | --- | --- | --- |
| `tests/ov_rbac/` | B 类（最新最全，seeded/synced 双夹具） | 315 | 换装（保留双夹具结构） |
| `tests/ov_browse/` | B 类超集（假流 + 按需造账号 + 日志会话重定向 + 泄漏断言） | 549 | 换装（扩展件参数化/保留本地） |
| `tests/ov_credential/` | A 类 | 304 | 换装 |
| `tests/ov_user/` | A 类 | 288 | 换装 |
| `tests/ov_overview/` | B 类（ov_rbac 前身） | 283 | 换装 |
| `tests/ov_audit/` | B 类中间形态（AuditEnv、单夹具） | 207 | 换装 |
| `tests/ov_domain/` | A 类（最早形态） | 203 | 换装 |
| `tests/ov_openviking/` | C 类（纯单元，无应用无库） | 109 | **零改动** |

## 1. 共享件目录与模块划分

`backend/tests/_ov_support/`（`__init__.py` 仅 docstring；扁平 import `from _ov_support.xxx import ...`，
与 `_m3_support` 同机制——pytest prepend 模式把 `backend/tests` 插入 sys.path，根 conftest 先加载
并把 `backend/` 插入 sys.path）。

| 模块 | 职责 |
| --- | --- |
| `_ov_support/common.py` | 六包共用原语：root key 钉死工厂、OV 传输沙箱夹具、Redis scan 补齐核心、TrackingAsyncStream |
| `_ov_support/a_support.py` | A 类（根应用叠加）：db 会话、OV mock/calls、造数工厂、登录头、Auth 工厂、环境管理员名缝、根 client 单例沙箱、A 形 Redis 补齐夹具 |
| `_ov_support/b_support.py` | B 类（模块级隔离）：模块库 URI 工厂、bootstrap、隔离应用构建、环境开启器、RBAC 对账、登录、账号矩阵、iter_api_routes、B 形 Redis 补齐夹具 |

fixture 注册机制（pytest 9.0.2 `FixtureManager.parsefactories` 已核实）：遍历 conftest 模块
命名空间（`dir(holderobj)`），凡 `FixtureFunctionDefinition` 类型对象按**绑定名**注册（无
显式 `name=` 时），无下划线跳过。故共享件定义一次、包 conftest `import ... as 原名` 绑定即注册；
带参夹具用工厂函数在包 conftest import 时刻生成。包内用例对这些 fixture 的解析按名在包作用域
完成，与原定义语义一致。

## 2. 逐夹具 × 逐包映射

### 2.1 六包共用（common.py）

| 共享导出 | 原实现出处（逐字一致） | 绑定方式 |
| --- | --- | --- |
| `make_pin_ov_root_key(root_key)` | `_pin_ov_root_key`：ov_rbac:71 / ov_overview:65 / ov_audit:57 / ov_browse:74 / ov_domain:33 / ov_user:40 / ov_credential:42 | 工厂：每包 `_pin_ov_root_key = make_pin_ov_root_key(TEST_ROOT_KEY)`；TEST_ROOT_KEY 常量留在包内（ov_user 与 ov_credential 同值 "ov-user-test-root-key"，照旧） |
| `_ov_transport_sandbox` | ov_rbac:76 / ov_overview:70 / ov_audit:62 / ov_browse:79 / ov_domain:38 / ov_user:45 / ov_credential:47（autouse，MockTransport 200 空对象） | `from _ov_support.common import _ov_transport_sandbox`（import as 原名） |
| `install_redis_scan_support(redis_mock)` | `_scan_iter`/`_mget` 核心：ov_rbac:290 / ov_overview:258 / ov_audit:182（B 形直取 `Redis.from_url`）与 ov_user:265 / ov_credential:262（A 形经 `test_client.app.state.redis`） | 核心函数 + 两个 autouse 夹具变体（见下） |
| `TrackingAsyncStream` | ov_browse:485（ov_openviking:38 的拷贝按 C 类零改动保留，见 §4） | browse conftest import；`make_stream` 夹具随 browse 本地保留 |

Redis 补齐两形态：

- `mock_redis_scan_support_isolated`（B 形，无参）：ov_rbac / ov_overview / ov_audit 绑定为
  `_mock_redis_scan_support`；mock 经根 conftest 的 `Redis.from_url` 全局 patch 取得。
- `mock_redis_scan_support_root`（A 形，带 `test_client` 参数）：ov_user / ov_credential 绑定为
  `_mock_redis_scan_support`；mock 取自 `test_client.app.state.redis`。

两种签名是同一核心逻辑的不同 mock 获取路径（简报 1.2 指出的漂移点在此收拢为「一个核心 + 两个变体」）。

### 2.2 A 类三包（a_support.py）

| 共享导出 | 原实现出处 | 绑定包 |
| --- | --- | --- |
| `_ov_root_client_sandbox` | ov_domain:46 / ov_user:53 / ov_credential:55（autouse，前后清 app.state OV root client 单例） | 三包同名绑定 |
| `db` | ov_domain:56 / ov_user:63 / ov_credential:65（PG NullPool 私有引擎 / SQLite 复用共享引擎 + populate_existing 事件） | 三包 |
| `ov_mock` | ov_domain:97 / ov_user:100 / ov_credential:102（依赖 `_ov_transport_sandbox`） | 三包；ov_browse 也绑定（统一为带依赖的富形态，见 2.4） |
| `ov_calls` | ov_domain:105 / ov_user:108 / ov_credential:110 **与 ov_browse:441 两种形态** | 统一为 ov_browse 富形态（多记录 query/account/user；body 解析失败落原文串而非 None）。核实：无任何用例对 call 记录做整 dict 相等断言、无 `["body"] is None` 断言，A 类只按 method/path/body/authorization 取键 → 富形态对 A 类用例不可见 |
| `make_tenant` | ov_domain:133 / ov_user:136 / ov_credential:138 | 三包 |
| `make_user` | ov_domain:151（基础形）/ ov_user:154（+ov_key/active）/ ov_credential:156（+key_synced_at=None） | 统一取 ov_credential 形（超集）。核实：`key_synced_at` 列无默认值，显式 None 与省略等价；ov_domain 全部调用点均带 tenant+ov_user_id（profile 行条件恒成立），无 ov_role-only/must_change-only 调用 → 对 domain 零行为差 |
| `login_headers` | ov_domain:193 / ov_user:211 / ov_credential:214 | 三包 |
| `auth_factory` | ov_user:224 / ov_credential:227 | ov_user / ov_credential（ov_domain 不用，不导入——简报 M16.4） |
| `env_admin_username` | ov_user:251 / ov_credential:254 | ov_user / ov_credential |

ov_user 保留本地：`redis_conn`（单包夹具，无重复无提炼收益）。ov_credential 保留本地：
`_AdminAPI`/`admin_fake`（单包假件）。

### 2.3 B 类四包（b_support.py）

| 共享导出 | 原实现出处 | 绑定方式 |
| --- | --- | --- |
| `make_module_db_uri(prefix)` | `_TEST_DB_TYPE`/`_DB_DIR`/`_module_db_uri`：ov_rbac:57 / ov_overview:51 / ov_audit:44 / ov_browse:60 | 工厂：每包 `_module_db_uri = make_module_db_uri("ov_<pkg>_test_")`（mkdtemp 前缀照旧） |
| `ModuleEnv` | dataclass(client, engine, session_factory)：ov_rbac:84 / ov_overview:78 / ov_browse:105 | rbac / overview / browse 同名绑定；audit 绑定为 `AuditEnv = ModuleEnv`（test_ov_audit_endpoints.py 只作类型注解用） |
| `bootstrap_isolated_db(engine, session_factory)` | `_bootstrap_db`：ov_rbac:93 / ov_overview:87 / ov_browse:114 / ov_audit:76（中间形态：内联 `_alembic_config`，语义一致） | PG drop_all→create_all → `stamp head`（versions/ 非空时；M9 注释原样带走）→ FA 种子真实路径 → admin 口令重置 |
| `build_isolated_app(session_factory)` | `_build_app` + `_package_lifespan`：ov_rbac:129,142 / ov_overview:122,135 / ov_browse:141,150 / ov_audit:96 内联 | 延迟 `create_app()` + 精简 lifespan（只接 Redis）+ `dependency_overrides[db_getter]` |
| `open_isolated_env(request, *, db_prefix, sync=False, redirect_oplog=False)` | 夹具体：ov_overview:150（sync 先于建 app）/ ov_audit:105（同）/ ov_browse:165（sync + `router_class.async_db_session` 重定向 try/finally）/ ov_rbac:157（无 sync 版） | 生成器：bootstrap →（sync）→ build app →（redirect oplog 会话）→ TestClient → yield ModuleEnv → 恢复 + dispose。sync 时序（建 app 前后）无语义差：create_app 不读库，lifespan 已替换 |
| `run_rbac_sync(session_factory)` | ov_rbac:172（synced_env 内段）/ ov_overview:159 / ov_audit:110 / ov_browse:175 | `sync_ov_rbac` 一次对账，asyncio.run 包装 |
| `login_raw(client, username, password)` | `_login_raw`：ov_rbac:200 / ov_overview:178 / ov_browse:203 | rbac/overview/browse 绑定 `_login_raw` |
| `login(client, username, password)` | `_login`：ov_rbac:194 / ov_audit:136 | rbac/audit 绑定 `_login` |
| `iter_api_routes(routes, prefix="")` | ov_rbac:208（_IncludedRouter 递归展开） | rbac 绑定（test_m9_endpoint_matrix.py:70、test_m9_gate_sweeps.py:34 函数内 import） |
| `make_accounts(session_factory, *, include_no_tenant=False)` | ov_rbac:221（5 账号）/ ov_overview:186（超集 6 账号，多 `team_admin_no_tenant`，M11 关切②实证） | 统一超集形；`include_no_tenant` 控制 no_tenant 账号行是否落库：overview True / rbac False（保持各自现状，避免 rbac 库多一行） |
| `make_accounts_fixture(*, login_keys, include_no_tenant)` | `accounts` 夹具：ov_rbac:277 / ov_overview:245 | 工厂生成 `accounts`：getfixturevalue("synced_env") → make_accounts → admin + login_keys 逐个 `_login_raw`。rbac keys=(team_admin_a, team_admin_b, member_a, member_b, gate_user)；overview 同 + team_admin_no_tenant |
| `mock_redis_scan_support_isolated` | 见 2.1 | rbac / overview / audit 绑定 `_mock_redis_scan_support`（browse 原本就没有此夹具，不新增） |

### 2.4 ov_browse 扩展件处置

| 扩展件 | 原位置 | 处置 |
| --- | --- | --- |
| `_assert_no_leaked_ov_clients` | ov_browse:87（gc.collect + `_active_clients` 弱引用断言） | 保留 browse 本地（M10 专属连接纪律） |
| `Account` 数据类 / `_admin_id` / `db_session` | ov_browse:211,320,325 | 保留本地 |
| `_make_accounts`（key 密文留存变体，ov_user_key_encrypted + no_team_user 无档案行） | ov_browse:223 | 保留本地——与 overview 矩阵语义不同（托管 key 材料与两段式无档案形态），不强行统一 |
| `make_account`（按需造账号工厂，ov_browse:340，含 M10 评审 Minor-2 注释矛盾） | ov_browse:336-425 | 保留本地并**顺带修正注释**（「无档案行时也不建 profile 行」的实况描述，M10 评审留档事项） |
| `ov_mock` / `ov_calls`（富形态） | ov_browse:433,441 | 统一入 a_support（见 2.2），browse 与 A 类三包同源 |
| `make_stream` / `TrackingAsyncStream` | ov_browse:479,485 | 类入 common；`make_stream` 夹具随 browse 本地保留（ov_openviking 的同名夹具零改动） |
| `make_request` / `auth_of` / `json_of` | ov_browse:513,532,546 | 保留本地（单包辅助，test_m10_download_stream.py:24 / test_m10_data_client.py:21 / test_m10_endpoints.py:11 / test_m10_redlines.py:19 / test_m10_view_resolution.py:16 import） |

### 2.5 测试文件对 conftest 符号的 import（换装必须保名 re-export，测试文件零改动）

| 文件 | import | 保名方式 |
| --- | --- | --- |
| tests/ov_domain/test_ov_dep.py:19 | `TEST_ROOT_KEY` | 包内常量保留 |
| tests/ov_credential/test_api_credential.py:25 | `TEST_ROOT_KEY` | 同上 |
| tests/ov_rbac/test_m9_endpoint_matrix.py:30,70 | `ModuleEnv` / `iter_api_routes` | conftest re-export |
| tests/ov_rbac/test_m9_gate_sweeps.py:25,34 | 同上 | 同上 |
| tests/ov_rbac/test_m9_sync.py:13 | `ModuleEnv, _login_raw, _make_accounts` | conftest re-export（`_make_accounts = make_accounts`，positional 调用 test_m9_sync.py:238,273 兼容，默认 include_no_tenant=False 与现状一致） |
| tests/ov_audit/test_ov_audit_endpoints.py:15 | `AuditEnv` | `ModuleEnv as AuditEnv` |
| tests/ov_overview/test_m11_healthz.py:23 | `ModuleEnv, _build_app` | `build_isolated_app as _build_app` |
| tests/ov_overview/test_m11_summary.py:23 | `ModuleEnv` | re-export |
| tests/ov_browse/test_m10_data_client.py:21 / test_m10_download_stream.py:24 / test_m10_endpoints.py:11 / test_m10_redlines.py:19 / test_m10_view_resolution.py:16 | `auth_of, json_of, make_request` | browse 本地保留，import 行不变 |

## 3. 换装顺序与回归纪律

1. 共享件落地 + smoke 测试（`tests/test_ov_support_smoke.py`：import 通路锁定 + 共享件纯单元行为
   （TrackingAsyncStream / iter_api_routes）+ 各包 conftest 绑定对象的存在性检查）。
2. B 类换装：ov_audit → ov_overview → ov_rbac → ov_browse（每包：换装 → 该包全量 → 与换装前基线
   逐项持平 → 提交）。
3. A 类换装：ov_domain → ov_user → ov_credential（同纪律）。
4. C 类 ov_openviking 零改动（git status 核证）。

## 4. 「不值得提炼」清单（M16.1 裁定）

| 项 | 理由 |
| --- | --- |
| `tests/ov_openviking/` 整包（含其 `TrackingAsyncStream` 拷贝） | C 类纯单元，自包含约束（M4 集成要求：不依赖根 conftest/settings 真实状态）；M16.5 明令零改动。两份 TrackingAsyncStream 拷贝为已知存留重复 |
| ov_user `redis_conn` | 单包夹具，无重复 |
| ov_credential `_AdminAPI`/`admin_fake` | 单包假件，职责域专属 |
| browse `_make_accounts`（key 变体）/ `make_account` / `Account` | 与 overview 矩阵语义不同（key 密文留存、两段式无档案形态），强行统一会改语义 |
| browse `_assert_no_leaked_ov_clients` / `make_request` / `auth_of` / `json_of` | M10 专属连接纪律 / 单包辅助，无跨包重复 |
| 明文纪律四扫 helper（M16.5 评估） | 各包为**测试文件内联断言**而非 conftest helper，且断言目标互异：browse 扫审计行 JSON 全字段（fragments 循环）、m10_data_client 有专属日志过滤（排除 aiosqlite/sqlalchemy）、user/credential 为定点「字符串不在」断言。提炼需改测试文件（违反零改动纪律）且收益为零通用性 → 不提炼 |
| rbac `seeded_env`/`synced_env` 双夹具结构 | 保留包内两段结构（seeded 无 sync 的观察态是 M9 用例语义），共享件只提供 `open_isolated_env`/`run_rbac_sync` 原语 |

## 5. 根 conftest.py 只读声明

A 类三包对根夹具 `test_client`/`auth_headers` 与 `Redis.from_url` 全局 patch 的依赖原样保持；
`_ov_support` 不改根 conftest 任何一行（升级信号制未触发）。
