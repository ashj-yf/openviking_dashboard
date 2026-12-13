# 终审 fix wave 定向复审报告（scoped re-review，c21f5ab..1e04d34）

复审员：sonnet · 2026-12-13 · 依据：diff 包 + worktree 实态（HEAD=1e04d34，工作区干净）+ 独立复跑

## 总裁决：**ADDRESSED**

## 逐项 verdict 表

| # | 处方项 | verdict | 一行证据 |
|---|---|---|---|
| 1 | 根 Dockerfile 废弃标注 + 根 README 架构节改写指向 deploy/README.md | **ADDRESSED** | Dockerfile:3-8 七行废弃标注（原 54 行构建逻辑逐行未动）；README.md:17 失实引导句 + :22-26 部署要点指向 deploy/README.md + :36-37/:60-61 目录结构、启动两节「历史参考」标注正文保留；文件均未删除 |
| 2 | client.py:59-69 删 legacy fallback 直接导入 FA settings | **ADDRESSED** | client.py:60 直接 `from app.config.setting import settings`；backend/app/core/config.py 实测不存在（fallback 命中必 ImportError，删除正确）；conftest 函数对象引用不受影响 |
| 3 | exceptions.py:256 PROD 下 data 置 None | **ADDRESSED** | exceptions.py:257 `expose_data = exc.body if settings.ENVIRONMENT != EnvironmentEnum.PROD else None` 与 custom_exception_handler（:218）形态逐字对齐 |
| 4 | router_class.py:140 ctx 设置 | **ADDRESSED** | dependencies.py:82 `request.state.ctx = SimpleNamespace(user_username=auth.user.username, user_id=auth.user.id)`；消费点 router_class.py:140 与 upstream :119 逐字一致、属性唯一无笔误；设置时机在 _authenticate 成功返回后；upstream 全仓 grep 设置点零命中（复核确认预留缺失态）；router_class.py 零改动；配套用例 test_m3_operation_log_redaction.py:68-69/:203-211/:214-221（含无认证依赖仍 unknown 兜底） |
| 5 | test_ov_support_smoke.py:153 恒真断言修正 | **ADDRESSED** | 改按 `vars(ovk_cf)`（模块 __dict__ 实态）断言，import sys 一并删除；conftest 实测零 _ov_support 引用——断言真实成立而非新的恒真 |

## Issue 4 专项核验（重点项）

认证失败路径不执行设置行（_authenticate 全部失败路径抛 CustomException，username/user_id 成功返回前已非空校验，设置行纯内存构造无 IO）；ctx 为全仓唯一设置点（grep `state\.ctx` 仅 dependencies.py:82）；未认证路由不设置 → `or "unknown"` 兜底语义不变；既有断言零改动。

## fix diff 新破坏：**无**（C=0 / I=0）

- ctx 认证热路径：SimpleNamespace 构造纳秒级纯内存，认证失败路径不经过该行，无新异常面
- exceptions.py：非 PROD 行为逐字等价，仅 PROD 收口
- client.py：延迟导入保持，`app.config.setting` 为 FA 骨架标准模块，全启动形态可达（全量复跑实证）
- Dockerfile/README：仅根目录两文件，`git diff --stat c21f5ab..1e04d34 -- deploy/ upstream/ docs/ frontend/` 实测为空

## 独立复跑

- `PYTHONIOENCODING=utf-8 uv run pytest -q`（worktree backend/，HEAD=1e04d34）：**1282 passed, 103 skipped in 273.16s，exit 0**——与实现者声明完全一致；基线偏离 +2 passed = 本波新增 2 配套用例，skip 不变、零 fail 零 error
- ruff 5 改动文件抽跑：`All checks passed!`；实现者 -W error 双跑声明与单跑一致（非纪律必复项，单跑已独立复现）

## 3 关切判断

1. ctx 仅覆盖 HTTP 认证路由：**判断正确，是预期形态**——消费点仅存在于 HTTP OperationLogRoute 落库路径，upstream 本即「有消费点、无设置点」预留态；登录用户名来自表单（ctx 不可得）、WebSocket 走 websocket_authenticate 不经过 get_current_user，与消费面语义一致
2. 根 README 保留旧文仅标注：**满足处方口径**——架构节已整体改写，目录/启动两节按同一纪律标注失实正文保留文件未删
3. 「四服务容器」口径：**与 deploy/ 实态一致**——4 个容器服务与 5 项部署资产计数并存，未照抄「5 容器」避免二次失实

## out-of-scope 观察（一笔）

- 登录端点操作日志 username 仍落 "unknown"（ctx 不可得）——实现者已如实披露，运维侧需要登录日志记用户名属另行立项，不阻塞收口
