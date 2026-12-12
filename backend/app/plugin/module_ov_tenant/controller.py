"""OV 团队管理插件路由（对账表 #10–#15，平台 admin 专属）。

路由前缀 ``/ov_tenant`` 由 FA 插件发现器按目录名自动添加（``module_ov_tenant`` →
``/ov_tenant``）。权限点 ``ov:tenant:query/create/update/delete/sync`` 在 M9 才随种子
授予角色；在此之前非超管一律 403（超管不受权限点限制）。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Request, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.exceptions import CustomException
from app.core.router_class import OperationLogRoute
from app.plugin.module_ov_audit.service import record_audit
from app.plugin.module_ov_openviking.admin import OVAdminAPI
from app.plugin.module_ov_openviking.dep import get_root_admin_api
from app.plugin.module_ov_tenant import service
from app.plugin.module_ov_tenant.schema import (
    TenantCreatedResponse,
    TenantCreateRequest,
    TenantDeleteRequest,
    TenantDetailOut,
    TenantListItem,
    TenantSyncReport,
    TenantUpdateRequest,
)

router = APIRouter(route_class=OperationLogRoute, tags=["OV 团队管理"])

_db = Annotated[AsyncSession, Depends(db_getter)]
_ov_admin = Annotated[OVAdminAPI, Depends(get_root_admin_api)]
_auth_query = Annotated[AuthSchema, Security(AuthPermission(["ov:tenant:query"]))]
_auth_create = Annotated[AuthSchema, Security(AuthPermission(["ov:tenant:create"]))]
_auth_update = Annotated[AuthSchema, Security(AuthPermission(["ov:tenant:update"]))]
_auth_delete = Annotated[AuthSchema, Security(AuthPermission(["ov:tenant:delete"]))]
_auth_sync = Annotated[AuthSchema, Security(AuthPermission(["ov:tenant:sync"]))]

# 集合路由说明（控制器裁定前的实现口径）：
# FastAPI 0.138.2 在 include_router 时拒绝「include 前缀参数与路由 path 同时为空」，而插件的
# 容器前缀由 discover 以 include 前缀参数为空的方式挂载，path="" 的集合路由无法注册。
# 因此集合路由用 path="/"：最终路径为 /ov_tenant/（openapi 同），不带尾斜杠的
# /ov_tenant 由 Starlette 以 307（保留方法与请求体）重定向到带尾斜杠形式。


@router.get("/", summary="团队列表", response_model=ResponseSchema[list[TenantListItem]])
async def list_tenants_controller(
    _auth: _auth_query,
    db: _db,
    q: Annotated[str | None, Query(description="按 account_id / display_name 模糊筛选")] = None,
) -> JSONResponse:
    items = await service.list_tenants(db, q)
    return SuccessResponse(data=items, msg="查询团队列表成功")


@router.get("/{tenant_id}", summary="团队详情", response_model=ResponseSchema[TenantDetailOut])
async def get_tenant_controller(
    tenant_id: Annotated[int, Path(description="团队ID", ge=1)],
    _auth: _auth_query,
    db: _db,
    ov: _ov_admin,
) -> JSONResponse:
    detail = await service.get_detail(db, ov, tenant_id)
    if detail is None:
        raise CustomException(msg="团队不存在", code=RET.NOT_FOUND.code)
    return SuccessResponse(data=detail, msg="查询团队详情成功")


@router.post("/", summary="创建团队", status_code=201)  # 201：创建类接口保持 HTTP 201（C2 对账表 #11）
async def create_tenant_controller(
    payload: Annotated[TenantCreateRequest, Body(description="创建团队参数")],
    request: Request,
    auth: _auth_create,
    db: _db,
    ov: _ov_admin,
) -> TenantCreatedResponse:
    ip = request.client.host if request.client else None
    result = await service.create_tenant(db, ov, auth, payload, ip=ip)
    return TenantCreatedResponse(data=result, msg="创建成功")


@router.patch("/{tenant_id}", summary="更新团队本地信息", response_model=ResponseSchema[TenantListItem])
async def update_tenant_controller(
    tenant_id: Annotated[int, Path(description="团队ID", ge=1)],
    payload: Annotated[TenantUpdateRequest, Body(description="更新团队本地信息参数")],
    request: Request,
    auth: _auth_update,
    db: _db,
) -> JSONResponse:
    tenant = await service.update_local(db, tenant_id, payload.display_name, payload.remark)
    if tenant is None:
        raise CustomException(msg="团队不存在", code=RET.NOT_FOUND.code)
    count = await service.user_count(db, tenant_id)
    await record_audit(
        db, "tenant.update", actor=auth, target_type="tenant", target_id=tenant.ov_account_id, ip=ip_of(request)
    )
    return SuccessResponse(data=service.to_list_item(tenant, count), msg="更新成功")


@router.post("/{tenant_id}/sync", summary="同步团队", response_model=ResponseSchema[TenantSyncReport])
async def sync_tenant_controller(
    tenant_id: Annotated[int, Path(description="团队ID", ge=1)],
    request: Request,
    auth: _auth_sync,
    db: _db,
    ov: _ov_admin,
) -> JSONResponse:
    tenant = await service.get_raw(db, tenant_id)
    if tenant is None:
        raise CustomException(msg="团队不存在", code=RET.NOT_FOUND.code)
    report = await service.sync_users(db, ov, tenant)
    await record_audit(
        db,
        "tenant.sync",
        actor=auth,
        target_type="tenant",
        target_id=tenant.ov_account_id,
        detail={
            "ov_user_count": report.ov_user_count,
            "local_user_count": report.local_user_count,
            "matched": report.matched,
            "missing_local": len(report.missing_local),
            "extra_local": len(report.extra_local),
        },
        ip=ip_of(request),
    )
    return SuccessResponse(data=report, msg="同步成功")


@router.delete("/{tenant_id}", summary="删除团队", response_model=ResponseSchema[None])
async def delete_tenant_controller(
    tenant_id: Annotated[int, Path(description="团队ID", ge=1)],
    payload: Annotated[TenantDeleteRequest, Body(description="删除确认参数")],
    request: Request,
    auth: _auth_delete,
    db: _db,
    ov: _ov_admin,
) -> JSONResponse:
    ip = ip_of(request)
    await service.delete_tenant(db, ov, tenant_id, confirm=payload.confirm, auth=auth, ip=ip)
    return SuccessResponse(msg="删除成功")


def ip_of(request: Request) -> str | None:
    return request.client.host if request.client else None
