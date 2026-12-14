# Task M16 报告：后端测试 fixture 重建（共享测试基建提炼）

> 状态：**DONE** —— 七包换装全部持平，SQLite 双跑全量、ruff 双口径、PG 七包门禁全绿。

## §0 状态与基点

- worktree：`D:\python-workspace\openviking_dashboard\.claude\worktrees\agent-a714d70bf1020f239`（开工硬检查通过：非控制器工作区）。
- 对齐：开工 HEAD 为 c4f12af，执行 `git merge 72be703 --no-edit` fast-forward 至集成分支 HEAD **72be703**，无冲突。
- 需求源：简报 task-M16-brief.md；报告路径以派发消息为准（worktree 根级本文件）。
- 蓝图：`backend/tests/_ov_support/BLUEPRINT.md`（M16.1，先文档后代码）。

## §1 差异矩阵与蓝图要点

见 `backend/tests/_ov_support/BLUEPRINT.md`。要点：

- 七包 conftest 三类形态（A 根应用叠加 / B 模块级隔离 / C 纯单元）→ 共享件三模块
  （common / a_support / b_support），fixture 注册机制经 pytest 9.0.2 `parsefactories`
  源码核实：conftest 命名空间内 `FixtureFunctionDefinition` 对象按绑定名注册，无下划线跳过，
  import-as 换名绑定可行。
- ov_calls 统一为 browse 富形态（多 query/account/user 键）：已核实无整 dict 相等断言、
  无 `["body"] is None` 断言，A 类用例只按 method/path/body/authorization 取键。
- make_user 统一为 ov_credential 超集形：`key_synced_at` 无列默认值，显式 None 与省略等价；
  ov_domain 全部调用点带 tenant+ov_user_id，零行为差。
- make_accounts 统一为 overview 超集形，`include_no_tenant` 参数保持 rbac 现状（不多建一行）。

## §2 共享件清单与 import 通路验证

| 模块 | 导出 | 职责 |
| --- | --- | --- |
| `_ov_support/common.py` | `make_pin_ov_root_key(root_key)` 工厂、`_ov_transport_sandbox`（autouse）、`install_redis_scan_support(redis_mock)` 核心、`TrackingAsyncStream` | 六包共用原语 |
| `_ov_support/a_support.py` | `db`、`ov_mock`、`ov_calls`（统一富形态）、`make_tenant`、`make_user`（ov_credential 超集形）、`login_headers`、`auth_factory`、`env_admin_username`、`_ov_root_client_sandbox`、`mock_redis_scan_support_root`（A 形 scan 补齐） | A 类（根应用叠加） |
| `_ov_support/b_support.py` | `make_module_db_uri(prefix)` 工厂、`ModuleEnv`、`bootstrap_isolated_db`、`build_isolated_app`、`run_rbac_sync`、`open_isolated_env(request, module_db_uri, sync, redirect_oplog)`、`login`、`login_raw`、`iter_api_routes`、`make_accounts(include_no_tenant)`、`make_accounts_fixture(login_keys, include_no_tenant)`、`mock_redis_scan_support_isolated`（B 形 scan 补齐） | B 类（模块级隔离） |
| `backend/tests/test_ov_support_smoke.py` | 4 例 smoke：扁平 import 通路与导出存在性、fixture 对象类型断言、TrackingAsyncStream 两例行为、iter_api_routes 真路由展开 | import 通路锁定 |

- **import 通路验证**：`uv run pytest -q tests/test_ov_support_smoke.py` → **4 passed**（扁平
  `from _ov_support.xxx import ...` 与 `_m3_support` 同机制成立；`tests/` 无 `__init__.py`、
  各 ov_* 包有，pytest prepend 模式把 `backend/tests` 插入 sys.path）。
- **fixture 注册机制**：pytest 9.0.2 `FixtureManager.parsefactories` 源码核实——遍历 conftest
  模块命名空间，`FixtureFunctionDefinition` 类型对象按**绑定名**注册（marker 无显式 name 时），
  无下划线跳过 → `import ... as 原名` 绑定与工厂函数生成的夹具均按包 conftest 作用域注册。
- ruff（改动路径限定）：`uv run ruff check tests/_ov_support/ tests/test_ov_support_smoke.py`
  → 0 剩余错误（7 处自动修复：import 排序 ×3、未用导入 ×4，含 a_support 中 reset_test_transport
  ——沙箱夹具在 common，a_support 只需 set_test_transport）。
- smoke 终态 5 例（后扩展）：import 通路与导出存在性、fixture 对象类型断言（FixtureFunctionDefinition）、
  TrackingAsyncStream 行为 ×2、iter_api_routes 真路由展开、**七包 conftest 绑定面检查**
  （七包共同 autouse、包特定 autouse、A/B 类共享夹具按包绑定、re-export 面与 AuditEnv 别名）。
- **行数终账**（换装前 2258 → 换装后 1765，净 -493；其中七包 conftest 2149 → 811）：

  | 文件 | 换装前 | 换装后 |
  | --- | --- | --- |
  | tests/ov_audit/conftest.py | 207 | 98 |
  | tests/ov_browse/conftest.py | 549 | 375 |
  | tests/ov_credential/conftest.py | 304 | 75 |
  | tests/ov_domain/conftest.py | 203 | 41 |
  | tests/ov_overview/conftest.py | 283 | 66 |
  | tests/ov_rbac/conftest.py | 315 | 95 |
  | tests/ov_user/conftest.py | 288 | 61 |
  | tests/ov_openviking/conftest.py | 109 | 109（零改动） |
  | tests/_ov_support/（4 文件） | — | 692 |
  | tests/test_ov_support_smoke.py | — | 153 |
  | tests/conftest.py（根，只读） | 342 | 342 |
  | tests/_m3_support.py（不碰） | 24 | 24 |

## §3 换装日志（逐包基线 → 换装 → 持平验证）

### 换装前逐包基线（本机实测，SQLite，2026-12-13，HEAD 72be703）

| 包 | 基线 | 简报交叉验证 | 耗时 |
| --- | --- | --- | --- |
| tests/ov_domain | 79 passed | 79 ✓ | 21.1s |
| tests/ov_user | 99 passed | 99 ✓ | 86.1s |
| tests/ov_credential | 25 passed | 25 ✓ | 26.9s |
| tests/ov_rbac | 42 passed | 42 ✓ | 27.7s |
| tests/ov_audit | 15 passed | 15 ✓ | 4.6s |
| tests/ov_overview | 32 passed | 32 ✓ | 20.4s |
| tests/ov_browse | 121 passed | 121 ✓ | 67.8s |
| tests/ov_openviking | 56 passed（零改动，仅核对） | — | 0.4s |

全量基线（换装前，本机）：见 §5 门禁输出（换装前双跑行）。

### 换装逐包日志（B 类 / A 类）

| 包 | 换装提交 | 换装前 | 换装后 | 结果 |
| --- | --- | --- | --- | --- |
| tests/ov_audit | 907353b | 15 passed | 15 passed（-W error 复跑亦 15 passed） | **持平** |
| tests/ov_overview | 11ce10e | 32 passed | 32 passed（-W error 复跑亦 32 passed） | **持平** |
| tests/ov_rbac | d8468cc | 42 passed | 42 passed（-W error 复跑亦 42 passed） | **持平** |
| tests/ov_browse | 1ef97cb | 121 passed | 121 passed（-W error 复跑亦 121 passed） | **持平** |
| tests/ov_domain | 78c2057 | 79 passed | 79 passed（-W error 复跑亦 79 passed） | **持平** |
| tests/ov_user | dfaf472 | 99 passed | 99 passed（-W error 复跑亦 99 passed） | **持平** |
| tests/ov_credential | c59f2d8 | 25 passed | 25 passed（-W error 复跑亦 25 passed） | **持平** |

注 1：ov_rbac 原 conftest 的 `_login` helper 无任何使用点（test_m9_endpoint_matrix.py:180 的
`_login` 是测试文件自己的局部函数），换装按死代码剔除，re-export 面以 `__all__` 固定。
注 2：ov_browse 换装顺带修正 M10 评审 Minor-2 注释矛盾（no_team 账号实际不建 profile 行，
`_user` 档案行条件不满足；原注释称「有档案行」），并留档于 conftest 注释。
注 3：全量双跑基线在后台与换装并行完成——plain 跑的收集阶段在首次换装前结束，1275 =
72be703 干净树原值（简报 1243 为控制器在 bcc8c54+M10 的数字，+32 来自其后合入的
optional-tenant 等批次，简报 §5 预告以实测为准）；-W error 跑时 smoke 4 例已存在（+4）。
换装零计数变化，收尾全量预期 = 1279 passed / 103 skipped。

## §4 三项裁定

### R-1 登录态形态 —— **确认控制器裁定：保持已实证 mock 形态，不引入 fakeredis**

证据：

1. 共享件原样保留根 conftest 的 `Redis.from_url` 全局 patch（`tests/conftest.py:219`，只读零改动）
   + `install_redis_scan_support`（`_ov_support/common.py`：scan_iter/mget 补齐核心，A/B 两形态
   autouse 变体）——M9/M10/M11 实证的登录态形态逐字收拢，语义零变化。
2. 覆盖链实证：七包认证全部走真实登录路径（`/system/auth/login` → `LoginService._collect_permissions`
   全链路权限点收集）；会话吊销消费面为 `OnlineService`（`app/modules/monitor/online/service.py:23-24`
   的 `RedisCURD(redis).scan_keys("access_token:*")` + `.mget(keys)`）——正对 mock 缺口的
   scan_iter/mget 补齐；`-W error` 下七包复跑与全量双跑零告警（unawaited coroutine 消除）。
3. 登录链路 Redis 原语消费面 = get/set/delete/exists/keys/ttl/expire/hmget/hset/hgetall/hdel
   （根 mock 已有）+ scan_iter/mget（共享补齐）；无 SCAN 游标语义、无 pub/sub、无 stream 依赖
   ——未发现该形态覆盖不了的登录态场景。
4. 新依赖零变化：`git diff 72be703 -- backend/pyproject.toml backend/uv.lock` 为空（dev 组虽有
   fakeredis，本任务未使用）。

### R-2 regenerate 请求体 seed 落操作日志 —— **裁定：接受现状（seed 非秘密明文，不改 app/）**

证据链：

1. 请求路径：`POST /ov_credential/regenerate`（`app/plugin/module_ov_credential/controller.py:62-71`）
   接受 `OVKeyRegenerateRequest.seed` → `service.regenerate_self` → `rotate_user_key`
   （`app/plugin/module_ov_user/service.py:820`）→ `admin_api.regenerate_key(account_id, ov_user_id, seed=seed)`
   ——seed 原样转发 OV 服务，**本地（FA）从不由 seed 派生 key**，派生算法与密钥材料全在 OV 侧。
2. 操作日志脱敏路径：`app/core/router_class.py` 的 `_redact_body` → `_redact_sensitive`
   按 `SENSITIVE_KEYS` 键名（小写精确匹配）递归脱敏（router_class.py:29-33, 108-112）；
   `app/core/sensitive_keys.py` 现集合 21 键（上游 15 + C3 新增 6），**不含 `seed`**——
   故用户提供的 seed 目前按原文落 `sys_operation_log.request_payload`。
3. 审计路径干净：`rotate_user_key` 落 `record_audit(detail={"seed_used": seed is not None})`
   （service.py:838-845）——只落布尔不落 seed 值；`tests/ov_user/test_user_service.py:402`
   断言 `"seed_used": true`（唯一相关断言，无任何用例断言 seed 值落日志）。
4. C3 硬红线口径：红线针对「明文 OV user key / 密文」，seed 不是 key 材料。

理由：seed 是用户提供的确定性生成参数；知悉 seed 不能在 FA 侧推出 key；能读
`sys_operation_log` 的主体（超管 / DB 访问者）本就拥有远超「重签 key」的权限，seed 落日志
不构成权限提升。**不改 app/，无需转终审台账。**

留观项（非阻塞）：若未来 OV 侧派生算法本地化、或 seed 语义升级为即密钥材料，应把 `seed`
登记进 `app/core/sensitive_keys.py`——该文件一处登记即同时覆盖操作日志与校验异常两条脱敏路径。

### R-3 FA 种子导入是否落操作日志 —— **裁定：不落，接受现状（M9 转交闭环）**

证据链：

1. 静态：`InitializeData.prepare_init_models` 九表清单不含 `sys_operation_log`
   （`app/scripts/initialize.py:31-41`）；`__init_data` 只做种子对象 `db.add_all` + flush
   （initialize.py:159-195），无 OperationLogModel 写入；`data/` 无 sys_operation_log 种子 JSON。
2. 操作日志唯一写入点是 `OperationLogRoute.get_route_handler` 的 HTTP 请求路径
   （`app/core/router_class.py` → `_write_operation_log_async`）——种子导入不走 HTTP 请求处理器。
3. 实证：一次性临时用例（跑完即删、不提交）断言 ov_rbac `seeded_env` 全自举
   （create_all + stamp head + 种子导入 + admin 口令重置）后 `sys_operation_log` 计数 = 0
   → **1 passed**。

理由：种子导入是启动期自举、非用户操作（无操作者 / IP / 请求上下文），不落操作日志符合
语义；审计与操作日志的用户行为语义不受影响。

## §5 门禁输出

### ruff 双口径（PYTHONIOENCODING=utf-8，路径严格限定）

- 改动路径口径：`uv run ruff check tests/_ov_support/ tests/test_ov_support_smoke.py
  tests/ov_audit/ tests/ov_browse/ tests/ov_credential/ tests/ov_domain/ tests/ov_overview/
  tests/ov_rbac/ tests/ov_user/` → **All checks passed!**（逐包换装时各包目录亦即时检查，
  自动修复仅 import 排序与未用导入，改动路径从未越界）
- app/ 口径：`uv run ruff check app/` → **All checks passed!**

### SQLite 全量双跑（本机，`uv run pytest -q` / `uv run pytest -W error -q`）

```
===== 换装前基线（72be703 干净树；plain 跑收集阶段于首次换装前完成） =====
1275 passed, 103 skipped in 284.70s          （plain；当时 smoke 尚未存在）
1279 passed, 103 skipped in 285.43s          （-W error；smoke 4 例已存在 → +4）
===== 换装后收尾双跑 =====
1280 passed, 103 skipped in 273.81s          （plain；1275 基线 + 5 例 smoke）
1280 passed, 103 skipped in 270.65s          （-W error）
```

零 errors 零 failures；skipped 恒 103；passed 差值 +5 全部为新增 smoke
（`tests/test_ov_support_smoke.py`，简报 §4 允许的例外），**逐包均 ±0**。

### PG 专项（七包全量，容器 openviking_dashboard-dev-pg，m16 库每包 drop/recreate）

执行方式说明：首跑以后台任务执行至 ov_rbac 时被系统因内存压力回收（会话空闲期后台 shell
回收机制，非命令故障）——已完成 ov_audit / ov_overview 两包；剩余五包改前台逐包续跑，
每包先 `DROP DATABASE IF EXISTS m16; CREATE DATABASE m16;` 再跑。

```
===== PG ov_audit      (fresh m16 DB) ===== 15 passed in 8.01s
===== PG ov_overview   (fresh m16 DB) ===== 32 passed in 26.66s
===== PG ov_rbac       (fresh m16 DB) ===== 42 passed in 49.67s
===== PG ov_browse     (fresh m16 DB) ===== 121 passed in 87.86s (0:01:27)
===== PG ov_domain     (fresh m16 DB) ===== 79 passed in 29.81s
===== PG ov_user       (fresh m16 DB) ===== 99 passed in 84.85s (0:01:24)
===== PG ov_credential (fresh m16 DB) ===== 25 passed in 23.52s
```

七包合计 **413 例全绿**，与 SQLite 逐包基线完全持平（79/99/25/42/15/32/121）；
M9 的 stamp-head 纪律与 M2g 的 NullPool 经共享件原样保留，PG 多模块 drop_all/create_all
重建隔离在 ov_browse（10+ 模块）上验证充分。

## §6 非阻塞关切 / 遗留

1. **全量基线数字口径**：简报 §5 的 1243 是控制器在 bcc8c54+M10 集成层的数字；本任务基点
   72be703 实测干净树全量为 1275（+32 来自其后合入的 optional-tenant-user-creation 等批次）。
   逐包数字与简报完全一致，全量以实测为对账基准（简报 §5 预告「以你实测值为准」）。
2. **换装前全量双跑的并行性说明**：后台全量基线与换装写入并行完成——plain 跑的收集阶段
   在首次换装前结束（1275 = 干净树值），-W error 跑时 smoke 已存在（+4）；该解读与
   收集数 1383 = 1280 + 103 的核算互证，且逐包基线均在任何写入前独立完成、与简报逐包数字
   全一致，对账可信。
3. **ov_rbac `_login` 死代码剔除**：原 conftest 定义无任何使用点（test_m9_endpoint_matrix.py:180
   的 `_login` 是测试文件自己的局部函数），换装未保留该绑定，已在 §3 注明。
4. **TrackingAsyncStream 双拷贝存留**：ov_openviking（C 类零改动纪律）与 `_ov_support/common`
   各一份——单一事实源理想让位于零改动红线，BLUEPRINT §4 已记录。
5. **中途两处自违并已修正**（各自独立提交留痕）：ov_browse 误绑 scan 补齐夹具（原包无此
   夹具，967debe 回退）；db_session 注解的 AsyncSession 误从 collections.abc 导入致一次
   全量收集失败（f102895 修正）。
6. **PG m16 库终态**留在容器中（最后一包 ov_credential 的 drop_all 后空表状态），控制器可
   自行清理：`docker exec openviking_dashboard-dev-pg psql -U postgres -c "DROP DATABASE IF EXISTS m16;"`。
7. **`open_isolated_env` 的 sync 时序归一**：ov_browse 原版在建 app 之后 sync，共享件统一为
   bootstrap 后、建 app 前 sync（overview/audit 原版时序）——create_app 不读库、lifespan 已
   替换，无可观察语义差（BLUEPRINT §2.3 记录）。

## §7 「不值得提炼」清单

见 BLUEPRINT.md §4（八项，含 C 类整包、单包夹具、语义不同变体、明文纪律扫描 helper）。
