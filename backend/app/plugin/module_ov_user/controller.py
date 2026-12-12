"""OV 用户管理插件路由（对账表 #3、#4、#16–#25）。

路由前缀 ``/ov_user`` 由 FA 插件发现器按目录名自动添加（``module_ov_user`` → ``/ov_user``）。
``/me`` 与 ``/change-password`` 仅需登录态（DEC-054，改密门禁白名单内）；其余 10 个操作
走 ``ov:user:*`` 权限点（M9 播种前非超管一律 403，超管不受权限点限制；团队隔离在服务层
单点注入，不使用 FA 的 ``Permission.data_scope``）。

集合路由说明（DEC-058 正式裁定）：FastAPI 0.138.2 在 include_router 时拒绝「include 前缀
参数与路由 path 同时为空」，集合路由用 path="/"：最终路径为 ``/ov_user/``，不带尾斜杠的
``/ov_user`` 由 Starlette 以 307（保留方法与请求体）重定向。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Request
from fastapi.responses import JSONResponse
from redis.asyncio.client import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import db_getter, get_current_user, redis_getter
from app.core.router_class import OperationLogRoute
from app.plugin.module_ov_user import service
from app.plugin.module_ov_user.schema import OVChangePasswordRequest, OVMeOutSchema

router = APIRouter(route_class=OperationLogRoute, tags=["OV 用户"])

_db = Annotated[AsyncSession, Depends(db_getter)]
_redis = Annotated[Redis, Depends(redis_getter)]
_auth_login = Annotated[AuthSchema, Depends(get_current_user)]


def ip_of(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.get("/me", summary="当前用户信息", response_model=ResponseSchema[OVMeOutSchema])
async def me_controller(auth: _auth_login, db: _db) -> JSONResponse:
    """仅需登录态；对任何已登录用户返回 200（DEC-054），无 OV 身份各字段取空值。"""
    return SuccessResponse(data=await service.me(db, auth), msg="查询成功")


@router.post("/change-password", summary="修改自己的密码", response_model=ResponseSchema[None])
async def change_password_controller(
    payload: Annotated[OVChangePasswordRequest, Body(description="修改密码参数")],
    request: Request,
    auth: _auth_login,
    db: _db,
    redis: _redis,
) -> JSONResponse:
    """成功后解除改密门禁并吊销该用户全部在线会话（含当前会话，DEC-054）。"""
    await service.change_password(
        db,
        auth,
        old_password=payload.old_password,
        new_password=payload.new_password,
        redis=redis,
        ip=ip_of(request),
    )
    return SuccessResponse(msg="密码修改成功")
