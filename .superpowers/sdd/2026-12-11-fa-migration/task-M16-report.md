# Task M16 报告：后端测试 fixture 重建（共享测试基建提炼）

> 状态：**进行中（草稿）** —— 逐包换装前基线陆续落盘本文件，换装提交前先更新本节。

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
| tests/ov_rbac | （上一提交） | 42 passed | 42 passed（-W error 复跑亦 42 passed） | **持平** |
| tests/ov_browse | （上一提交） | 121 passed | 121 passed（-W error 复跑亦 121 passed） | **持平** |
| tests/ov_domain | （上一提交） | 79 passed | 79 passed（-W error 复跑亦 79 passed） | **持平** |
| tests/ov_user | （上一提交） | 99 passed | 99 passed（-W error 复跑亦 99 passed） | **持平** |
| tests/ov_credential | （本提交） | 25 passed | 25 passed（-W error 复跑亦 25 passed） | **持平** |

注 1：ov_rbac 原 conftest 的 `_login` helper 无任何使用点（test_m9_endpoint_matrix.py:180 的
`_login` 是测试文件自己的局部函数），换装按死代码剔除，re-export 面以 `__all__` 固定。
注 2：ov_browse 换装顺带修正 M10 评审 Minor-2 注释矛盾（no_team 账号实际不建 profile 行，
`_user` 档案行条件不满足；原注释称「有档案行」），并留档于 conftest 注释。
注 3：全量双跑基线在后台与换装并行完成——plain 跑的收集阶段在首次换装前结束，1275 =
72be703 干净树原值（简报 1243 为控制器在 bcc8c54+M10 的数字，+32 来自其后合入的
optional-tenant 等批次，简报 §5 预告以实测为准）；-W error 跑时 smoke 4 例已存在（+4）。
换装零计数变化，收尾全量预期 = 1279 passed / 103 skipped。

## §4 三项裁定

（R-1 / R-2 / R-3 核实后填写）

## §5 门禁输出

（收尾时粘贴）

## §6 非阻塞关切 / 遗留

（收尾时填写）

## §7 「不值得提炼」清单

见 BLUEPRINT.md §4（八项，含 C 类整包、单包夹具、语义不同变体、明文纪律扫描 helper）。
