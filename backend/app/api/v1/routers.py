"""v1 路由总表

挂载层口径（DEC-059 / DEC-060 / DEC-061 修订）：
- **DeptRouter 挂载**（DEC-060 恢复，DEC-061 部门管理页恢复）——FA 部门管理页
  （系统管理→部门管理）与用户管理页内嵌部门树（``FaDeptTree``）共用 ``/dept`` 接口；
  ``sys_dept`` 表与 ``sys_user.dept_id`` 列保留。
- **UserRouter 摘除两个匿名端点**——规格红线「无自助注册」（00 §4 / 92 非目标 #2）：
  FA 上游自带的 ``POST /user/register``（无鉴权开户）与 ``POST /user/password/forget``
  （无操作 no-op）在挂载前按路径摘除；controller 属零改动区，摘除只能发生在挂载点。
  契约快照（frontend/contract/openapi.json）不含这两个路径，前端无调用方。
- **OV 入口撤下**（DEC-060 / DEC-061）：``ov_rbac.MENU_REGISTRY`` 的 ``/users``（OV 用户）
  与 ``/tenants``（团队管理）页行 ``hidden=True``（侧栏不展示，路由/权限点/授权/API
  全链保留）；成员管理统一走 FA 自带用户管理页，部门管理统一走 FA 自带部门管理页。
"""

from fastapi import APIRouter

from app.modules.common.file.controller import FileRouter
from app.modules.monitor.cache.controller import CacheRouter
from app.modules.monitor.health.controller import HealthRouter
from app.modules.monitor.online.controller import OnlineRouter
from app.modules.monitor.server.controller import ServerRouter
from app.modules.system.auth.controller import AuthRouter
from app.modules.system.dept.controller import DeptRouter
from app.modules.system.dict.controller import DictRouter
from app.modules.system.log.controller import LogRouter
from app.modules.system.menu.controller import MenuRouter
from app.modules.system.notice.controller import NoticeRouter
from app.modules.system.params.controller import ParamsRouter
from app.modules.system.position.controller import PositionRouter
from app.modules.system.role.controller import RoleRouter
from app.modules.system.ticket.controller import TicketRouter
from app.modules.system.user.controller import UserRouter
from app.modules.system.versions.controller import VersionRouter

#: 挂载前从 UserRouter 摘除的匿名端点（完整路径，含 UserRouter 自身前缀 /user）
_STRIPPED_ANONYMOUS_ROUTE_PATHS = frozenset({"/user/register", "/user/password/forget"})
UserRouter.routes = [
    route
    for route in UserRouter.routes
    if getattr(route, "path", None) not in _STRIPPED_ANONYMOUS_ROUTE_PATHS
]

# 域前缀 → 该域 controller 清单（唯一路由事实来源）
DOMAIN_CONTROLLERS: dict[str, list[APIRouter]] = {
    "/system": [
        AuthRouter,
        UserRouter,
        RoleRouter,
        MenuRouter,
        DeptRouter,
        PositionRouter,
        DictRouter,
        ParamsRouter,
        NoticeRouter,
        TicketRouter,
        VersionRouter,
        LogRouter,
    ],
    "/monitor": [
        CacheRouter,
        HealthRouter,
        OnlineRouter,
        ServerRouter,
    ],
    "/common": [FileRouter],
}

api_v1 = APIRouter()
for prefix, controllers in DOMAIN_CONTROLLERS.items():
    router = APIRouter(prefix=prefix)
    for controller in controllers:
        router.include_router(controller)
    api_v1.include_router(router)
