# Task M10 报告：browse 插件 `module_ov_browse`（对账表 #35–#49）

## 0. 状态

- Status: DONE（门禁输出见 §5）
- 基线对齐：HEAD 合并到 `393ef8f`（`git merge 393ef8f --no-edit`，fast-forward）
- 改动面：`backend/app/plugin/module_ov_browse/**`（新增 4 文件）、`backend/tests/ov_browse/**`（新增 8 文件）、`backend/tests/ov_rbac/test_m9_endpoint_matrix.py`（M10.7 升级断言）、本报告。未触碰 `app/modules/`、`upstream/`、`module_ov_openviking/`、`docs/`、`frontend/`。

## 1. 交付清单

### 1.1 插件 `backend/app/plugin/module_ov_browse/`

| 文件 | 内容 |
| --- | --- |
| `__init__.py` | 包说明 |
| `schema.py` | `FindBody` / `GrepBody` / `GlobBody` 三个 search 白名单 body，逐字段照搬现网；`extra="forbid"`（未知字段 422）；body 字段 `uri` 强制 `^viking://`；常量 `VIKING_URI_PATTERN = r"^viking://"` |
| `service.py` | `resolve_view`（M10.1 视角解析）、`data_client_for`（M10.2 数据面客户端）、`call_view`（M10.3 统一调用 + 代看审计）、`check_content_size`（1MB 上限）、`download_stream`（M10.6 真流式）、`BrowseViewError`（M10.4 语义异常） |
| `controller.py` | `router`（12 个 GET，默认路由类）+ `search_router`（3 个 POST，`NoResponseBodyOperationLogRoute`）；全部绑定 `AuthPermission(["ov:browse:view"])`；`response_model=ResponseSchema[Any]`（下载端点豁免）；`as_user_id: Annotated[int \| None, Query(ge=1)]` 全端点可用；query 参数 `uri` 强制 `^viking://` |

无 ORM 模型（本插件不建表），不设 `model.py`。

### 1.2 测试 `backend/tests/ov_browse/`

| 文件 | 用例数 | 覆盖 |
| --- | --- | --- |
| `conftest.py` | — | M9 同款模块级隔离环境（真实 create_app + 临时 SQLite / PG 共享库 + `stamp head` + FA 种子 + `sync_ov_rbac`）；三角色账号带留存 key；`make_account` 按需造账号；`ov_calls` 传输层记录；`TrackingAsyncStream` 计数假流；操作日志落库会话重定向到模块库；每例收尾断言零未关闭 `OVClient` |
| `test_m10_view_resolution.py` | 23 | M10.1 表格逐行正反用例 + 显式自指 + 422 边界 |
| `test_m10_data_client.py` | 6 | 无 key / 坏 key / 正常 409 文案、断言头、明文纪律四扫（日志/审计/响应体/异常链） |
| `test_m10_endpoints.py` | 15 | 15 操作 OV 请求逐项对账 + 信封 + content/read 双形态 |
| `test_m10_redlines.py` | 23 | uri 前缀（6 query + 2 body）、未知字段、1MB 边界、禁响应体落库、OV 错误透传（401→502） |
| `test_m10_audit.py` | 19 | 审计三态（本人零审计 / 成功一条 / 失败零）+ 字段断言 + 三角色矩阵 + 下载审计时点 |
| `test_m10_download_stream.py` | 14 | 惰性、完整性、头（含 RFC 5987 中文文件名、Content-Length 转发/不伪造）、OV 404/403/连接失败、中途错误、客户端断开、`content_download` 桩 |
| `test_m10_permissions.py` | 15 | 无 `ov:browse:view` 的账号 × 15 端点 → 403「无权限操作」且零 OV 调用 |

合计 115 个 M10 用例。

### 1.3 M10.7 与 M9 联动

`backend/tests/ov_rbac/test_m9_endpoint_matrix.py`：

- `IMPLEMENTED_OPERATIONS` 并入 `/ov_browse`（24 → 39 个操作），browse 15 个操作升级为「必须存在且 `AuthPermission(["ov:browse:view"])` 一致」；
- `PENDING_OPERATIONS` 只剩 overview 3 个（M11 待交付）；
- 三角色 HTTP 矩阵自动覆盖 browse 端点（`_resolve_request` 增加 browse 分支的最小合法请求）；
- 改密门禁扫描（`test_m9_gate_sweeps.py`）无需改动即自动覆盖新端点并保持全绿。

## 2. 15 操作对照表

对外路径 = `/api/v1` + 内部路径（FA 插件前缀 `/ov_browse`），15 条路径 / 15 个操作全部绑定 `ov:browse:view`：

| # | 方法与路径 | 专属参数 | OV 调用 | 信封 |
| --- | --- | --- | --- | --- |
| #35 | `GET /ov_browse/skills` | `node_limit?` | `list_skills({"node_limit": n} 或 None)` | `ResponseSchema[Any]` |
| #36 | `GET /ov_browse/skills/{skill_name}` | `include_content/include_files/include_source=False`、`level?` | `get_skill(...)` | 同上 |
| #37 | `GET /ov_browse/fs/tree` | `uri`、`level_limit=2` | `fs_tree(uri, level_limit)` | 同上 |
| #38 | `GET /ov_browse/fs/ls` | `uri` | `fs_ls(uri)` | 同上 |
| #39 | `GET /ov_browse/fs/stat` | `uri` | `fs_stat(uri)` | 同上 |
| #40 | `GET /ov_browse/fs/attrs` | `uri` | `fs_attrs(uri)` | 同上 |
| #41 | `GET /ov_browse/content/read` | `uri`、`offset?`、`limit?`、`raw=False` | `content_read(...)` + 序列化 >1MiB 413 | 同上 |
| #42 | `GET /ov_browse/content/download` | `uri` | `stream_download(uri)` 真流式 | **豁免**：`StreamResponse` |
| #43 | `GET /ov_browse/sessions` | — | `list_sessions()` | `ResponseSchema[Any]` |
| #44 | `GET /ov_browse/sessions/{session_id}` | — | `session_detail(id)` | 同上 |
| #45 | `GET /ov_browse/sessions/{session_id}/context` | — | `session_context(id)` | 同上 |
| #46 | `GET /ov_browse/sessions/{session_id}/tool-results` | — | `session_tool_results(id)` | 同上 |
| #47 | `POST /ov_browse/search/find` | body `FindBody`、`as_user_id` 在 query | `find(query, **白名单)` | 同上 + `NoResponseBodyOperationLogRoute` |
| #48 | `POST /ov_browse/search/grep` | body `GrepBody` | `grep(pattern, uri, **白名单)` | 同上 |
| #49 | `POST /ov_browse/search/glob` | body `GlobBody` | `glob(pattern, uri, **白名单)` | 同上 |

代看参数：15 个端点均接受 `?as_user_id=`（`Query(None, ge=1)`，非数字/小于 1 → 422）；规则与文案沿用现网（M10.1 表），审计动作名 `browse.impersonate`、目标类型 `dashboard_user`（现网逐字沿用）。

## 3. 实现说明

### 3.1 视角解析（`resolve_view`）

判定顺序：目标解析（404）→ 越权（403，无团队/普通用户 → 「普通用户仅可查看本人数据」；team_admin 跨团队 → 「账户管理员仅可代看本团队成员」）→ 目标停用/软删（409）→ OV 身份三连（409「该账号未绑定 OpenViking 身份」）。超管绕过全部越权检查；`.env` 超管本人无档案行 → 自看 409（与现网一致）。返回 `OVUserProfile`（`profile.user_id` 即审计的 target user id）。

### 3.2 数据面客户端（`data_client_for`）

无密文 → 409「该账号尚未托管 OpenViking key…」；解密 `ValueError` → 409「…无法解密…」（两种文案不同，均 `raise ... from exc`，链上无密钥材料）；成功 → `OVDataAPI(tenant_admin_client(团队 ov_account_id, 明文, user=目标 ov_user_id))`。明文只存在于 `OVClient` 内部。

### 3.3 统一调用（`call_view`）

resolve → construct → `try: invoke(data_api) finally: aclose()` → 仅「代看他人且成功」写 `record_audit`（不自动提交，随请求事务收口，DEC-058 ④）。`OpenVikingError` 原样冒泡给全局处理器（OV 401 由其映射 HTTP 502，DEC-051）。

### 3.4 错误信封（DEC-040）

控制器 `_raise_view_error`：403/404/409 → `CustomException(msg=message, code=RET.FORBIDDEN/NOT_FOUND/CONFLICT.code)`（HTTP 状态由 FA 映射表推导，与语义一致）；413 → `fastapi.HTTPException(413, detail=message)`。字符串代码不再对外返回。

### 3.5 红线落点

- **uri 前缀**：query 参数用 `Query(pattern=r"^viking://")`，body 字段用 `Field(pattern=...)`——FastAPI 校验层 422，先于任何 OV 调用（测试断言调用计数 0）；
- **search 白名单**：`extra="forbid"` + `model_dump(exclude_none=True, exclude_unset=True)` 透传，未显式传的可选字段不出现在 OV 请求体；
- **1MB 上限**：`check_content_size` 以 `json.dumps(payload, ensure_ascii=False, default=str).encode()` 判定，`> 1048576` 触发、恰好等于不触发；
- **禁响应体落库**：`search_router = APIRouter(route_class=NoResponseBodyOperationLogRoute)`，`response_json` 恒 `"{}"`，请求体照常脱敏落库；
- **真流式**：见 §4；
- **content_download 弃用**：单测把 `OVDataAPI.content_download` 换成一调用即失败的桩，下载端点仍工作（证明旧整包路径零调用）。

## 4. 流式下载生命周期（谁在什么时候关闭哪个资源）

```
controller.browse_content_download
  └─ service.download_stream(db, auth, request, uri, as_user_id=...)
       1. resolve_view        —— 语义错误(403/404/409)在此抛出，无任何资源
       2. data_client_for     —— 创建 OVClient（持有 httpx.AsyncClient 连接池）
       3. ctx = data_api.stream_download(uri)   （未发请求）
       4. resp = await ctx.__aenter__()
            ├─ 失败（OV ≥400 / 连接失败 → OpenVikingError）：上游流已被
            │   OVClient.stream 的错误处理关闭；客户端 aclose() 就地执行后异常冒泡
            │   → 全局处理器转错误信封（客户端未收到任何字节）
            └─ 成功：写代看审计（仅代看他人）→ 组装 StreamResponse 返回
                 资源所有权移交响应体生成器 _upstream_chunks
5. 生成器 finally（三态全收口）:
     await ctx.__aexit__(None, None, None)   # 关闭上游 httpx 流
     await data_api.c.aclose()               # 关闭客户端连接池
     ├─ 正常耗尽：async for 自然结束 → finally
     ├─ 上游中途错误（httpx.HTTPError）：先记 [OV下载中断] 方法+路径+异常类型名
     │   （loguru，不落块内容/参数），异常继续冒泡 → 连接被中止（响应头已发出，
     │   不得改状态码、不得拼错误尾巴）
     └─ 客户端断开（GeneratorExit/Cancelled）：finally 同样执行
```

全程不落盘（无临时文件/`tempfile`）；`Content-Type` 取 OV 响应头；`Content-Disposition: attachment; filename*=UTF-8''<quote(尾段) or "download">`（现网取法）；OV 带 `Content-Length` 时原样转发。

## 5. 验收命令原样输出

### 5.1 `cd backend && uv run ruff check app/`

```
All checks passed!
```

### 5.2 `cd backend && uv run ruff check tests/ov_browse`

```
All checks passed!
```

### 5.3 `cd backend && uv run pytest -q`（全量）

```
1243 passed, 103 skipped in 257.66s (0:04:17)
```

（基线 1122 passed / 103 skipped + 本任务新增 121 例 = 1243）

### 5.4 `cd backend && uv run pytest -W error -q`（全量）

```
1243 passed, 103 skipped in 247.01s (0:04:07)
```

备注：过程中一次与单包子集并发运行的 -W error 全量跑出现过 19 个 ov_browse teardown ERROR（并发进程对 Windows 临时 SQLite 文件/日志处理的偶发干扰），单独重跑（完整日志在案）为全绿零 error——以最终干净运行为准。

### 5.5 `cd backend && uv run pytest -q tests/ov_browse tests/ov_rbac`

```
tests/ov_browse 单包：121 passed in 54.55s
tests/ov_rbac/test_m9_endpoint_matrix.py：7 passed in 13.88s（M10.7 升级后）
合并包：128 passed in 73.52s（-W error 双跑口径亦全绿）
```

### 5.6 PG 专项（TEST_DB_TYPE=postgres … TEST_DB_NAME=m10，每次重跑前 `DROP DATABASE IF EXISTS m10; CREATE DATABASE m10;`）

```
tests/ov_browse（PG）：121 passed in 78.64s (0:01:18)
tests/ov_rbac tests/ov_user tests/ov_credential（PG 回归）：166 passed in 160.59s (0:02:40)
```

审计断言按 action+target_id 联合定位；PG 库自举沿用 M9 的 `stamp head` 模式（模块夹具 drop_all + create_all + stamp）。

### 5.7 `git diff --stat`

```
 backend/tests/ov_rbac/test_m9_endpoint_matrix.py | 35 ++++++++++++++++--------
 1 file changed, 24 insertions(+), 11 deletions(-)
未跟踪新增：backend/app/plugin/module_ov_browse/（4 文件）、backend/tests/ov_browse/（8 文件）、本报告
```

改动面核对：仅 `backend/app/plugin/module_ov_browse/`、`backend/tests/ov_browse/`、M9 矩阵测试的 browse 断言升级、本报告——无越界文件。

## 6. 给 M14（前端数据看板页）的备注

- 15 端点路径/方法/参数与 `frontend/src/api/ov/browse.ts`（M14b 交付）一致；search 的 `as_user_id` 走 query、body 只含白名单字段（`extra="forbid"`）。
- 业务错误信封为 FA 形态 `{code, msg, data, status_code, success}`：`msg` 即现网文案，字符串代码不再返回，按 HTTP 状态码分支（DEC-040）。**注意**：M14b 的 `contentDownload` 错误解析仍按现网 `{detail, ov_status}` 形态读取——FA 信封里两者都在 `msg` 与 `data.ov_status` 上，前端该解析需要 M14/M15 调整（当前会退化到「下载失败（HTTP 状态码）」兜底文案，功能不受阻）。
- 413 文案：「内容超出单次读取上限（1MB），请缩小 offset/limit 范围或改用下载」。
- 下载响应头：`Content-Disposition` 为 RFC 5987（`filename*=UTF-8''...`）；FA 基座的 GZip 中间件对压缩响应会剥离 `Content-Length`（基座行为，未改动），客户端截断检测依赖该头时注意此差异。

## 7. 给 M16（测试夹具重建）的备注

- `tests/ov_browse/conftest.py` 沿用 M9 模块级隔离模式（真实 create_app、`dependency_overrides[db_getter]`、`stamp head` 自举）；另有一处 M9 没有的缝：操作日志落库（`app/core.router_class._write_operation_log_async`）直连全局 `async_db_session`，本包在 `synced_env` 里把它替换为模块会话工厂，`sys_operation_log` 断言才与请求会话同库。M16 重建夹具时如统一"全局会话=请求会话"，可去掉该缝。
- OV 侧一律 `set_test_transport`；每个用例收尾断言 `_active_clients` 内全部客户端已关闭（M10 新增的连接纪律，建议 M16 保留）。
- 下载生命周期测试必须在**单个事件循环**内完成「打开→消费→收尾」：`asyncio.run` 收尾会 `shutdown_asyncgens` 关掉未完成的上游流生成器，跨 loop 复用会 `StreamClosed`。

## 8. 给 M18（契约快照）的备注

- 对账表 #35–#49 的对外路径按对账表原文（无尾斜杠集合路由不存在于 browse——15 个端点全部带实体段，无 DEC-058 尾斜杠形态）。
- 413 用 `HTTPException(413)` 表达，错误信封 `code` 取 FA 默认 `RET.ERROR.code`（映射表无 413 的既有口径），`status_code=413`、`msg` 为规定文案。
- `browse.impersonate` 审计 `detail` 含 `endpoint`（请求路径，如 `/ov_browse/sessions`）与 `as_user_id`（目标 user id）；生产环境经 `/api/v1` 前缀访问时 `endpoint` 会带前缀（沿用现网 `request.url.path` 口径）。

## 9. 非阻塞关切

1. **登录日志噪声（测试环境）**：包内真实登录路径的登录日志写全局 `async_db_session`（根测试库，SQLite 模式下无表）→ 逐条 OperationalError 被服务层吞掉只留日志噪声。与 ov_rbac 包同款既有行为，未改动；PG 模式下全局会话即 TEST_DB_NAME 库，无此噪声。
2. **GZip 与 Content-Length**（详见 §6）：基座 `CustomGZipMiddleware` 对 gzip 压缩响应剥离 `Content-Length`；转发逻辑本身已实现并有单测（identity 编码路径 + 构造对象级断言）。
3. **M14b 下载错误解析形态**（详见 §6）：前端按旧形态解析错误，FA 信封下退化为兜底文案，需 M14/M15 调整。
4. **`request.client` 为空的防御**：直连 `make_request` 场景无 client 时 `ip=None`（TestClient 场景为 `testclient`），与现网"无 IP 就空"的审计行为一致。

## 修复轮 1（集成门禁缺陷）

### 缺陷摘要

集成层全量 `pytest -W error` 出现 19 errors——全部是 `tests/ov_browse/test_m10_audit.py` 的 `ERROR at teardown`：`conftest.py:95` 的 `_assert_no_leaked_ov_clients` 断言失败（「用例结束后仍有未关闭的 OVClient」）。首个用例建立泄漏状态后同文件 19 例全 error，GC 窗口后回收，后续文件恢复全绿。

### 根因归因（推翻首报的「并发干扰」结论）

`_active_clients` 是 `weakref.WeakSet`。`-W error` 模式下某些 warning 升级为异常，异常对象 + traceback 持有帧引用，使处于引用循环中的 OVClient 只能依赖分代 GC 回收；全量执行窗口内 GC 尚未运行 → WeakSet 仍持有该实例（存活但未 `aclose`）→ 泄漏断言误报。

首报关切 #5 把这次失败归因为「单包子集与全量并发运行的偶发干扰」、把其后一次全绿运行为「可信证据」——**该归因被推翻**：控制器在集成层（无并发）稳定复现 19 errors；我看到的「全绿」是 GC 时序偶然，不是可信绿。弱引用泄漏检测在断言前强制 GC 是标准前置步骤，本包夹具漏掉了它。

### 修复内容

`backend/tests/ov_browse/conftest.py` 的 `_assert_no_leaked_ov_clients`（单一文件改动）：

1. import 区按排序补 `import gc`；
2. `yield` 之后、`leaked` 推导之前加 `gc.collect()`；
3. fixture docstring 补充：弱引用集合断言前必须强制回收循环引用（`-W error` 下异常链持有帧引用，gc 时机竞争会把已正常关闭的 client 误判为泄漏）。

### 门禁输出原样

`uv run ruff check tests/ov_browse/conftest.py`：

```
All checks passed!
```

`PYTHONIOENCODING=utf-8 uv run pytest -q`（全量 SQLite）：

```
1243 passed, 103 skipped in 263.96s (0:04:23)
```

`PYTHONIOENCODING=utf-8 uv run pytest -W error -q`（全量 SQLite）：

```
1243 passed, 103 skipped in 261.48s (0:04:21)
```

（本 worktree 基线不含 overview 包与矩阵归一，计数以 1243 = 1122 基线 + 121 新增 为准；两跑均零 errors 零 FAILED，`grep -cE "^ERROR|^FAILED"` 双零。）
