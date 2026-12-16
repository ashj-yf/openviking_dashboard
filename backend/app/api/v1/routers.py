"""v1 路由总表

挂载层收口（DEC-059）：
- **DeptRouter 不挂载**——本项目的组织/归属维度由 OV 团队（``tenants`` + ``ov_user_profile.tenant_id``）
  唯一承担，FA 的部门（``sys_dept``）仅作为基座遗留列保留（``sys_user.dept_id`` 种子仍引用
  系统部门行），不再提供管理 API；种子菜单亦无部门入口。
- **UserRouter 摘除两个匿名端点**——规格红线「无自助注册」（00 §4 / 92 非目标 #2）：
  FA 上游自带的 ``POST /user/register``（无鉴权开户）与 ``POST /user/password/forget``
  （无操作 no-op）在挂载前按路径摘除；controller 属零改动区，摘除只能发生在挂载点。
  契约快照（frontend/contract/openapi.json）不含这两个路径，前端无调用方。
"""

from fastapi import APIRouter

from app.modules.common.file.controller import FileRouter
from app.modules.monitor.cache.controller import CacheRouter
from app.modules.monitor.health.controller import HealthRouter
from app.modules.monitor.online.controller import OnlineRouter
from app.modules.monitor.server.controller import ServerRouter
from app.modules.system.auth.controller import AuthRouter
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
