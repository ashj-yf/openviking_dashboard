"""OV 操作审计插件路由（对账表 #30、#31）。

路由前缀 ``/ov_audit`` 由 FA 插件发现器按目录名自动添加（``module_ov_audit`` →
``/ov_audit``）。两个端点都是 GET，不进操作日志（FA 只记录写方法），路由类沿用
``OperationLogRoute``、不绑定其他自定义路由类（简报 M9.3）。

- ``GET /ov_audit/logs``：``ov:audit:query``——超管全量，团队管理员按冗余列
  ``tenant_id`` 收窄（DEC-038），普通用户 403「无权限操作」；
- ``GET /ov_audit/ov``：``ov:audit:ov``——经应用级单例根客户端透传 OV
  ``GET /api/v1/console/audit``；不自行捕获 ``OpenVikingError``，由 M3 注册的全局
  处理器转成 ``ErrorResponse(data={"ov_status": ...})``。
"""

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute
from app.plugin.module_ov_audit import service
from app.plugin.module_ov_audit.schema import AuditLogOut, AuditLogPageOut
from app.plugin.module_ov_openviking.admin import OVAdminAPI
from app.plugin.module_ov_openviking.dep import get_root_admin_api
from app.plugin.module_ov_openviking.system import OVSystemAPI

router = APIRouter(route_class=OperationLogRoute, tags=["OV 操作审计"])

_db = Annotated[AsyncSession, Depends(db_getter)]
_ov_admin = Annotated[OVAdminAPI, Depends(get_root_admin_api)]
_auth_query = Annotated[AuthSchema, Security(AuthPermission(["ov:audit:query"]))]
_auth_ov = Annotated[AuthSchema, Security(AuthPermission(["ov:audit:ov"]))]


@router.get("/logs", summary="操作审计", response_model=ResponseSchema[AuditLogPageOut])
async def list_audit_logs_controller(
    auth: _auth_query,
    db: _db,
    action: Annotated[str | None, Query(description="按动作前缀筛选（如 user. 命中 user.*）")] = None,
    actor_name: Annotated[str | None, Query(alias="actor", description="按操作人姓名包含匹配")] = None,
    start: Annotated[datetime | None, Query(description="起始时间（含等于）")] = None,
    end: Annotated[datetime | None, Query(description="结束时间（含等于）")] = None,
    page: Annotated[int, Query(ge=1, description="页码")] = 1,
    page_size: Annotated[int, Query(ge=1, le=100, description="每页条数")] = 20,
) -> JSONResponse:
    """查询参数名称与现网一致（``actor`` 是 ``actor_name`` 的请求别名）；时间入参归一到 UTC 比较。"""
    rows, total = await service.list_logs(
        db, auth, action=action, actor_name=actor_name, start=start, end=end, page=page, page_size=page_size
    )
    page_out = AuditLogPageOut(
        items=[
            AuditLogOut(
                id=row.id,
                actor_user_id=row.actor_user_id,
                actor_name=row.actor_name,
                action=row.action,
                target_type=row.target_type,
                target_id=row.target_id,
                detail=service.parse_detail(row.detail_json),
                ip=row.ip,
                created_at=row.created_time,
            )
            for row in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )
    return SuccessResponse(data=page_out, msg="查询成功")


@router.get("/ov", summary="OV 审计", response_model=ResponseSchema[Any])
async def list_ov_audit_logs_controller(_auth: _auth_ov, ov: _ov_admin) -> JSONResponse:
    """透传 OV ``GET /api/v1/console/audit``（结果原样放进信封 data；OV 错误由全局处理器接管）。"""
    return SuccessResponse(data=await OVSystemAPI(ov.c).console_audit(), msg="查询成功")
