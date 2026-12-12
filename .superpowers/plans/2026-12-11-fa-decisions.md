# FA 迁移 · 自主决策台账（供事后审计）

| 项 | 内容 |
| --- | --- |
| 文件 | `.superpowers/plans/2026-12-11-fa-decisions.md` |
| 用途 | 执行期间凡「本来需要询问用户」的问题，先自行裁定并在此落盘：问题、备选方案、选择、理由、代价与回滚方式 |
| 口径 | 2026-12-12 起用户授权执行方独立负责、不再中途询问。条目只追加不改写；需纠正时新增条目并引用原编号 |
| 关联 | 计划 `2026-12-11-fa-migration.md` · 对账表 `2026-12-11-fa-contract-mapping.md` · 看板 `../sdd/2026-12-11-fa-migration/dashboard.md` |

> 1. 方案文档 `docs/superpowers/plans/2026-12-11-fastapiadmin-migration.md` 位于本 worktree 未初始化的 `docs/` 子模块内，执行期间不可达；以下裁定以 `.superpowers/plans/` 下的计划与对账表为据，相对方案原文均为暂定。
> 2. 对外且不可逆的动作（推送、发布、删除数据）一律默认不做；确有必要时同样记为一条。

**优先审计项**（有工作树外影响或偏离计划原文）：DEC-002（git 配置）、DEC-003（分支）、DEC-004（`docs` tag 延后）、DEC-006（上游改动口径）、DEC-016 / DEC-021（M12 提前开工及其返工）、DEC-018（前端基线非全绿）、DEC-023（配置名与 `SECRET_KEY` 语义）、DEC-025（生产强制 `.env` 超管并停用种子账号）、DEC-026（新口令收紧）、DEC-029（M3 不提交空迁移）。

## 2026-12-12

### DEC-001 先提交已拍板的计划与看板，再开工 M1
- **状态**：已执行（`424a749`）
- **问题**：指令「使用 subagent 开始工作」没有回答此前的二选一（先提交两份已拍板文档，还是直接开工 M1）。当时工作区有这两份文档的未提交修改，而 M1 子 agent 会在同一工作树提交。
- **备选**：A 先把两份文档单独提交为基线再派发 M1；B 不提交，由 M1 顺带提交；C 停下来再问一次。
- **选择**：A。
- **理由**：M1 的评审范围按 `BASE..HEAD` 计算，脏工作区会把 140 行计划修订混进 M1 的 diff；内容已由用户逐条拍板，提交只是落盘。
- **代价与回滚**：未推送；`git reset --soft 285ab02` 可撤回提交并保留改动。

### DEC-002 在主仓库本地 git 配置写入提交身份
- **状态**：已执行；**影响主仓库的全部 worktree 与主检出**
- **问题**：全局配置设了 `user.useconfigonly=true` 且没有 `user.name` / `user.email`，任何 `git commit` 直接报 `Author identity unknown`（M1 首次提交即失败）。
- **备选**：A 在仓库本地配置（`D:/python-workspace/openviking_dashboard/.git/config`）写入 `user.name=御风`、`user.email=eternallyyf@163.com`；B 每条提交命令用 `-c user.name=… -c user.email=…` 或 `GIT_AUTHOR_*` 环境变量临时注入；C 改全局配置；D 停下来问。
- **选择**：A。
- **理由**：仓库历史提交全部是该身份，无需猜测；B 要求每个子 agent 的每次提交都带参数，多个独立 worktree 并行时无法保证；C 波及本机所有仓库。
- **代价与回滚**：主检出及其它 worktree 今后未显式指定身份的提交都会落到这个身份（其它会话此前如何提供身份未知）。撤销：`git config --unset user.name && git config --unset user.email`。

### DEC-003 迁移提交落在 `analyze-project-analysis`，而非计划写的 `feat/fa-migration`
- **状态**：执行中，收尾时处理
- **问题**：计划头写明分支为 `feat/fa-migration`；当前 Orca worktree 检出的是 `analyze-project-analysis`（起步时两者同指 `285ab02`），本地不存在 `feat/fa-migration` 分支。
- **备选**：A 在当前分支继续提交，全部完成后在最终提交上建立本地 `feat/fa-migration`（可快进），不推送；B 现在把 worktree 切到新建的 `feat/fa-migration`；C 另开 worktree 承载 `feat/fa-migration` 并搬运已产生的提交。
- **选择**：A。
- **理由**：Orca worktree 与分支名绑定，中途切换有打乱其状态的风险；起点相同，最终快进即可，不需要改写历史。
- **代价与回滚**：收尾前 `origin/feat/fa-migration` 不含迁移提交。是否推送、是否给 worktree 改名留给用户决定。

### DEC-004 M1 对账表的落盘位置；`docs/` 子模块 tag 延后
- **状态**：已执行（`9ed02a0`）
- **问题**：计划要求 M1「打 `pre-fa-migration` tag（主仓 + docs）」并产出对账表，但没有指定对账表路径；`docs/` 是未初始化的子模块，本 worktree 内无法在其上打 tag。
- **备选**：A 对账表写入纳入版本控制的 `.superpowers/plans/2026-12-11-fa-contract-mapping.md`，主仓 tag 照打，`docs` 仓 tag 登记为延后项；B 初始化 `docs/` 子模块后把对账表写进 `docs/` 并补打 tag；C 对账表只放被 git 忽略的 SDD 工作区。
- **选择**：A。
- **理由**：B 需要访问子模块远端并改变 worktree 的子模块状态，属于工作树外副作用，且 `docs/` 是独立仓库；C 会被 `git clean -fdx` 清掉，也无法跨设备审计。
- **代价与回滚**：`docs` 仓（`c2b13b7`）暂无同名回滚锚点，事后 `git tag pre-fa-migration c2b13b7` 即可补上。

### DEC-005 M2 整体替换 `backend/`，旧代码只经 tag 读取
- **状态**：已下达 M2
- **问题**：FA 后端与旧后端都叫 `backend/`，而 M4–M11、M16 需要持续对照旧代码与旧测试。
- **备选**：A 旧 `backend/` 整体替换，旧代码经 `git show pre-fa-migration:<path>` 读取；B 把旧后端保留为 `backend_legacy/`；C 新后端放 `backend_fa/`。
- **选择**：A。
- **理由**：B / C 会在仓库里留下两个 `app` 包，pytest、ruff、import 极易串包；Dockerfile 与计划路径都是 `backend/`；tag 已保证旧代码不丢。
- **代价与回滚**：子 agent 取旧代码要多一条 git 命令；要看完整旧树时 `git worktree add <dir> pre-fa-migration` 即可。

### DEC-006 「定制只在 `app/plugin/` 与 `app/core/`」的执行口径
- **状态**：执行口径，逐任务适用
- **问题**：全局约束写「定制只在 `app/plugin/` 与 `app/core/` 桥接面」，但计划自己的 M2 就要求改 `app/__init__.py`、`app/api/v1/routers.py`、`app/scripts/initialize.py`、`app/config/setting.py`、`pyproject.toml`；密码哈希兼容只能改 `app/utils/password_util.py`（冻结的登录链路直接调用它）。字面执行不可行。
- **备选**：A 硬红线定为「不改 `upstream/`、不改 `app/modules/`」；`app/core/`、`app/config/`、`app/utils/`、`app/scripts/`、`app/api/`、`app/__init__.py`、`main.py`、`alembic/`、`pyproject.toml` 允许必要的最小改动，每个任务在报告里列出「上游文件改动清单」；B 严格字面执行，把密码兼容等需求挪进 `app/modules/` 实现；C 用 import 期 monkeypatch 绕开。
- **选择**：A。
- **理由**：B 触碰的是更重要的红线；C 隐蔽、难审计。A 把偏离显式化，日后升级 FA 时可按清单逐条对照。
- **代价与回滚**：上游漂移点增多，升级时合并成本上升；清单随各任务报告可查。

### DEC-007 路由前缀口径：对外 `/api/v1/…`，OpenAPI 快照记内部路径
- **状态**：已写入 M1 对账表，M18 落地
- **问题**：FA 用 `FastAPI(root_path="/api/v1")`，插件挂在 `/ov_*`、内置模块挂在 `/system`、`/monitor`。需要明确对外路径与快照、测试里的路径口径，否则 Nginx、快照、`contract-check` 会各说各话。
- **备选**：A 对外统一 `/api/v1/ov_*`（Nginx `location /api/v1` 原样转发），OpenAPI 快照记内部路径、由 `servers` 声明 `/api/v1`；B Nginx 剥掉 `/api/v1` 再转发；C 插件直接挂到 `/api/v1/ov_*`，放弃 `root_path`。
- **选择**：A。
- **理由**：与上游默认行为一致；B 要改 Nginx 且与上游 docker 配置相悖；C 会让内置模块与插件的路径口径分裂。
- **代价与回滚**：后端同时接受带与不带 `/api/v1` 的请求（`root_path` 的固有行为），`contract-check` 需做路径归一；是否收紧为只认带前缀请求留到 M20 评估。

### DEC-008 密码哈希兼容：按格式分派校验，不做自动重哈希
- **状态**：下达 M3
- **问题**：现网用 bcrypt（`$2b$`），FA `PwdUtil` 只认 pbkdf2-sha256，存量用户迁入后无法登录。计划只评审了 OV user key 密文（C4），没有覆盖密码哈希。
- **备选**：A 让 `PwdUtil.verify_password` 按哈希格式分派：`$2a/$2b/$2y$` 走 bcrypt 校验，其余走原逻辑；不自动重哈希，用户下次改密自然换成 pbkdf2；B 登录成功后自动重哈希（需要在冻结的登录服务之后加钩子）；C 迁移时给全员重置密码。
- **选择**：A。
- **理由**：C 不可接受；B 要在冻结模块外绕出登录后钩子，复杂且隐蔽；A 改动最小（仅 `app/utils/password_util.py`，依据 DEC-006）。
- **代价与回滚**：需要引入 `bcrypt` 依赖（M2 已要求）；长期不登录的存量用户保留 bcrypt 哈希，无功能影响。

### DEC-009 敏感端点「禁响应体落库」的挂载方式
- **状态**：下达 M3 / M7 / M10
- **问题**：计划要求 `credentials` 揭露端点与 `browse/search/*` 的响应体不得写入 `sys_operation_log`，但没规定实现方式；FA 的 `OperationLogRoute` 默认对所有非 GET 请求记录响应体。
- **备选**：A 在 `app/core/router_class.py` 提供显式开关，由这些端点逐个绑定；B 在日志写入路径维护一份按路径匹配的全局清单；C 改 `app/modules/system/log` 的写入服务。
- **选择**：A。
- **理由**：C 违反 `app/modules/` 零改动；B 的清单远离端点定义，新增端点容易漏；A 在端点处可见，且落在允许改动的范围。
- **代价与回滚**：漏绑不会报错，由 M16 的专项回归（断言 `sys_operation_log` 不含这些端点的响应体）兜底。

### DEC-010 `KeyRecord` 部分唯一索引双方言声明
- **状态**：下达 M6
- **问题**：现网只声明了 `sqlite_where`，PostgreSQL 下不会生成部分唯一索引。
- **备选**：A 同一索引同时声明 `sqlite_where=text("is_current")` 与 `postgresql_where=text("is_current")`；B 按方言分别维护迁移分支；C 放弃部分唯一索引，改在服务层保证。
- **选择**：A，并在 SQLite 与 PostgreSQL 上各验证一次「第二条 `is_current` 行被拒绝」。
- **理由**：B 让迁移链分叉；C 在并发下保证不了唯一。
- **代价与回滚**：谓词在某一方言下不生效时，上述测试会直接暴露；修正只涉及一处模型声明与一条迁移。

### DEC-011 团队隔离（`tenant_id`）的落点
- **状态**：下达 M3 / M5 / M6
- **问题**：FA `Permission.data_scope` 不能按 `tenant_id` 隔离（已实证）；计划要求「在 CRUD / Service 层单点注入」，但没规定这个单点放哪。
- **备选**：A 在 `app/core/` 放一个不导入插件模型的上下文与校验函数（携带 `tenant_id`、`ov_role`、`is_env_admin`、`must_change_password`），各插件 CRUD 调用；B 放在 `module_ov_user` 的 service 里，其它插件反向依赖它；C 每个插件 controller 各写一份过滤。
- **选择**：A。
- **理由**：鉴权依赖在 `app/core/dependencies.py`，它需要这些字段；core 反向 import 插件会造成层次倒置与循环导入；C 正是评审关注点里点名的散落风险。
- **代价与回滚**：core 引用插件表只能用字符串外键；若日后 core 确需插件类型，再把函数下沉到插件层。

### DEC-012 过渡期（M2–M17）门禁口径
- **状态**：执行口径
- **问题**：全局约束要求每任务 `pytest -W error` 全绿、`ruff check app/` 零告警、`contract-check` 通过；但 M2 替换后端后，300 个旧用例到 M16 才重建完，旧 `contract-check` 到 M18 才适配。逐字执行会让 M2–M17 全部「不达标」。
- **备选**：A 「全绿」指当前树里存在的测试全绿，用例数量等价在 M16 闭合、契约门禁在 M18 闭合；B 保留旧测试目录并允许长期红；C 每个任务补写等量旧用例。
- **选择**：A。
- **理由**：B 让门禁长期失效；C 与任务拆分重复。
- **代价与回滚**：M2–M15 期间测试数量远少于现网，回归保护变弱；M16 出口判据为覆盖全部 49 个操作，缺口在那里集中暴露。

### DEC-013 前端目录：FA 的 `frontend/web` 直接落到 `frontend/`
- **状态**：已下达 M12
- **问题**：计划 M12 的交付物写的是 `frontend/web/src/views/`，而仓库现有前端、`frontend/contract/openapi.json`、`frontend/scripts/contract-check.mjs` 都在 `frontend/`，且明确不引入 `frontend/app/`。
- **备选**：A 把 FA `frontend/web` 的内容落到 `frontend/`，`contract/` 与 `scripts/` 原位保留；B 照搬上游结构放 `frontend/web/` 并挪动 `contract/`、`scripts/`；C 新旧前端并存。
- **选择**：A。
- **理由**：没有 `frontend/app/` 时 `frontend/web/` 这一层没有意义；A 让 M18 与 Dockerfile 的路径都不用变。
- **代价与回滚**：与上游目录层级差一层，对照上游文件时需注意；改回只是移动目录加改 3 处路径。

### DEC-014 执行顺序：后端与契约冻结先于前端页面
- **状态**：主线顺序（M12 例外见 DEC-016）
- **问题**：M12 依赖「M3 + 契约冻结」，M18 依赖 M9 / M10 / M11；按编号顺序做会让前端在后端接口未定型时开工。
- **备选**：A M2–M11 → M16 → M18 冻结快照 → M12–M15 → M17 → M19 → M20；B 按编号顺序；C 前后端同时开工、后补契约。
- **选择**：A。
- **理由**：前端只对一份冻结快照编程，避免返工。
- **代价与回滚**：前端整体后移。

### DEC-015 并发与隔离方式（总并发上限 4）
- **状态**：执行中
- **问题**：用户要求在串行 SDD 流程上增加 1–2 个并发、总数不超过 4；SDD 默认同一工作树串行，因为单个任务的评审范围 `BASE..HEAD` 不能混入别的任务的提交。
- **备选**：A 每个并行任务一个独立 worktree、各自分支，完成后按依赖顺序 cherry-pick 回集成分支，集成后重跑门禁；B 多个 agent 共用主工作树，只靠路径不重叠约束；C 不并发。
- **选择**：A；实现类 2–3 个并行，含评审类不超过 4 个。
- **理由**：B 的提交在同一分支交错，评审范围无法干净切分，还有误暂存他人文件的风险；A 的代价是一次 cherry-pick 加一次集成验证。
- **代价与回滚**：各任务只在「没有其它任务改动」的树上验证过，任务间接口问题要到集成后才暴露——每合入一个任务都在集成分支重跑门禁，红了就恢复对应实现 agent 修。worktree 建在主仓库 `.claude/worktrees/` 下，任务结束后清理。

### DEC-016 M12 提前到与 M2 并行（偏离「M12 依赖 M3 + 契约冻结」）
- **状态**：已执行
- **问题**：为了用上并发额度，M12（前端骨架 + 登录壳）在 M3 与契约冻结之前就开工了。
- **备选**：A 提前开工，理由是它只对接上游 v3.4.1 已冻结的 FA 内置接口；B 等 M3 与 M18 完成后再做；C 只先做与接口无关的部分（裁剪、构建）。
- **选择**：A。
- **理由**：登录、登出、取当前用户都是 FA 内置接口，不随后续任务变化；前端是整条链里工作量最大的阶段（15 人日），提前开工缩短总周期。
- **代价与回滚**：与后端的桥接约定可能漂移——这一点已经发生，见 DEC-021。

### DEC-017 M1 以「带关切完成」回报后直接进入评审
- **状态**：已执行
- **问题**：M1 回报 `DONE_WITH_CONCERNS`，三条关切：前端基线 3 条环境兼容失败；旧 `pyproject.toml` 未声明 `ruff` 且 FA 密码哈希与现网不兼容；`docs/` 子模块 tag 延后。
- **备选**：A 按「关切属于观察项则记录并进入评审」处理；B 先处理完关切再评审。
- **选择**：A。
- **理由**：三条都不影响 M1 自身交付物的正确性，且均已各有去处（DEC-018、M2 与 DEC-008、DEC-004）。
- **代价与回滚**：无。

### DEC-018 前端基线 3 / 237 失败：原样记录，不修旧测试
- **状态**：已记录（看板第三节）
- **问题**：M1 实跑现网前端 `npm test` 为 234 通过 / 3 失败（exit 1）。失败归因为本机 Node v24.16.0 × jsdom 25 的 `Blob.text`、`AbortSignal` 兼容性；看板此前的「221 通过」在本机无法复现为全绿。
- **备选**：A 原样记录读数与归因，继续执行；B 先修旧 React 前端的 3 个用例；C 安装 Node 22 重跑求证。
- **选择**：A。
- **理由**：旧前端在 M12 会被整体替换，修它没有价值；C 要在本机装另一套 Node 运行时，超出仓库范围。归因依据是堆栈与 API 行为（jsdom 25 的 `Blob` 没有 `text()`，其 `AbortSignal` 不被 Node 24 的 fetch 接受），不是跨版本重跑得到的。
- **代价与回滚**：「迁移前基线」在本机不是全绿，前端测试这一行不能当作全绿锚点。如需确认归因，在 Node 22 下跑一次 `npm test` 即可证实或证伪；M17 重建测试时避开同款 DOM 环境。

### DEC-019 M3 增补 C3 范围：登出与刷新令牌的裸 JWT 请求体
- **状态**：已写入对账表，下达 M3
- **问题**：M1 评审发现 FA `OperationLogRoute` 只对 JSON 对象里的键做脱敏；`POST /system/auth/logout` 与 `POST /system/auth/token/refresh` 的请求体是裸 JSON 字符串（JWT），会原样写入 `sys_operation_log.request_payload`。计划的 C3 清单没有这两项。
- **备选**：A 纳入 M3，在 `app/core/router_class.py` 对这两个路径屏蔽请求体落库；B 不处理（上游既有行为）；C 关闭全局操作日志。
- **选择**：A。
- **理由**：违反本项目的审计红线（令牌、密钥不得明文落库）；改动点在 `app/core/`，不碰 `app/modules/`。
- **代价与回滚**：对上游行为的一处有意偏离，列入 M3 的上游改动清单。

### DEC-020 M4 测试与旧 conftest 解耦
- **状态**：已通知 M4
- **问题**：M4 在旧代码树上开发，测试目录位于 `backend/tests/` 之下，会自动加载旧 `backend/tests/conftest.py` 与旧 `app.core.config`；M2 合入后两者都不存在。
- **备选**：A 要求 M4 测试自包含（自带 conftest、只打桩自己的配置读取函数、显式标记 asyncio），并用 `--confcutdir=tests/ov_openviking` 证明不依赖根 conftest；B 等集成后红了再修；C M4 推迟到 M2 合入之后。
- **选择**：A。
- **理由**：成本只是一条附加验收命令；B 会多一轮修复循环；C 白白放弃一个可并行的任务。
- **代价与回滚**：无。

### DEC-021 前后端「改密门禁」桥接契约以对账表为准
- **状态**：已通知 M12
- **问题**：M12 派发时对账表尚未产出，我在 M12 简报里自行约定：改密页调用 FA 原生 `PUT /system/user/password/change`；`must_change_password` 从 `/system/user/current/info` 读取；拦截器识别 `403 + data.reason === "password_change_required"`。M1 对账表（已过评审）的口径不同：改密页只调 `POST /ov_user/change-password`，OV 上下文（含 `must_change_password`）来自 `GET /ov_user/me`。
- **备选**：A 以对账表为准并通知 M12 改向；B 维持 M12 简报的约定，让后端（M3 / M6）反过来适配前端；C 两套并存。
- **选择**：A，并去掉 403 `reason` 钩子——前端只凭 `/ov_user/me` 的 `must_change_password` 做路由拦截，后端 403 作为纵深防御走通用错误提示。
- **理由**：对账表是经评审的契约，且有源码依据：FA 的 `CurrentUserOutSchema` 属于冻结代码，不会返回 `must_change_password`；FA 的改密服务不会清除门禁标记。FA 的异常处理器在生产环境会把响应 `data` 置空，依赖 `data.reason` 的前端逻辑上线后会静默失效。
- **代价与回滚**：M12 已按旧约定写的改密接口封装与守卫取数需要返工。若后端日后提供等价的 403 机器可读原因，可再加拦截器分支，不影响主路径。

### DEC-022 隔离 worktree 的创建基点是 `master`，不是集成分支
- **状态**：已发生，已加防护
- **问题**：用隔离 worktree 派发的 3 个子 agent，其分支都是「Created from c4f12af」（主检出 `master` 的 HEAD）。M2、M12 的分支随后被快进到当时的集成分支顶端（`424a749`、`9ed02a0`），M4 的没有——它在 `master` 的旧代码树上完成移植并提交（`2f3ca65`）。`master` 缺少 BRW 提交与 FA 快照：`backend/app/services/openviking/` 比 `pre-fa-migration` 少 138 行，`test_ov_data_browse.py` 不存在。
- **备选**：A 核对 M4 产物后按原样进入评审，评审以 `pre-fa-migration` 为移植基准；B 让 M4 把提交变基到集成分支后重做验收；C 废弃 M4 的提交、在正确基点上重派。
- **选择**：A。
- **理由**：已做函数级核对——M4 的 5 个模块覆盖 `pre-fa-migration` 的全部 `def` / `class`（无缺失，仅新增 `stream`、`_get_ov_config` 等），4 个测试文件的旧用例名全部保留（用例数 8→22、7→9、10→11、10→11）；M4 只新增文件，cherry-pick 到集成分支不会冲突。B / C 的收益只是让它提前看到同样的旧代码，而它已经从正确来源取到了。
- **代价与回滚**：函数体级别的移植保真度不在这次核对范围内，交由 M4 评审按 `git show pre-fa-migration:<path>` 逐文件比对；M4 合入后照例在集成分支重跑门禁。后续每次隔离 worktree 派发都在指令里写明：先确认 HEAD 等于指定基线提交，不等则 `git merge --ff-only` 后再开工。

### DEC-023 配置项沿用现网变量名；`SECRET_KEY` 的语义冲突由 `OV_CRYPTO_SECRET` 承接
- **状态**：已下达 M2 / M4
- **问题**：我在 M2、M4 简报里自拟了 `OPENVIKING_ROOT_API_KEY`、`OPENVIKING_TIMEOUT_SECONDS`、`ADMIN_USERNAME` / `ADMIN_PASSWORD`。现网 `.env.example` 用的是 `OPENVIKING_ROOT_KEY`、`HTTP_TIMEOUT_SECONDS`、`FIRST_ADMIN_USERNAME` / `FIRST_ADMIN_PASSWORD`。另外现网的 `SECRET_KEY` 是「留存 OV user key 的 Fernet 主密钥」，FA 的 `SECRET_KEY` 是 JWT 密钥，同名不同义。
- **备选**：A 沿用现网变量名，只有 `SECRET_KEY` 改名为 `OV_CRYPTO_SECRET`；B 用新名字，由 M20 写一份 `.env` 迁移对照表；C 沿用现网名，并让 `OV_CRYPTO_SECRET` 为空时回落到 `SECRET_KEY`。
- **选择**：A，并明确禁止 C 的回落。
- **理由**：A 让现网 `.env` 只改一个变量名就能用于新版本；B 增加部署出错面。回落会让系统在 `OV_CRYPTO_SECRET` 缺失时「看起来正常」，等到有人轮换 JWT 密钥时存量密文全部不可解。
- **代价与回滚**：已在运行的 M2 / M4 需要改名（已通知）；M20 的部署文档要写明「原 `SECRET_KEY` 的值填入 `OV_CRYPTO_SECRET`，`SECRET_KEY` 换成新的随机值」。

### DEC-024 演示模式按真实机制处理，不新增无效配置项
- **状态**：已下达 M2
- **问题**：我给 M2 的简报要求新增 `DEMO_ENABLE: bool = False` 配置项。核实后发现 v3.4.1 的 `DEMO_ENABLE` 不是配置项，而是 `sys_params` 表里的 `demo_enable` 参数，由 `RequestLogMiddleware` 经 Redis 读取；为真时所有非 GET 请求都会被拒。
- **备选**：A 不加配置项，改为验证全新库默认关闭并加回归测试，在 env 模板里说明；B 仍加一个配置项并用它覆盖 `sys_params`；C 只改 compose 的环境变量。
- **选择**：A。
- **理由**：B 在应用里造出第二条控制路径，与 FA 的参数管理页互相覆盖；C 不影响应用内判断。
- **代价与回滚**：compose 层的 `DEMO_ENABLE` 变量如何生效留给 M20 核实并写入部署文档。

### DEC-025 生产环境必须配置 `.env` 超管，并停用其余种子账号
- **状态**：启动校验已下达 M2，其余下达 M3
- **问题**：现网的超管账密以 `.env` 为权威来源（启动时同步入库、UI 不可改），未配置且库中无可用 admin 时拒绝启动。FA 则在空库里种入 `super`、`admin`（都是超管）和 `user`，口令是公开的默认值。
- **备选**：A 沿用 `.env` 权威超管：配置了就在启动时创建或刷新（口令、超管位、启用位）；生产环境强制要求配置这一对，并停用其余种子账号；B 只做启动同步，不停用其它种子账号；C 完全沿用 FA 的种子账号。
- **选择**：A。
- **理由**：B / C 会让生产环境留着公开口令的超管账号。现网「拒绝启动」的保底在 FA 下形同虚设（空库永远「有可用 admin」），所以改成生产环境强制配置。
- **代价与回滚**：开发与测试环境不受影响（FA 自带测试依赖种子 `admin`）；生产环境少配这一对会拒绝启动，错误信息一次性列全。停用只针对三个种子用户名，不碰之后创建的账号。

### DEC-026 新口令采用 FA 的强度规则，旧口令不做强度校验
- **状态**：下达 M3 / M6，已通知 M12
- **问题**：现网只要求口令 8–128 位；FA 要求同时覆盖字母 / 数字 / 符号中的两类。两套规则并存会让同一个口令在 FA 内置改密接口被拒、在 OV 接口通过。
- **备选**：A 新口令统一采用 FA 规则，校验旧口令时不做强度检查；B 全部沿用现网的 8–128 位；C 两套并存。
- **选择**：A。
- **理由**：存量用户的旧口令可能只含一类字符，校验旧口令时若套用强度规则，他们将永远改不了密；新口令收紧没有这个风险，且与 FA 内置接口一致。
- **代价与回滚**：比现网更严，属于有意收紧；如需放宽只改一处校验函数。

### DEC-027 OV 身份在 core 中的读取方式
- **状态**：下达 M3
- **问题**：`must_change_password` 门禁在 `app/core/dependencies.py` 的 `get_current_user` 里生效（冻结的 `app/modules/` 控制器都直接依赖它），但所需字段在 `ov_user_profile` 表里，这张表由 M6 的插件定义；core 不应 import 插件模型。
- **备选**：A core 在调用时通过 `MappedBase.metadata.tables["ov_user_profile"]` 取表对象、按列名查询，表不存在时视为无 OV 身份；B 插件在 import 时向 core 注册加载函数；C core 自己复制一份表定义；D 把表定义放进 core。
- **选择**：A。
- **理由**：C 会出现两份表定义；D 违反「插件模型放在 `app/plugin/*/model.py`」的约定；B 引入可变全局状态和注册顺序问题。A 只依赖表名与列名这两个字符串约定，与 DEC-011 的字符串外键同一性质。
- **代价与回滚**：列名改动不会在 core 侧产生编译期错误，靠 M16 的集成测试保证一致。

### DEC-028 `OpenVikingError` 处理器的位置
- **状态**：下达 M3
- **问题**：C2 要求 `OpenVikingError` 走独立的 `ErrorResponse` 处理器（不能复用 FA 的 `CustomException`，后者在生产环境会清空 `data`）。异常类在插件包里（M4），处理器若放进 core，core 就反向依赖插件。
- **备选**：A 处理器函数放在插件包内、在应用工厂里注册；B 放进 `app/core/exceptions.py` 并在函数内延迟 import 插件；C 把异常类搬到 core、插件再导出。
- **选择**：A。
- **理由**：处理器与异常类放在一起最内聚；B 仍然是 core 依赖插件；C 要改动 M4 已完成的文件和测试。
- **代价与回滚**：注册点在应用工厂而不在 `handle_exception`，需在评审中确认它在应用创建阶段完成注册、先于任何请求生效。

### DEC-029 Alembic：首条随库迁移在 M5 产生，M3 只验证机制
- **状态**：下达 M3
- **问题**：计划写 M3 交付「PG / SQLite 双兼容首条 Alembic revision」，但 M3 阶段还没有任何 OV 插件表；FA 自身不随库提交迁移历史（空库用 `create_all` 加 `stamp head`，开发环境启动时自动生成）。
- **备选**：A M3 验证迁移机制在两种方言下可用（空库自举、已有库升级、模型与库无差异），首条真实迁移随 M5 的 tenant 模型一起提交；B M3 提交一条空迁移占位；C 把 FA 全部系统表写成一条基线迁移。
- **选择**：A。
- **理由**：空迁移没有信息量；C 与 FA 的空库自举流程重复，并会在已有开发库上重复建表。
- **代价与回滚**：迁移策略从 M5 / M6 起才真正受到检验，由 M16 / M19 的双库门禁把关。

### DEC-030 隔离 worktree 的子 agent 无法写到自己的 worktree 之外
- **状态**：已知约束，流程已调整
- **问题**：我要求子 agent 把报告写到主检出的 SDD 目录，但 harness 限制 agent 只能写自己的 worktree，M4 的报告因此落在了它的 worktree 里。
- **备选**：A 报告写在 agent 自己 worktree 内的同名相对路径，由控制器拷回；B 让 agent 把报告提交进仓库；C 取消 worktree 隔离。
- **选择**：A。
- **理由**：报告是过程产物，不应入库；C 会失去隔离。
- **代价与回滚**：worktree 被清理前必须先把报告拷走。

### DEC-031 本机双库门禁使用一次性的 PostgreSQL 容器
- **状态**：镜像已拉取（`postgres:16-alpine`），容器在使用时启动、用完删除
- **问题**：附加约束 A1 要求关键迁移与集成门禁在真实 PostgreSQL 上跑通 `TEST_DB_TYPE=postgres`，而本机既没有 PostgreSQL 服务，也没有镜像。
- **备选**：A 用 Docker 起一个一次性容器（绑定 `127.0.0.1:55432`，仅本机可达，任务结束后删除）；B 在本机安装 PostgreSQL 服务；C 只跑 SQLite，PostgreSQL 留到部署时再验证。
- **选择**：A。
- **理由**：C 违背 A1；B 是超出仓库范围的系统安装。A 留下的痕迹只有一个镜像和一个可随时删除的容器。
- **代价与回滚**：占用约 310MB 磁盘与一个本地端口；`docker rm -f` 与 `docker rmi` 即可还原。生产 Compose 里 PostgreSQL 的大版本与它保持一致（16）。

### DEC-032 审计插件与领域模型的归属（计划缺口）
- **状态**：下达 M5 / M9
- **问题**：计划的任务表里没有任何任务负责 `audit_logs` 表、审计落库函数和 `module_ov_audit` 的两个端点（对账表 #30、#31）；而 M5 的「创建团队」就要写审计，M6 的模型（`ov_user_profile`、`key_records`）又是 M5 建初始 team_admin 的前提。
- **备选**：A M5 扩为「领域基座 + tenant 插件」——定义 4 张 OV 表（`tenants`、`ov_user_profile`、`key_records`、`audit_logs`）、首条 Alembic 迁移、审计落库函数、tenant 的 6 个操作；`module_ov_audit` 的两个查询端点并入 M9；B 把模型与审计基座并入 M3；C 新增一个任务号。
- **选择**：A。
- **理由**：M3 已经承载 6 项 core 桥接，再加数据模型会过大；新增任务号会打乱计划与看板的编号对照。A 让「建团队 → 建初始管理员 → 写审计」这条链在同一个任务里端到端完成并被一起评审。
- **代价与回滚**：M5 的 diff 变大（模型 + 迁移 + tenant 插件）；看板里 M5 的人日仍按计划记 1.0。

### DEC-033 `audit_logs` 增加冗余列 `tenant_id`
- **状态**：下达 M5
- **问题**：对账表要求 `team_admin` 只能看本团队的审计，并要求团队隔离「显式按 `tenant_id` 单点注入」。现网 `audit_logs` 没有团队列，只能通过 `actor_user_id` 关联用户表再取团队；用户被删除后（外键置空）这条关联就断了。
- **备选**：A 新增可空的 `tenant_id` 列（带索引，外键指向 `tenants`、删除时置空），写入时取操作者的团队，查询时按它过滤；B 沿用现网结构，查询时关联用户表；C 把团队快照写进 `detail_json`。
- **选择**：A。
- **理由**：B 在用户删除后无法确定归属，且每次查询都要多表关联；C 无法建索引。A 让团队过滤成为单列条件，正是评审关注点 3 要求的「单点」。
- **代价与回滚**：比现网多一列；M19 迁移时由旧库的用户关联回填。如不需要，改一处模型与一处过滤即可。

### DEC-034 OV 域的删除沿用现网的物理删除
- **状态**：下达 M5 / M6
- **问题**：FA 的 `sys_user` 带 `is_deleted` 软删除字段，FA 自己的用户删除接口是软删除；现网的「销户」「删团队」是物理删除（级联清掉密钥记录），删除后同名账号可以重建。软删除会把已加密的 OV user key 留在库里，并永久占用登录名。
- **备选**：A OV 域走物理删除：`ov_user_profile`、`key_records`、`tenants` 以及被销户的 `sys_user` 行都真正删除（`audit_logs.actor_user_id` 按外键置空，操作者姓名保留）；B 全部软删除；C 软删除并在删除时给登录名加后缀。
- **选择**：A。
- **理由**：销户的安全含义是密钥与档案必须消失；现网用户习惯了删除后可以重建同名账号。B 两者都做不到，C 只是权宜之计。
- **代价与回滚**：同一张 `sys_user` 表在 FA 内置页面里是软删除、在 OV 用户页里是物理删除，两种语义并存，需要在 OV 用户页的删除确认文案里写明「不可恢复」。FA 表里以整数记录的 `created_id` 等列会指向已删除的用户（现网也是如此）。

### DEC-035 OV 表的公共列：不带软删除字段与 `uuid`
- **状态**：下达 M5
- **问题**：FA 的 `ModelMixin` 自带软删除字段和两个引用 `status` 列的索引，子类必须有 `status` 列；OV 表没有状态位。
- **备选**：A 在 core 定义一个精简混入（`id`、`created_time`、`updated_time`），OV 模型继承 `MappedBase` 加这个混入；B 给每张 OV 表加一个没有实际意义的 `status` 列以便使用 `ModelMixin`；C 直接继承 `MappedBase`，每张表各写一遍公共列。
- **选择**：A。
- **理由**：B 是为了复用而加冗余列；C 是重复代码。
- **代价与回滚**：OV 表没有 `uuid` 与 `is_deleted`，结构与 FA 内置表不完全一致；现网的 `created_at` 在 M19 迁移时写入 `created_time`。`key_records.dashboard_user_id` 改名为 `user_id`（指向 `sys_user.id`），M19 迁移脚本按此映射。

### DEC-036 页面路由沿用现网路径，菜单行以绝对路径为键
- **状态**：下达 M9（菜单与角色种子）、M13 / M14（页面）、M15（门禁与首页跳转）
- **问题**：计划与对账表只定了后端 API 路径，没有定前端页面路径。M9 要往 `sys_menu` 写 OV 页面的菜单行（含 `route_path` / `component_path`），M13 / M14 要按它落视图，两边必须事先对齐。现网页面路径是 `/overview`、`/tenants`、`/tenants/:id`、`/users`、`/audit-logs`、`/credentials`、`/browse/{skills,search,resources,sessions}`。
- **备选**：A 沿用现网路径，页面作为一级菜单直接挂在侧栏顶层（「数据看板」保留为一个目录，下挂四页），与现网侧栏一致；B 全部收进一个新的一级目录 `/ov/*`（`/ov/tenants` 等），侧栏更整齐；C 改用 FA 的目录加二级菜单结构并重命名页面。
- **选择**：A。
- **理由**：页面属于业务面的迁移而不是重做，用户的路径习惯和侧栏顺序都应保留；FA 前端路由加载器明确支持「一级叶子菜单自动包 Layout」，无需改上游；团队管理员与普通用户登录后看到的侧栏与现网相同。B 让非超管多一层目录，C 同时改了路径和名称，返工面最大。
- **口径**（M9 / M13 / M14 / M15 直接使用）：
  - 一级页面：`/overview` 总览看板、`/tenants` 团队管理、`/users` OV 用户、`/audit-logs` 操作审计、`/credentials` 我的凭证；目录 `/browse` 数据看板下挂 `/browse/skills`、`/browse/search`、`/browse/resources`、`/browse/sessions`。
  - 视图路径（菜单行 `component_path` 相对 `frontend/src/views/`）：`ov/overview/index`、`ov/tenant/index`、`ov/user/index`、`ov/audit/index`、`ov/credential/index`、`ov/browse/{skills,search,resources,sessions}/index`。
  - 团队详情 `/tenants/:id` 不写菜单行，由 M13 在前端静态路由里定义为隐藏页（高亮 `/tenants`），访问由后端 `ov:tenant:query` 兜底。
  - 登录后的首页跳转沿用现网规则（平台管理员 → `/tenants`，团队管理员 → `/users`，普通用户 → `/credentials`），由 M15 实现。
- **代价与回滚**：FA 前端使用 hash 路由，地址栏由现网的 `/tenants` 变为 `/#/tenants`，旧书签会落到首页再按角色跳转，这是沿用 FA 基座带来的变化，本裁定不处理。OV 一级菜单的排序值与 FA 保留目录（系统管理、监控管理、接口管理）相同，并列时按行 id 排序，平台管理员可在菜单管理里调整。若改选 B，需要改 M9 的菜单种子并同步 M13 / M14 / M15 的路径常量，改动集中且不涉及后端接口。

### DEC-037 权限种子在启动时只补不删，只修结构字段
- **状态**：下达 M9
- **问题**：19 个 `ov:*` 权限点是 `sys_menu` 里的数据行，两个 OV 角色（`ov_team_admin`、`ov_user`）及其授权也是数据。FA 的种子导入只在空表时执行一次，已有的库不会拿到这些行；对账表 4.1 同时把 FA 的「角色管理」「菜单管理」页列为承载这些授权的界面。启动对账如果每次都把授权重置回矩阵，平台管理员在界面上的调整会在重启后丢失；如果完全不对账，已有库就永远缺这些行。
- **备选**：A 启动时只创建缺失的行和授权、修复权限标识等结构字段，不删除、不覆盖展示字段；B 每次启动把授权重置为对账表矩阵；C 不做启动对账，把 OV 行直接追加进 FA 的 `sys_menu.json` 种子。
- **选择**：A。
- **理由**：C 对非空库无效，M19 从现网搬迁等场景都会落到非空库；B 让界面授权形同虚设。服务层本来就按对账表逐条守护（团队隔离、`.env` 超管、最后一位管理员等），权限点只是第一道门，界面调整授权不会绕过这些守护。
- **代价与回滚**：管理员在界面上多授的权限不会被启动对账收回；如果需要「恢复默认矩阵」，在角色管理里取消勾选后重启即可（对账只补齐矩阵内的授权）。识别 OV 行的键是绝对路由路径，OV 路径与 FA 保留目录不重名。

### DEC-038 团队管理员的审计范围改用冗余的 `tenant_id` 列
- **状态**：下达 M9（`module_ov_audit` 两个端点）
- **问题**：现网 `GET /audit-logs` 对团队管理员的收窄方式是「actor 的用户 id 在本团队成员之中」的子查询，操作人被删除后这些行对团队管理员就不可见。DEC-033 已给 `audit_logs` 增加冗余列 `tenant_id`，写入时取操作人所属团队。
- **备选**：A 直接按 `audit_logs.tenant_id == 操作人团队` 过滤；B 照搬现网的子查询；C 两者都加。
- **选择**：A。
- **理由**：B 需要再关联用户表，且用户删除后审计行从团队视角消失，不利于审计追溯；A 一条等值条件即可，跨团队隔离语义与 M5 / M6 一致。C 是多余条件。
- **代价与回滚**：与现网的可见行为差异：操作人被销户后，其历史审计行对团队管理员仍然可见（平台管理员本来就全量可见）。若审计要求「随操作人删除而隐藏」，把过滤条件换回子查询即可，接口契约不变。

### DEC-039 参数校验异常不得把提交值写进日志
- **状态**：下达 M3（M3.3b）
- **问题**：为 M10 确定 413 的表达方式时核对了 FA 的异常处理器：`validation_exception_handler` 把 FastAPI 的 `exc.errors()` 原样写进应用日志，并在非 PROD 环境放进响应 `data`；`response_validation_handler` 对响应数据同样处理。在本机 FastAPI 0.162 / pydantic 2.14 上实测，每条校验错误都带 `input`（用户提交的原始值）：新口令不满足长度时是口令明文，请求体有多余字段时是该字段的值，请求体整体类型不符时是整段请求体。改密、建用户、建团队这些接口一旦有字段校验不过，提交的口令就会进入应用日志。
- **备选**：A 在 FA 的处理器里做通用脱敏（敏感字段名、整个请求体、容器型输入的 `input` 一律去掉；非 DEV 环境全部去掉；响应校验异常一律去掉），日志与响应都用脱敏后的结果；B 只在 OV 插件的请求模型上加自定义校验器避免触发；C 在各个端点外面再包一层 try/except；D 不处理，记为已知风险。
- **选择**：A。
- **理由**：泄漏点在基座层，所有带口令或密钥字段的接口都会经过它（包括 FA 内置的登录、重置密码）。B 管不到「多余字段」「整体类型不符」这两种情况，也管不到 FA 内置接口；C 是在每个端点重复同一件事；D 与「口令与密钥不得进入日志」的红线直接冲突。
- **代价与回滚**：多改一个上游文件 `app/core/exceptions.py`（两个处理器各改一处，加一个纯函数），列入上游改动清单；非 DEV 环境的 422 响应不再带 `input`，前端排错时少一个字段，`loc` / `type` / `msg` 保留。撤回时把两个处理器恢复为直接使用 `exc.errors()` 即可。

### DEC-040 browse 语义错误改用 FA 错误信封，不再返回字符串代码
- **状态**：下达 M10
- **问题**：现网 browse 的 403 / 404 / 409 / 413 语义错误返回 `{"detail": {"code": ..., "message": ...}}`，前端可以按 `detail.code`（如 `BROWSE_FORBIDDEN`、`OV_KEY_MISSING`、`CONTENT_TOO_LARGE`）分支。FA 的业务错误只有一个信封，`data` 在 PROD 环境会被置空，而且它的业务码到 HTTP 状态的映射表里没有 413。
- **备选**：A 错误统一走 FA 信封，HTTP 状态码与 `msg` 沿用现网；字符串代码放进 `data`（非 PROD 才有）；B 字符串代码干脆不返回，前端按 HTTP 状态码与 `msg` 处理；C 修改 FA 的 `RET` 枚举与映射表，新增 413 与一组 OV 专用业务码。
- **选择**：B。413 用 `HTTPException(413)` 表达，其余用 `CustomException` 加 FA 已有的 `RET` 码。
- **理由**：A 的行为随环境变化，前端不能依赖；C 要改 `app/common/enums.py` 与 `app/core/exceptions.py` 两处上游文件，只为保留几个前端本来就可以由状态码区分的值。现网前端在这几个分支上展示的都是 `message`。
- **代价与回滚**：前端（M14）需要按状态码而不是字符串代码分支；四个状态的语义互不重叠，没有信息损失。若以后确需字符串代码，在控制器里给 `CustomException` 补一个 `data` 即可，不影响后端结构。

### DEC-040a 决策台账自身的两处更正
- **状态**：更正 DEC-024 与「FA 不随库提交迁移历史」的前提记录
- **更正 DEC-024**：演示模式的种子行是存在的——`backend/sql/sys_param.json`（文件名是单数 `sys_param`，表名是 `sys_params`）里有 `demo_enable=off`。此前台账写的是「`sql/` 下没有 `sys_params.json`」，字面上成立但容易误读。结论不变：`DEMO_ENABLE` 不是配置项，新库演示模式默认关闭；M2 已用测试覆盖。
- **更正迁移前提**：FA v3.4.1 带一条基线 revision（`app/alembic/versions/2026_11_03_0900_a1b2c3d4e5f6.py`，id `e082c18b2f01`），只建三张 ops 表（`dbconsole_connection`、`ops_ssh_host`、`ops_ssh_snippet`）。此前台账按「没有任何迁移历史」理解。处置见 DEC-042。

### DEC-041 操作日志改为请求事务提交后落库；SQLite 下登录日志不落库予以接受
- **状态**：下达 M3（M3.3c）
- **问题**：M2 实测（FastAPI 0.138.2）：带 `yield` 的依赖，其退出栈包在「发送响应 + 执行后台任务」之外，请求事务的提交发生在后台任务之后。`OperationLogRoute` 把落库放在响应的后台任务里，登录流程里的嵌套会话又在请求事务内写登录日志。SQLite 是单写者：请求事务已持有写锁，这两个写入等满 `busy_timeout` 后必然失败并被吞掉，日志里只剩一条告警。结果是 SQLite 下写请求的操作日志与登录日志都不落库，每个写请求还多等一个超时。上游默认超时 30 秒，M2 已把它做成 `SQLITE_BUSY_TIMEOUT_MS`（默认 500，测试 100）以便快速失败。PostgreSQL 行级锁没有这个问题。
- **备选**：A 在 core 层把操作日志的落库推迟到请求事务提交之后（中间件层冲刷），操作日志在两种数据库上都落库；登录日志位于零改动区 `app/modules/system/auth/service.py`，接受其在 SQLite 下不落库。B 让 `async_db_session()` 在请求内复用请求会话，使嵌套写入进入同一事务。C 不处理，SQLite 只当开发库，相关测试只在 PostgreSQL 上跑。D 修改零改动区里的 `_write_login_log`。
- **选择**：A。
- **理由**：C3 红线（禁响应体落库、脱敏）的验证靠的是查 `sys_operation_log`，而默认的单元测试库是 SQLite；C 会让红线在默认门禁下无法验证。A 只动 `app/core/`，两种数据库走同一条路径。B 改变了「嵌套会话独立提交」的语义，调用方遍布上游模块；D 违反零改动红线。
- **代价与回滚**：操作日志的落库时机从「响应开始发送后」变为「响应发送完毕且请求事务结束之后」，对客户端不可见。SQLite 开发环境下 FA 的「登录日志」页会是空的，每次登录多等约一个 `SQLITE_BUSY_TIMEOUT_MS` 并有一条告警日志；生产用 PostgreSQL 没有这些现象。回滚时把落库放回响应的后台任务即可。

### DEC-042 上游基线迁移的 DDL 置空、revision id 保留
- **状态**：下达 M3（M3.6 增补）
- **问题**：上游那条基线 revision 只给已裁剪的 ops 模块建表。空库走应用启动的自举路径（按模型建表 + 标记 head）不会执行它；但对空库直接执行 `alembic upgrade head` 会建出三张没有模型对应的孤儿表。上游自带的单测依赖这条 revision 存在。
- **备选**：A 保留 revision 文件与 id，把 `upgrade` / `downgrade` 的 DDL 置空并注明原因，依赖其 DDL 的上游测试相应调整；B 删除这条 revision，首条迁移改为 M5 的 OV 域迁移；C 原样保留。
- **选择**：A。
- **理由**：B 要改写迁移链的根并删除上游测试，churn 最大；C 留下一条会建孤儿表的迁移。A 的改动只有函数体，revision 链与上游测试的引用都不变。
- **代价与回滚**：一条没有 DDL 的 revision 看起来多余，文件头的注释说明原因。回滚时恢复原 DDL 即可。

### DEC-043 接受 M2 对清单外上游文件的机械修复与 Windows 路径修复
- **状态**：已发生（M2 提交 `de01494`），予以追认
- **问题**：M2 为了让 `ruff check app/` 与 `-W error` 门禁通过，改了简报没有逐一点名的上游文件：`app/common/response.py` 与基线迁移文件上的 ruff 自动修复（导入排序、`Optional[X]` 改 `X | None`、内置泛型、未使用导入）；`app/utils/common_util.py` 一行（`search.model_fields` 改 `type(search).model_fields`，消除 pydantic 弃用告警）；`app/utils/upload_util.py` 三行（Windows 下盘符路径被 `urljoin` 当成 URL scheme，仅在有盘符时走新分支，Linux 行为不变）；`OAUTH_ALLOWED_HOSTS` 默认值去掉上游演示域名。
- **备选**：A 追认这些改动，并要求评审包逐个展示它们只含格式与等价改写；B 还原这些文件，改用 ruff 的按文件豁免让门禁通过；C 让 M2 返工。
- **选择**：A。
- **理由**：B 把上游的告警永久写进配置，升级上游时更难看出真正的差异；这些改动都是机械或平台相关的等价改写，且都在 `app/core|config|utils|alembic` 或纯格式范围内。`app/common/response.py` 不在 DEC-006 列出的目录里，但它定义响应信封，必须让评审者逐行看过。
- **代价与回滚**：上游改动清单多出这几个文件，升级上游时要逐个复核。任何一处被发现改了语义（不只是格式或等价改写），按评审缺陷退回修复。

### DEC-044 种子数据清理归 M9，前端对解析不到组件的菜单静默丢弃
- **状态**：下达 M9（新增 M9.0），并通知 M12
- **问题**：M2 裁剪了后端模块但没有动种子数据：`sys_menu.json` 仍保留已裁剪模块（AI、代码生成、任务、运维）的菜单与 69 个权限点，以及对账表 4.1 点名要裁掉的系统子页；`sys_param.json` 的 Logo、Favicon、登录背景图指向外部域名 `service.fastapiadmin.com`，还带着上游的版权与备案文案；`sys_user.json` 的头像是同一个外部域名；`sys_version.json` 是上游的更新日志。M12 只能改 `frontend/`，改不了这些文件。
- **备选**：A 种子数据的清理交给 M9（它本来就负责菜单与角色数据），前端对后端下发但找不到视图组件的菜单节点静默丢弃；B 交给 M20 在部署改造时处理；C 让 M12 越界改后端种子。
- **选择**：A。
- **理由**：C 破坏任务间的目录隔离；B 太晚——M12 完成后到 M20 之前，超管登录看到的是一堆点开为空白的菜单，而且外部域名的图片请求在生产上线前一直存在。M9 负责菜单数据，由它把种子裁到保留集并与 19 个权限点放在一起最不容易漂移。前端的静默丢弃是为了已有库里残留的旧菜单行。
- **口径**：保留的种子菜单只有「系统管理」下的用户、角色、菜单、字典、日志（操作日志、登录日志）与「监控管理」下的在线用户；OV 页面由 M9 的启动对账写入，不进种子文件。`sys_param.json` 里的外部 URL 改为站内静态路径或空串，版权改为 OpenViking Dashboard，备案号清空。
- **代价与回滚**：已经建好的开发库不会自动清理旧菜单行，需要重建库或由前端静默丢弃兜底。回滚时恢复种子文件即可。

### DEC-045 OAuth 默认角色改为空
- **状态**：下达 M3
- **问题**：FA 的第三方登录（GitHub、Gitee、微信开放平台、QQ）与微信小程序登录端点随基座保留，`OAUTH_DEFAULT_ROLE_IDS` 默认是 `[2]`，即通过第三方登录自动注册的用户拿到 FA 的「管理员」角色。本项目不使用第三方登录，M12 也会在前端隐藏入口；只要不配置 provider，这些端点就无法完成登录。
- **备选**：A 把默认值改为空列表，并核对上游测试是否依赖默认值；B 保留默认值，靠「不配置 provider」保证不可用；C 在零改动区禁用这些端点。
- **选择**：A。
- **理由**：纵深防御：即使将来有人配置了 provider，自动注册的用户也不应该默认拿到管理员角色。C 违反零改动红线。
- **代价与回滚**：上游测试如果依赖 `[2]`，需要在测试里显式配置。回滚时把默认值改回 `[2]`。

### DEC-042a 撤销 DEC-042：两条上游迁移原样保留
- **状态**：更正 DEC-042 与 DEC-040a 第二条（两条均未被下达，未产生改动）
- **问题**：DEC-042 依据 M2 报告的描述——「首条 revision 只建三张 ops 表」——裁定把它的 DDL 置空。控制器随后读了两个迁移文件的原文，发现描述不完整：
  - `e082c18b2f01`（根，上游自动迁移）的 `upgrade()` 除了建 `dbconsole_connection`、`ops_ssh_host`、`ops_ssh_snippet` 三张表，还对 17 张表执行 `batch_alter_table`：删除 51 个审计列上的外键约束（`created_id` / `updated_id` / `deleted_id` 指向 `sys_user`），其中包含保留表 `sys_user`、`sys_role`、`sys_dept`、`sys_version`；另建 24 个索引。这是把旧结构的 FA 库收敛到当前模型的迁移，置空会让这类库无法升级到模型状态。
  - `a1b2c3d4e5f6`（`down_revision = e082c18b2f01`）建的是 `sys_notice_read`，对应 `app/modules/system/` 里仍然保留的通知模型，不是孤儿表。
- **裁定**：两条迁移**原样保留**，M3 不改它们。空库一律走应用启动的自举路径（按模型建表 + 标记 head），不执行这两条迁移的 DDL，结果与模型一致。唯一代价：有人对空库直接执行 `alembic upgrade head` 时会多出三张没有模型对应的 ops 表，无功能影响。M3 在 `backend/README.md` 的「迁移约定」里写明「空库请启动一次应用完成自举，不要直接执行 `alembic upgrade head`」；M19 的新库与 M20 的容器初始化都走自举路径。
- **代价与回滚**：比 DEC-042 多出一种需要靠文档约束的误用场景。若将来确有存量 FA 库需要升级到本基座，这两条迁移正好是必需的。撤销本条没有任何需要回滚的代码改动。
- **教训（供审计）**：子 agent 报告里对「未改动文件」的概括也需要核实后才能作为裁定依据；本条就是读原文后推翻的。

### DEC-044a 更正 DEC-044 的保留集口径，并补充种子参数里的备案号与外链
- **状态**：更正 DEC-044（已下达 M9 简报，简报按本条执行）
- **更正保留集**：DEC-044 写的保留菜单漏了「参数管理」。种子菜单树里「系统管理」下有 11 个页面，「参数管理」不在对账表 4.1 的裁剪清单里，而且是演示模式开关、IP 黑白名单、站点文案唯一的管理界面，应当保留。最终保留集：系统管理下的用户、角色、菜单、字典、参数、日志（操作日志与登录日志）；监控管理下的在线用户。其余全部从种子里删除——部门、岗位、公告、工单、版本管理，服务器监控、缓存监控，接口管理，以及已裁剪模块的四个目录和五个移动端目录（`/app/*`）。
- **补充问题**：读 `sys_param.json` 原文发现，除了 DEC-044 列出的外部图片地址、版权与备案文案，还有四条指向上游站点的链接（`help_doc`、`privacy`、`clause`、`git_code`），以及系统名称、登录页标题与副标题都是上游文案。其中 `keep_record` 是上游作者的 ICP 备案号「陕ICP备2025069493号-1」。
- **裁定**：这些都由 M9 一并清理。外部链接与备案号置空；图片地址改为站内静态路径；系统名称、登录页标题、版权改为 OpenViking Dashboard；种子用户的头像同样改为站内路径；上游更新日志（`sys_version.json`）视代码是否依赖种子行决定清空或只留一条中性记录。站内的四个品牌图片文件本身（仍是上游的 Logo 与背景图）留给前端任务替换。
- **代价与回滚**：若某个被清空的链接在前端有固定展示位（例如登录页的「帮助文档」「隐私条款」），前端需要在 M12 / M15 里对空值做隐藏。回滚时恢复种子文件即可。
