# 任务 M7 报告——OV credential 插件：打码读取、显式揭露/复制、自助重签（对账表 #26–#29）

- 工作区：`D:\python-workspace\openviking_dashboard\.claude\worktrees\agent-adaee4d7a4bc2ccd7`（隔离 worktree，开工前 `git rev-parse --show-toplevel` 核验通过）
- 基线：HEAD `c4f12af` ≠ 指定基点 `d061a07`，按派发指令执行 `git merge d061a07` 对齐（无冲突，非 rebase），其后所有工作基于 `d061a07`
- 最终 HEAD：`23e8acb`

## 1. 提交清单

| 提交 | 说明 |
|---|---|
| `78ecd94` | feat(ov-credential): 凭证插件四端点——打码读取、显式揭露/复制、自助重签（对账表 #26–#29） |
| `23e8acb` | test(ov-credential): 现网凭证用例逐条移植与 C3/审计红线锁定（tests/ov_credential 包，25 例） |

## 2. 交付内容

### 2.1 插件（`backend/app/plugin/module_ov_credential/`，4 文件）

| 文件 | 内容 |
|---|---|
| `schema.py` | `OVCredentialView`（现网 `CredentialView`）/ `OVRevealedKey`（现网 `RevealedKeyOut`），字段名与前端契约 `frontend/src/api/ov/credential.ts` 逐一对齐：`endpoint / account_id / ov_user_id / has_key / key_masked / key_hint / seed_used / key_synced_at`（+ 揭露体的 `key`） |
| `service.py` | `mask_key`（现网规则逐字移植：≤8 全打码、其余留前 4 后 4、星号上限 12）、`build_view` / `get_view`（C4 解密后打码）、`expose`（reveal/copy 共用，审计 `key.view` / `key.copy` 后返回明文）、`regenerate_self`（复用 M6 `rotate_user_key`，`action="key.regenerate"`，取返回新明文进响应） |
| `controller.py` | 四端点：`GET /`（→ `/ov_credential/`）、`POST /reveal`、`POST /copy`、`POST /regenerate`；权限点 `ov:credential:view`（`Security(AuthPermission([...]))`，M6 同款接线，M9 播种前非超管 403）；**整路由绑定 `NoResponseBodyOperationLogRoute`**（M3b §6 既有路由类） |
| `__init__.py` | 包说明 |

关键接线决策：

- **C4 加解密零新写**：直接使用 M5/M6 已落的 `app/core/ov_crypto.py`（`OV_CRYPTO_SECRET` 独立承接、SHA-256 派生 Fernet、零重加密兼容存量密文）；不触 `DATA_ENCRYPTION_KEY` / `SECRET_KEY`。
- **重签零新写**：`regenerate_self` 调 `module_ov_user.service.rotate_user_key`（M6 交付），动作名传 `key.regenerate`（现网自助重签动作名，与 M6 管理面默认 `user.key.regenerate` 区分）；未绑 OV 身份 409 与 `.env` 超管 403 守卫都在 `rotate_user_key` 内（现网同序）。自助端点**不适用** `get_target_scoped` 的团队守卫矩阵（M6 报告 §8-2），直接组装 `TargetUser`。
- **409 文案口径（简报明文指令）**：「未绑 OV 身份」用 M6 统一口径 **「该账号没有 OpenViking 身份」**（现网原文「当前账号未绑定 OpenViking 身份」按简报要求被统一口径取代，已在 §5 偏差留痕）；「未托管」沿用现网原文 **「凭证尚未托管，请先重签 key」**。
- **审计不自动提交**（DEC-058 ④）：`record_audit` 仅 `db.add + flush`，随请求事务收口；三动作 detail：reveal/copy 无 detail，regenerate 仅 `{"seed_used": bool}`（现网同款），零 key 材料。
- **集合路由**：DEC-058 口径 `path="/"`（最终 `/ov_credential/`，无斜杠 307 保方法重定向），与 M6/M5 各插件同款；专项用例锁定。

### 2.2 `_SENSITIVE_KEYS` 增补（`key` / `ov_user_key`）

**M3b 已交付，本任务零改动**：`app/core/sensitive_keys.py` 的 `SENSITIVE_KEYS`（21 键）已含 `key`、`ov_user_key`、`ov_user_key_encrypted`（M3b 报告 §2.1），且 `router_class._SENSITIVE_KEYS is SENSITIVE_KEYS`；M3b 测试 `test_m3_operation_log_redaction.py` 已对 6 个新增键（含两键）参数化锁定。简报该条在 M3b 交付时即已结清，本任务核对后无需重复改动（改脱敏逻辑本身也不被允许）。

### 2.3 测试（`backend/tests/ov_credential/`，3 文件 25 用例）

- `conftest.py`：复制 `tests/ov_user/conftest.py` 的 `db` / `make_tenant` / `make_user` / `auth_factory` / `login_headers` / `ov_calls` / 双 sandbox / `_mock_redis_scan_support`（e2e 生命周期用例的改密与停用会吊销会话，需要 `scan_iter`/`mget`）+ `admin_fake`（凭证域只需 `regenerate_key` 的假件）。
- `test_credential_service.py`（11 例）：三角色矩阵与审计断言在服务层覆盖（M9 播种前非超管过不了 FA 权限点门禁，M6 同款纪律）。
- `test_api_credential.py`（14 例）：门禁接线、未绑 409、C3 响应体红线、审计、双斜杠、openapi 面、e2e 生命周期凭证段。

## 3. 现网用例 → 新用例对照表

| 现网用例（pre-fa-migration） | 新用例 | 断言要点 |
|---|---|---|
| `test_credentials.py::test_mask_rules` | `test_credential_service.py::test_mask_rules` | 打码规则 4 组逐字断言（14 位 4+6+4、≤8 全星、9 位 1 星、30 位星上限 12） |
| `test_credential_view_masked` | `test_credential_service.py::test_credential_view_masked` | 视图字段、`key_masked` 打码值、明文不出现在 model_dump、`key_hint`/`seed_used` 取自 current record、`endpoint` 取自 `OPENVIKING_BASE_URL` |
| `test_platform_admin_credentials_conflict` | 服务层 `test_platform_admin_unbound_view_409` + API 层 `test_unbound_platform_admin_credentials_409`（三端点同验） | 未绑 OV 身份 409，文案 M6 统一口径（原现网文案按简报指令被取代） |
| （现网无独立用例，三连判补强） | `test_unprovisioned_profile_row_view_409` | 两段式开通前的裸档案行同口径 409 |
| `test_pending_key_view_shape` | `test_pending_key_view_shape` | `has_key=False`、`key_masked=None`、`key_hint=None`、`seed_used=False` |
| `test_reveal_and_copy_return_plaintext_with_distinct_audit` | 服务层 `test_reveal_and_copy_return_plaintext_with_distinct_audit` + API 层 `test_reveal_and_copy_return_plaintext_via_api` | 明文返回；`key.view`/`key.copy` 各一条（action+target_id 定位）；detail_json 为 None；`target_type=dashboard_user` |
| `test_reveal_pending_conflict` | `test_reveal_pending_conflict` | 已绑身份未托管 409，现网文案「凭证尚未托管，请先重签 key」 |
| `test_credentials_require_auth` | `test_api_credential.py::test_credentials_require_auth` | 四端点匿名一律 401 |
| `test_self_regenerate_rotates` | `test_self_regenerate_rotates` | 新明文进响应、密文轮转、record `[False, True]` 翻转、新 `key_hint`、审计 `key.regenerate` 且 detail 无明文、OV 调用参数（account/ov_user_id/seed） |
| （现网 seed 语义拆分补强） | `test_self_regenerate_without_seed` | seed 缺省 → OV 调用不带 seed、`seed_used=False`（前端 `seed: null` 口径） |
| `test_self_regenerate_ov_failure_keeps_old` | `test_self_regenerate_ov_failure_keeps_old` | OV 失败透传、本地密文不动、无 `key.regenerate` 审计 |
| `test_api_users.py::test_regenerate_own_key_unprovisioned_409`（M6 对照表归 M7） | `test_self_regenerate_unprovisioned_409` | 未开通用户自助重签 409「该账号没有 OpenViking 身份」且零 OV 调用 |
| `test_keys_never_leak_across_read_endpoints` | `test_api_credential.py::test_keys_never_leak_across_read_endpoints` | `/ov_user/`、`/ov_tenant/`、`/ov_tenant/{id}`、`/ov_credential/` 四响应 grep 不到 user key 与 root key |
| `test_e2e_provisioning.py` 凭证段（M6 报告 §7.3 明文归 M7） | `test_credential_lifecycle_password_change_and_disable` | 改密→会话吊销→重登→打码视图可用→自助重签→停用 401→启用恢复 |

新增强制/防御用例（简报要求 + 接线锁定）：

| 新用例 | 锁定内容 |
|---|---|
| `test_revealing_posts_never_log_response_body` | **C3 硬红线**：三个 POST 后 `sys_operation_log.response_json` 恒 `"{}"`、明文 key 不进操作日志任何字段（`response_code=200` 前置断言防空转） |
| `test_get_view_never_produces_operation_log` | GET 不触发 `OperationLogRoute`（`OPERATION_RECORD_METHOD` 不含 GET） |
| `test_audit_detail_never_contains_key_material` | 三动作审计 detail 恒不含明文/密文 |
| `test_credential_endpoints_require_permission_pre_m9` | `ov:credential:view` 权限点接线：M9 播种前非超管四端点一律 403 |
| `test_self_regenerate_env_admin_403` | `.env` 超管自助重签 403（`rotate_user_key` 既有守卫） |
| `test_collection_route_accepts_both_slash_forms` | `/ov_credential` 307 → `/ov_credential/`（DEC-058） |
| `test_openapi_surface` | openapi 含 `/ov_credential/` 与三个 POST 子路径 |
| `test_view_success_envelope` | 成功信封形状 + 打码字段 + 无明文/密文 |
| `test_regenerate_via_api_rotates` | API 层重签全链（OV 路径/seed 透传、record 翻转、审计） |

## 4. 验收命令与原样输出（backend/ 下，`PYTHONIOENCODING=utf-8`，最终 HEAD `23e8acb`）

### 4.1 ruff（门禁 1）

```
$ uv run ruff check app/
All checks passed!
```

（ruff 配置 `fix = true`：只对 `app/plugin/module_ov_credential` 与 `tests/ov_credential` 两个新路径执行过检查/修复；对既有 `tests/` 树的全量检查曾误触发自动修复、已用 `git restore backend/tests/` 全部复原——见 §6-4。）

### 4.2 全量双跑（门禁 2）

```
$ uv run pytest -q
1065 passed, 103 skipped in 166.27s (0:02:46)

$ uv run pytest -W error -q
1065 passed, 103 skipped in 165.82s (0:02:45)
```

基线 1040 passed / 103 skipped（派发口径）+ 本任务新增 25 = 1065 passed / 103 skipped，零失败零新增 skip/xfail（简报「禁止 warning filter / skip / xfail 压告警」遵守）。

### 4.3 PG 专项（门禁 3）

每次重跑前先重置库：

```
$ docker exec openviking_dashboard-dev-pg psql -U postgres -c "DROP DATABASE IF EXISTS m7;" -c "CREATE DATABASE m7;"
DROP DATABASE
CREATE DATABASE
```

```
$ TEST_DB_TYPE=postgres TEST_DB_HOST=127.0.0.1 TEST_DB_PORT=55433 TEST_DB_USER=postgres \
  TEST_DB_PASSWORD=gate TEST_DB_NAME=m7 uv run pytest tests/ov_credential tests/ov_user -q
........................................................................ [ 58%]
....................................................                     [100%]
124 passed in 108.11s (0:01:48)
```

（25 例 ov_credential + 99 例 ov_user，全新空库首跑自举建表；随后按 M6 报告 §5.2 持久库纪律加跑第二轮「不重置直跑」，结果见下。）

第二轮（同库不重置直跑，验证 uuid 隔离与 `action + target_id` 审计定位在持久库上成立）：

```
$ TEST_DB_TYPE=postgres ... uv run pytest tests/ov_credential tests/ov_user -q   # 第二轮，未重置 m7
124 passed in 104.72s (0:01:44)
```

## 5. 偏差与关切点（非阻塞）

1. **「未绑 OV 身份」409 文案偏离现网原文（简报明文指令，非擅自改口径）**：现网 `credential_service._bound_identity` 为「当前账号未绑定 OpenViking 身份」；简报测试节与 M6 报告 §8-2 均明文要求与 M6 统一口径逐字一致，故四端点统一为「该账号没有 OpenViking 身份」。「未托管」409 无统一指令，保留现网原文「凭证尚未托管，请先重签 key」。请控制器在对账时知悉此替换的范围仅限未绑身份一种 409。
2. **`seed` 不在 `SENSITIVE_KEYS`，随操作日志请求体落库**：`POST /ov_credential/regenerate` 请求体 `{"seed": ...}` 会照常脱敏落库（`seed` 非 21 键成员），响应体不落库（C3 路由绑定）。seed 具备确定性重建 key 的能力，严格看是半敏感材料——但 M6 的管理面重签（`/ov_user/{id}/regenerate-key`）行为完全相同（同样记录 seed 请求体），本任务**不自行发明第二套口径**，维持与 M6 一致；若控制器裁定 seed 应脱敏，属 `SENSITIVE_KEYS` 一行增补 + M3b 用例清单更新，建议归 M9/M16 统一处理。
3. **API 层 happy path 的调用主体是「带 OV 身份的超管」**：M9 播种前非超管过不了 `ov:credential:view` 权限点门禁（简报已预知），故 API 层用超管（契约明文允许：按 `is_superuser` 放行、未绑 409）触发四端点成功路径；非超管的矩阵行为（user/team_admin 合法性、未开通 409、未托管 409）在服务层经 `auth_factory` 全覆盖。M9 播种权限点后无需改任何代码与测试（`AuthPermission` 放行逻辑不变）。
4. **流程留痕：ruff `fix = true` 与全树检查**：本任务曾对 `tests/` 全树跑 `ruff check`，自动修复了 62 个非本任务测试文件；发现后立即 `git restore backend/tests/` 全部复原并复核（`git status` 回到仅本任务新文件）。最终门禁 `ruff check app/` 与新路径专项检查均零告警。建议后续任务把「ruff 检查范围严格限定在自己改动路径」写进派发纪律（pyproject 的 `fix=true` 让任何越界检查都变成写操作）。
5. **`expose` 的解密次数**：现网同样是「打码解密一次 + 取明文再解密一次」（两次 `decrypt_secret`）；为逐条对齐现网行为未做合并优化（合并会让打码与揭露共用一次解密，行为等价但偏离现网代码形状），零功能差异。

## 6. 给 M9 / M19 的备注

### 6.1 审计动作名清单（本任务，现网动作名逐字对齐）

| 动作 | 触发端点 | target_type | target_id | detail |
|---|---|---|---|---|
| `key.view` | `POST /ov_credential/reveal`（#27） | `dashboard_user` | 操作者本人 `sys_user.id` | 无（detail_json 为 NULL） |
| `key.copy` | `POST /ov_credential/copy`（#28） | `dashboard_user` | 同上 | 无 |
| `key.regenerate` | `POST /ov_credential/regenerate`（#29，自助重签） | `dashboard_user` | 同上 | `{"seed_used": bool}` |

合并 M6 清单（M9 审计页筛选 / M19 迁移映射用）：`user.create`、`user.create.fail`、`user.provision`、`user.provision.fail`、`user.role.change`、`user.password.reset`、`user.enable`、`user.disable`、`user.key.regenerate`（M6 管理面）、`user.delete`、`user.delete.fail`、`user.key.issue_failed`、`auth.password.change` + 本任务 `key.view` / `key.copy` / `key.regenerate`（自助面）。注意 `key.regenerate`（自助）与 `user.key.regenerate`（管理面）是两个并存的动作名，均来自现网源码（现网 `credential_service.regenerate_self` 传 `action="key.regenerate"`，现网 `user_service.rotate_user_key` 默认 `user.key.regenerate`），筛选 UI 需同时覆盖。

### 6.2 其他备注

- **M9 播种 `ov:credential:view`**：权限点归 `module_ov_credential`（对账表 #14），授予 team_admin + user 两角色（超管不受限）；播种后非超管的凭证自助语义即恢复现网行为，代码零改动。
- **改密门禁白名单不含凭证端点**（M3b `_MUST_CHANGE_PASSWORD_WHITELIST`）：未过首登改密的用户调四端点一律 403「必须先修改初始密码」，与现网 e2e 行为一致（现网同样是门禁先拦）。
- **M19 迁移口径**：本域零新表（复用 `ov_user_profile` / `key_records` / `audit_logs`），迁移映射只涉及 audit_logs 的三动作行与 sys_operation_log 的三端点行（`response_json` 恒 `"{}"`）。
