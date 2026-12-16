"""OV 总览看板插件（M11）：总览摘要、Observer 观测与根路径 ``/healthz`` 探活。

对账表 #32–#34 的三个操作在 :mod:`app.plugin.module_ov_overview.controller`；
对账表 #1 的根路径探活在 :mod:`app.plugin.module_ov_overview.health`（由应用工厂
直接挂载，不进插件前缀）。
"""
