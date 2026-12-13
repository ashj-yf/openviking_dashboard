# FA 迁移批次终审 fix wave 报告（Issues 1-5 打包修复）

2026-12-13 · 实现者：sonnet（agent worktree `agent-a9af9d56e03594a11`）· 终审出处：`final-review-report.md` §4 Minor 1-5（Issues 6-8 由控制器记档留观，本波不做）

## §0 状态与基点

- **状态**：全部 5 项修复完成，门禁全绿（ruff 通过；pytest 单跑与 `-W error` 双跑均 1282 passed / 103 skipped / 零 errors，见 §2）。
- **基点**：`c21f5ab`（终审评审终点）。开工时 worktree HEAD 在 `c4f12af`（落后 182 提交、属 c21f5ab 祖先），按开工指令 `git merge c21f5ab --no-edit` fast-forward 对齐后开工，工作区干净。
- **改动面**（7 文件，+83/−30；`upstream/`、`docs/`、`frontend/`、`deploy/` 零改动）：
  - `Dockerfile`（根）— 废弃标注
  - `README.md`（根）— 架构节改写为 FA 形态 + 历史节标注失实
  - `backend/app/plugin/module_ov_openviking/client.py` — 删 legacy fallback
  - `backend/app/core/exceptions.py` — response_validation_handler PROD 收口
  - `backend/app/core/dependencies.py` — get_current_user 设置 `request.state.ctx`
  - `backend/tests/test_m3_operation_log_redaction.py` — ctx 行为配套断言（2 用例）
  - `backend/tests/test_ov_support_smoke.py` — 恒真断言修正

## §1 逐项处置

### Issue 1：根 Dockerfile 失效 + 根 README 架构失实

- **Dockerfile**：头部（`# syntax` 行后）加 9 行废弃标注块：说明 stage 1 仍是 React/npm 时代形态（`COPY frontend/package-lock.json` + `npm ci`）、前端 M12 起已迁移 pnpm + Vue3、package-lock.json 不存在故构建必败；新部署路径指向 `deploy/`（docker-compose.yml + backend.Dockerfile + nginx.conf，使用说明 `deploy/README.md`）；文件整体保留仅作历史参考。原 54 行构建逻辑一行未动。
- **README.md**：
  - 架构节整体改写：架构图更新为 Vue3 SPA (FA web) + FastAPI（FA 基座 + OV 插件六域 42 操作）+ PostgreSQL/Redis + OpenViking Server；要点四条（前端 Vue3/Element Plus/pnpm、后端 FA v3.4.1 基座 + `app/plugin/module_ov_*` 六域 42 操作、存储 PG+Redis 双库兼容、部署 `deploy/` 四服务容器编排并显式声明根 Dockerfile 已废弃）；并加引导句「历史版本的 React SPA / SQLite 形态已废弃」。身份模型/双链路两条要点仍然属实（OV 对接语义未变），保留。
  - 「目录结构」「启动」两节同为旧形态失实内容，按同一纪律（标注失实、不删除）各加一行「历史参考」标注并指向现行布局与 `deploy/README.md`，正文保留不动。
- **核验结论**：`deploy/README.md` 实态为「四服务容器（Nginx/Backend/PostgreSQL/Redis）+ 两卷」，README 新文案按实态写「四服务容器编排」——终审任务描述中的「5 容器」实为「5 项部署资产」计数，未照抄以免再引入失实表述。

### Issue 2：client.py legacy fallback 死代码

- **改动**：`_get_ov_config()`（原 :52-74）删除 `try: from app.config.setting import settings as fa_settings / except ImportError: from app.core.config import get_settings` 双路径，改为直接函数内 `from app.config.setting import settings` 并返回 FA settings 三字段。函数内延迟导入保持不变（模块导入期不依赖 FA settings，ov_openviking conftest 以 `importlib` 引导的时序不受影响）。docstring 更新并注明删除依据。
- **为什么这样改**：`backend/app/core/config.py` 实测不存在（全仓 grep 仅剩 client.py 自引用与 conftest 注释），fallback 命中只会抛 ModuleNotFoundError——比原始配置缺失错误更难诊断；直接导入使失败语义唯一。
- **行为核验**：正常路径（FA settings 可导入）前后完全一致：同模块、同三字段、同 float 转换。`tests/ov_openviking/test_ov_client.py::test_get_ov_config_prefers_fa_settings`（stub 替换 `app.config.setting`）无需改动即兼容；ov_openviking conftest 的 `_REAL_GET_OV_CONFIG` 引用（`real_ov_config` fixture）函数对象不变。

### Issue 3：exceptions.py response_validation_handler PROD 收口

- **改动**：`response_validation_handler` 返回处（原 :256）`data=exc.body` 改为 `expose_data = exc.body if settings.ENVIRONMENT != EnvironmentEnum.PROD else None` 再传入，与同文件 `custom_exception_handler`（:217）收口形态逐字对齐（含注释说明动机）。
- **为什么这样改**：响应体由服务端产生（可能是凭证揭露接口的明文 key 的来源数据结构），ResponseValidationError 的 `exc.body` 在 PROD 外泄与既有收口纪律不一致；该 handler 返回 500 属服务端故障路径，日志侧已记录脱敏 errors，响应侧收口不影响诊断。

### Issue 4：router_class.py:140 的 `request.state.ctx` 无设置点

- **上游形态核验**（只读，upstream 零改动）：
  - 消费点：`upstream/fastapiadmin-v3.4.1/backend/app/core/router_class.py:119` 与本仓 :140 逐字一致——`str(getattr(getattr(request.state, "ctx", None), "user_username", None) or "unknown")`；
  - 设置点：upstream 全仓 grep `state.ctx`/`user_username` **无任何设置点**（仅 logger.py 的无关 `extra["ctx"]`）——上游同为 FA 模板预留缺失态；
  - 消费属性唯一为 `user_username`，无其他 ctx 属性消费。
- **处方落点**：按处方「上游缺失态 → 最小实现」分支，在 `app/core/dependencies.py::get_current_user` 认证成功后（`_authenticate` 返回即设置，先于改密门禁）：`request.state.ctx = SimpleNamespace(user_username=auth.user.username, user_id=auth.user.id)`。属性名与上游消费点（`user_username`）对齐；`user_id` 随行携带供后续消费（消费点只读 username，id 不参与判定）。router_class.py 消费点一行未动，`or "unknown"` 兜底形态保留（不走认证依赖的请求如探针路由、登录端点本身仍落 "unknown"，语义合理）。
- **为什么落 dependencies.py**：`get_current_user` 是全部认证 HTTP 路由的公共依赖（业务控制器直接依赖它），且签名已持有 `request`；WebSocket 握手走 `websocket_authenticate` 不经过此处，与操作日志仅覆盖 HTTP 路由的消费面对齐。
- **既有断言影响**：全 tests/ grep 无操作日志 `username` 字段断言（既有 OperationLog 用例只断言 request_path/request_payload/response_json/response_code）；`test_m3_operation_log_timing.py` 探针不带认证依赖（ctx 不设置，username 仍 "unknown"），不受影响。**未更新任何既有断言**，另加 2 个配套用例（见 §3）。

### Issue 5：test_ov_support_smoke.py:153 恒真断言

- **改动**：`test_package_conftest_bindings` 尾部断言改写：原 `assert all(not name.startswith("_ov_support") for name in sys.modules if "ov_openviking" in name and name.endswith("conftest"))` 过滤的是 `sys.modules` **键名**（`"ov_openviking.conftest"` 永不以 `_ov_support` 开头 → 恒真），改为先 `import ov_openviking.conftest as ovk_cf`，再按模块 `__dict__` 实际绑定判断：`assert not any(name.startswith("_ov_support") for name in vars(ovk_cf))`；顺带删除因此失去使用者的函数内 `import sys`。
- **为什么选 `__dict__` 而非源码串检查**：与文件内既有的 `getattr(cf, name)` 绑定断言风格一致，检查的是运行时实态（import 成功才绑定），且不受注释/docstring 提及 `_ov_support` 字样的误伤；`ov_openviking/conftest.py` 实态自包含（零 `_ov_support` 引用），断言成立。
- **覆盖说明**：M10 WeakSet 泄漏检测已由 ov_browse conftest 承担（docstring 既有说明），本断言职责仅剩「C 类零改动」锁定，改写后语义真实成立。

## §2 门禁输出

三项门禁全绿，数字与原样输出见文末「门禁终态」一节（与之一致）。

## §3 断言更新说明

- **未更新/删除任何既有断言**（终审预警的「操作日志 username 相关断言」经全量 grep 确认不存在）。
- **新增 2 个配套用例**（`backend/tests/test_m3_operation_log_redaction.py`，复用该文件既有的 `_login`/`_latest_operation_log` 基建，后者返回 dict 补充 `username` 字段；探针路由新增 `/m3probe/auth-echo` 挂 `Depends(get_current_user)`）：
  1. `test_operation_log_username_comes_from_auth_ctx`：登录 admin 后带 token 请求认证探针，断言落库 `username == "admin"`（锁定 Issue 4 主行为）；
  2. `test_operation_log_username_stays_unknown_without_auth_dependency`：无认证依赖的请求 username 仍 "unknown"（锁定兜底形态不回归）。
- `test_ov_support_smoke.py` 的恒真断言为改写（非删除），语义见 §1 Issue 5。

## §4 关切

1. **ctx 只覆盖 HTTP 认证路由**：登录端点本身、探针类无认证依赖路由、WebSocket 场景的日志 username 仍为 "unknown"——与上游消费点形态一致，属预期语义；若运维要求登录日志也记用户名，需另行立项（登录时用户名来自表单而非 ctx）。
2. **worktree 全新 venv**：本 worktree 首次 `uv run` 自动创建 `.venv` 并安装 67 包（uv 报 hardlink 降级为 copy 的警告，无碍）；门禁在该 venv 下跑出，与基线环境同版本锁定（uv.lock frozen）。
3. **根 README 未重写历史节**：目录结构/启动两节正文按处方保留旧文（历史参考），仅加标注；若后续要彻底重写为现行布局，属文档批次另立。

## 门禁终态

1. **ruff**（范围严格限定 5 个改动 Python 文件：`app/core/dependencies.py`、`app/core/exceptions.py`、
   `app/plugin/module_ov_openviking/client.py`、`tests/test_m3_operation_log_redaction.py`、
   `tests/test_ov_support_smoke.py`）：

   ```
   All checks passed!
   ```

2. **pytest 全量单跑**（`PYTHONIOENCODING=utf-8 uv run pytest -q`）：

   ```
   1282 passed, 103 skipped in 288.31s (0:04:48)
   ```

   基线 1280 passed / 103 skipped；偏离 +2 passed = 本波新增的 2 个配套用例
   （`test_operation_log_username_comes_from_auth_ctx` /
   `test_operation_log_username_stays_unknown_without_auth_dependency`），skip 数不变、零 fail、
   无 skip/xfail 压制。

3. **pytest `-W error` 双跑**（`PYTHONIOENCODING=utf-8 uv run pytest -W error -q`）：

   ```
   1282 passed, 103 skipped in 287.53s (0:04:47)
   ```

   零 errors（基线 M10 后形态一致：全量警告中无升级为 error 的项）。

4. 前端门禁不适用（本波无 `frontend/src` 改动）。
