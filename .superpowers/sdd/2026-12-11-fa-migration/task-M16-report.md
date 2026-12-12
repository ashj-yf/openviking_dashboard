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

（换装完成后填写）

## §3 换装日志（逐包基线 → 换装 → 持平验证）

### 换装前逐包基线（本机实测，SQLite）

（后台基线运行中，逐包落盘）

## §4 三项裁定

（R-1 / R-2 / R-3 核实后填写）

## §5 门禁输出

（收尾时粘贴）

## §6 非阻塞关切 / 遗留

（收尾时填写）

## §7 「不值得提炼」清单

见 BLUEPRINT.md §4（八项，含 C 类整包、单包夹具、语义不同变体、明文纪律扫描 helper）。
