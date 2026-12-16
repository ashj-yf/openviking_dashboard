"""OV 总览看板插件路由（对账表 #32–#34）。

路由前缀 ``/ov_overview`` 由 FA 插件发现器按目录名自动添加（``module_ov_overview`` →
``/ov_overview``）。三个端点都是 GET，不进操作日志（FA 只记录写方法），且不绑定自定义
路由类（沿用默认 ``APIRoute``）。

``/healthz``（对账表 #1）不在本文件：插件发现器会把 ``controller.py`` 顶层的每个
``APIRouter`` 都挂到插件前缀下，根路径探活定义在
:mod:`app.plugin.module_ov_overview.health`，由应用工厂直接挂载。

OV 调用共用 M5.5 的应用级根客户端单例（``get_root_admin_api`` 取 ``OVAdminAPI``，
``OVSystemAPI(ov.c)`` 在同一客户端上取系统接口，不另建第二个根客户端）。
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.exceptions import CustomException
from app.plugin.module_ov_openviking.admin import OVAdminAPI
from app.plugin.module_ov_openviking.dep import get_root_admin_api
from app.plugin.module_ov_openviking.system import OBSERVER_COMPONENTS, OVSystemAPI
from app.plugin.module_ov_overview import service
from app.plugin.module_ov_overview.schema import (
    ObserverAggregateOut,
    ObserverComponentOut,
    OverviewSummaryOut,
)

router = APIRouter(tags=["OV 总览"])

_db = Annotated[AsyncSession, Depends(db_getter)]
_ov_admin = Annotated[OVAdminAPI, Depends(get_root_admin_api)]
_auth_summary = Annotated[AuthSchema, Security(AuthPermission(["ov:overview:summary"]))]
_auth_observer = Annotated[AuthSchema, Security(AuthPermission(["ov:overview:observer"]))]


@router.get("/summary", summary="总览摘要", response_model=ResponseSchema[OverviewSummaryOut])
async def get_summary_controller(auth: _auth_summary, db: _db, ov: _ov_admin) -> JSONResponse:
    """本地 KPI + OV 分节聚合；OV 故障时分节降级，不拖垮页面。"""
    return SuccessResponse(data=await service.build_summary(db, auth, OVSystemAPI(ov.c)), msg="查询成功")


@router.get("/observer", summary="Observer 七组件观测", response_model=ResponseSchema[ObserverAggregateOut])
async def get_observer_aggregate_controller(_auth: _auth_observer, ov: _ov_admin) -> JSONResponse:
    """七组件并发聚合，部分失败不影响其余组件。"""
    return SuccessResponse(data=await service.observer_aggregate(OVSystemAPI(ov.c)), msg="查询成功")


@router.get(
    "/observer/{component}",
    summary="Observer 单组件观测",
    response_model=ResponseSchema[ObserverComponentOut],
)
async def get_observer_component_controller(component: str, _auth: _auth_observer, ov: _ov_admin) -> JSONResponse:
    """单组件状态透传；组件名不在白名单 404「未知 observer 组件」；OV 错误冒泡走全局处理器。"""
    if component not in OBSERVER_COMPONENTS:
        raise CustomException(msg="未知 observer 组件", code=RET.NOT_FOUND.code)
    data = await OVSystemAPI(ov.c).observer(component)
    return SuccessResponse(data=ObserverComponentOut(data=data, error=None), msg="查询成功")
