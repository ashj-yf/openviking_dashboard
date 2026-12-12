"""OV 用户管理插件路由（对账表 #3、#4、#16–#25）。

路由前缀 ``/ov_user`` 由 FA 插件发现器按目录名自动添加（``module_ov_user`` → ``/ov_user``）。
``/me`` 与 ``/change-password`` 仅需登录态（DEC-054，改密门禁白名单内）；其余 10 个操作
走 ``ov:user:*`` 权限点（M9 播种前非超管一律 403，超管不受权限点限制；团队隔离在服务层
:func:`service.get_target_scoped` 单点注入，不使用 FA 的 ``Permission.data_scope``）。

现网 204 的写接口统一为 HTTP 200 + ``ResponseSchema[None]``；创建保持 201（C2 对账表）。
集合路由说明（DEC-058 正式裁定）：FastAPI 0.138.2 在 include_router 时拒绝「include 前缀
参数与路由 path 同时为空」，集合路由用 path="/"：最终路径为 ``/ov_user/``，不带尾斜杠的
``/ov_user`` 由 Starlette 以 307（保留方法与请求体）重定向。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Request, Security
from fastapi.responses import JSONResponse
from redis.asyncio.client import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter, get_current_user, redis_getter
from app.core.router_class import OperationLogRoute
from app.plugin.module_ov_openviking.admin import OVAdminAPI
from app.plugin.module_ov_openviking.dep import get_root_admin_api
from app.plugin.module_ov_user import service
from app.plugin.module_ov_user.schema import (
    OVChangePasswordRequest,
    OVKeyRegenerateRequest,
    OVMeOutSchema,
    OVUserCreatedResponse,
    OVUserCreateRequest,
    OVUserOut,
    OVUserProvisionRequest,
    OVUserResetPasswordRequest,
    OVUserRoleRequest,
    OVUserSyncReport,
)

router = APIRouter(route_class=OperationLogRoute, tags=["OV 用户"])

_db = Annotated[AsyncSession, Depends(db_getter)]
_redis = Annotated[Redis, Depends(redis_getter)]
_ov_admin = Annotated[OVAdminAPI, Depends(get_root_admin_api)]
_auth_login = Annotated[AuthSchema, Depends(get_current_user)]
_auth_query = Annotated[AuthSchema, Security(AuthPermission(["ov:user:query"]))]
_auth_create = Annotated[AuthSchema, Security(AuthPermission(["ov:user:create"]))]
_auth_provision = Annotated[AuthSchema, Security(AuthPermission(["ov:user:provision"]))]
_auth_role = Annotated[AuthSchema, Security(AuthPermission(["ov:user:role"]))]
_auth_reset = Annotated[AuthSchema, Security(AuthPermission(["ov:user:reset_password"]))]
_auth_status = Annotated[AuthSchema, Security(AuthPermission(["ov:user:status"]))]
_auth_regenerate = Annotated[AuthSchema, Security(AuthPermission(["ov:user:regenerate_key"]))]
_auth_delete = Annotated[AuthSchema, Security(AuthPermission(["ov:user:delete"]))]


def ip_of(request: Request) -> str | None:
    return request.client.host if request.client else None


# ---------------------------------------------------------------------------
# 自助接口（仅需登录态）
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# 用户管理（对账表 #16–#25）
# ---------------------------------------------------------------------------


@router.get("/", summary="用户列表", response_model=ResponseSchema[list[OVUserOut]])
async def list_users_controller(
    _auth: _auth_query,
    db: _db,
    tenant_id: Annotated[int | None, Query(description="按团队筛选（仅平台管理员生效）")] = None,
    keyword: Annotated[str | None, Query(description="按登录名 / OV 用户ID 模糊筛选")] = None,
) -> JSONResponse:
    items = await service.list_users(db, _auth, tenant_id=tenant_id, keyword=keyword)
    return SuccessResponse(data=items, msg="查询用户列表成功")


@router.post("/", summary="创建用户", status_code=201)
async def create_user_controller(
    payload: Annotated[OVUserCreateRequest, Body(description="创建用户参数")],
    request: Request,
    auth: _auth_create,
    db: _db,
    ov: _ov_admin,
) -> OVUserCreatedResponse:
    """201：admin 可不选团队（建本地未开通账号）；team_admin 强制本团队且只能建 role="user"。"""
    target = await service.create_user(db, ov, auth, payload, ip=ip_of(request))
    return OVUserCreatedResponse(data=await service.build_out(db, target), msg="创建成功")


@router.post("/{user_id}/provision", summary="开通用户", response_model=ResponseSchema[OVUserOut])
async def provision_user_controller(
    user_id: Annotated[int, Path(description="用户ID", ge=1)],
    payload: Annotated[OVUserProvisionRequest, Body(description="开通参数")],
    request: Request,
    auth: _auth_provision,
    db: _db,
    ov: _ov_admin,
) -> JSONResponse:
    """两段式开通的通用入口：为无团队 / 无 OV 身份的用户补全归属并注册 OV、签发托管 key。"""
    target = await service.get_target_scoped(db, auth, user_id)
    target = await service.provision_user(db, ov, auth, target, payload, ip=ip_of(request))
    return SuccessResponse(data=await service.build_out(db, target), msg="开通成功")


@router.patch("/{user_id}/role", summary="变更用户角色", response_model=ResponseSchema[OVUserOut])
async def set_role_controller(
    user_id: Annotated[int, Path(description="用户ID", ge=1)],
    payload: Annotated[OVUserRoleRequest, Body(description="角色变更参数")],
    request: Request,
    auth: _auth_role,
    db: _db,
    ov: _ov_admin,
) -> JSONResponse:
    target = await service.get_target_scoped(db, auth, user_id)
    await service.set_role(db, ov, auth, target, payload.role, ip=ip_of(request))
    return SuccessResponse(data=await service.build_out(db, target), msg="角色变更成功")


@router.post("/{user_id}/reset-password", summary="重置用户密码", response_model=ResponseSchema[None])
async def reset_password_controller(
    user_id: Annotated[int, Path(description="用户ID", ge=1)],
    payload: Annotated[OVUserResetPasswordRequest, Body(description="重置密码参数")],
    request: Request,
    auth: _auth_reset,
    db: _db,
    ov: _ov_admin,
) -> JSONResponse:
    target = await service.get_target_scoped(db, auth, user_id)
    await service.reset_password(db, ov, auth, target, payload=payload, ip=ip_of(request))
    return SuccessResponse(msg="密码重置成功")


@router.post("/{user_id}/disable", summary="停用用户", response_model=ResponseSchema[None])
async def disable_user_controller(
    user_id: Annotated[int, Path(description="用户ID", ge=1)],
    request: Request,
    auth: _auth_status,
    db: _db,
    redis: _redis,
) -> JSONResponse:
    target = await service.get_target_scoped(db, auth, user_id)
    await service.set_enabled(db, auth, target, False, redis=redis, ip=ip_of(request))
    return SuccessResponse(msg="用户已停用")


@router.post("/{user_id}/enable", summary="启用用户", response_model=ResponseSchema[None])
async def enable_user_controller(
    user_id: Annotated[int, Path(description="用户ID", ge=1)],
    request: Request,
    auth: _auth_status,
    db: _db,
    redis: _redis,
) -> JSONResponse:
    target = await service.get_target_scoped(db, auth, user_id)
    await service.set_enabled(db, auth, target, True, redis=redis, ip=ip_of(request))
    return SuccessResponse(msg="用户已启用")


@router.post("/{user_id}/regenerate-key", summary="重签用户 key", response_model=ResponseSchema[OVUserOut])
async def regenerate_key_controller(
    user_id: Annotated[int, Path(description="用户ID", ge=1)],
    payload: Annotated[OVKeyRegenerateRequest, Body(description="重签参数")],
    request: Request,
    auth: _auth_regenerate,
    db: _db,
    ov: _ov_admin,
) -> JSONResponse:
    """OV 重签成功后覆盖密文并翻转 key_records；响应不含明文 key。"""
    target = await service.get_target_scoped(db, auth, user_id)
    await service.rotate_user_key(db, ov, auth, target, seed=payload.seed, ip=ip_of(request))
    return SuccessResponse(data=await service.build_out(db, target), msg="重签成功")


@router.delete("/{user_id}", summary="删除用户", response_model=ResponseSchema[None])
async def delete_user_controller(
    user_id: Annotated[int, Path(description="用户ID", ge=1)],
    request: Request,
    auth: _auth_delete,
    db: _db,
    ov: _ov_admin,
    redis: _redis,
) -> JSONResponse:
    """物理删除（DEC-034）：档案、密钥记录、sys_user 行与角色关联一并清除，不可恢复。"""
    target = await service.get_target_scoped(db, auth, user_id)
    await service.delete_user(db, ov, auth, target, redis=redis, ip=ip_of(request))
    return SuccessResponse(msg="删除成功")


@router.post("/{user_id}/sync", summary="同步用户", response_model=ResponseSchema[OVUserSyncReport])
async def sync_user_controller(
    user_id: Annotated[int, Path(description="用户ID", ge=1)],
    request: Request,
    auth: _auth_query,
    db: _db,
    ov: _ov_admin,
) -> JSONResponse:
    """只读核对 OV 侧用户存在性与角色一致性。"""
    target = await service.get_target_scoped(db, auth, user_id)
    report = await service.sync_user(db, ov, auth, target)
    return SuccessResponse(data=report, msg="同步成功")
