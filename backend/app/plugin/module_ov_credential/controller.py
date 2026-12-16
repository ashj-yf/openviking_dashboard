"""OV 我的凭证插件路由（对账表 #26–#29）。

路由前缀 ``/ov_credential`` 由 FA 插件发现器按目录名自动添加（``module_ov_credential`` →
``/ov_credential``）。四端点共用权限点 ``ov:credential:view``（M9 播种前非超管一律 403，
超管不受权限点限制）；自助语义不适用团队守卫矩阵，「未绑 OV 身份」409 在服务层按 M6
统一口径三连判（文案「该账号没有 OpenViking 身份」）。

C3 硬红线：明文 OV user key 只允许出现在 reveal / copy / regenerate 三个响应体——整个
路由器绑定 :class:`NoResponseBodyOperationLogRoute`，操作日志不落响应体（``response_json``
恒 ``"{}"``），请求体照常脱敏落库；GET 不在 ``OPERATION_RECORD_METHOD`` 内、不产生操作日志。

集合路由说明（DEC-058 正式裁定，与 M6/M7 各插件同款）：FastAPI 0.138.2 在 include_router
时拒绝「include 前缀参数与路由 path 同时为空」，集合路由用 path="/"：最终路径为
``/ov_credential/``，不带尾斜杠的 ``/ov_credential`` 由 Starlette 以 307（保留方法）重定向。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Request, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import NoResponseBodyOperationLogRoute
from app.plugin.module_ov_credential import service
from app.plugin.module_ov_credential.schema import OVCredentialView, OVRevealedKey
from app.plugin.module_ov_openviking.admin import OVAdminAPI
from app.plugin.module_ov_openviking.dep import get_root_admin_api
from app.plugin.module_ov_user.schema import OVKeyRegenerateRequest

router = APIRouter(route_class=NoResponseBodyOperationLogRoute, tags=["OV 我的凭证"])

_db = Annotated[AsyncSession, Depends(db_getter)]
_ov_admin = Annotated[OVAdminAPI, Depends(get_root_admin_api)]
_auth_view = Annotated[AuthSchema, Security(AuthPermission(["ov:credential:view"]))]


def ip_of(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.get("/", summary="我的凭证", response_model=ResponseSchema[OVCredentialView])
async def get_credentials_controller(auth: _auth_view, db: _db) -> JSONResponse:
    """打码读取：仅 ``key_masked`` 与 ``key_hint``，永不含明文。"""
    return SuccessResponse(data=await service.get_view(db, auth), msg="查询成功")


@router.post("/reveal", summary="揭露明文 key", response_model=ResponseSchema[OVRevealedKey])
async def reveal_key_controller(request: Request, auth: _auth_view, db: _db) -> JSONResponse:
    """显式揭露：审计 ``key.view``（detail 不含 key 材料），响应体不落操作日志。"""
    return SuccessResponse(data=await service.expose(db, auth, "key.view", ip=ip_of(request)), msg="查询成功")


@router.post("/copy", summary="复制明文 key", response_model=ResponseSchema[OVRevealedKey])
async def copy_key_controller(request: Request, auth: _auth_view, db: _db) -> JSONResponse:
    """显式复制：审计 ``key.copy``（detail 不含 key 材料），响应体不落操作日志。"""
    return SuccessResponse(data=await service.expose(db, auth, "key.copy", ip=ip_of(request)), msg="查询成功")


@router.post("/regenerate", summary="重签我的 key", response_model=ResponseSchema[OVRevealedKey])
async def regenerate_own_key_controller(
    payload: Annotated[OVKeyRegenerateRequest, Body(description="重签参数")],
    request: Request,
    auth: _auth_view,
    db: _db,
    ov: _ov_admin,
) -> JSONResponse:
    """自助重签（#29）：C4 加密并旋转 ``KeyRecord``（双库部分唯一索引）；响应含新签明文。"""
    plain = await service.regenerate_self(db, ov, auth, payload.seed, ip=ip_of(request))
    return SuccessResponse(data=plain, msg="重签成功")
