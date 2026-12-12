"""OV 测试共享基建（M16）。

七包（ov_domain / ov_user / ov_credential / ov_rbac / ov_audit / ov_overview / ov_browse）
conftest 复制演化的同源夹具在此收拢为单一事实源，对账基准见同目录 ``BLUEPRINT.md``。

模块划分：

- ``common``：六包共用原语（root key 钉死工厂、OV 传输沙箱、Redis scan 补齐、假流）；
- ``a_support``：A 类（根应用叠加，ov_domain / ov_user / ov_credential）；
- ``b_support``：B 类（模块级隔离，ov_rbac / ov_audit / ov_overview / ov_browse）。

import 通路与 ``_m3_support`` 同机制：pytest prepend 模式把 ``backend/tests`` 插入 sys.path，
根 conftest 先于包 conftest 加载并把 ``backend/`` 插入 sys.path，故共享件内的 ``app.*`` 导入
可用。fixture 注册机制（pytest 9 ``FixtureManager.parsefactories``）：conftest 模块命名空间里
的 ``FixtureFunctionDefinition`` 对象按绑定名注册——共享件定义一次，包 conftest
``import ... as 原名`` 绑定即生效；带参夹具用工厂函数在包 conftest import 时刻生成。
"""
