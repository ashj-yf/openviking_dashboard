"""D-02：FA ``/system/user/*`` 用户管理接口接入 OV 用户生命周期的桥接层。

FA 自带用户页（``module_system/user``）仍是唯一入口，本模块把列表/详情/创建/编辑/
删除/重置密码/批量启停改走 :mod:`app.plugin.module_ov_user.service`：

- 列表与详情只按 OV 团队隔离（``team_admin`` 仅见本团队有档案行的用户，``user`` 403），
  不使用 FA 的 ``Permission.data_scope``（OV 三角色的 data_scope 不承担团队边界）；
- 创建/编辑/开通复用 OV 服务：有团队走 OV 注册 + 签发，无团队落本地未开通档案行；
- 响应只暴露 ``has_ov_key`` / ``key_state`` 等布尔与状态位，绝不返回 key 明文或密文列；
- OV root 客户端仅在确实需要调用 OV 的路径上经 :func:`get_root_admin_api` 惰性解析
  （无团队本地创建、列表/详情、基础信息更新、未开通用户本地删除不依赖 root key）。
"""

from __future__ import annotations

from typing import Any

from fastapi import Request
from redis.asyncio.client import Redis
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema, BatchSetAvailable, PageResultSchema
from app.core.exceptions import CustomException
from app.core.ov_identity import NO_TENANT_MSG, is_env_admin
from app.modules.system.dept.model import DeptModel
from app.modules.system.position.model import PositionModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.crud import UserCRUD
from app.modules.system.user.model import UserModel, UserPositionsModel, UserRolesModel
from app.modules.system.user.schema import UserCreateSchema, UserOutSchema, UserQueryParam, UserUpdateSchema
from app.plugin.module_ov_openviking.dep import get_root_admin_api
from app.plugin.module_ov_tenant.model import Tenant
from app.plugin.module_ov_user import service as ov_service
from app.plugin.module_ov_user.model import OVUserProfile
from app.plugin.module_ov_user.roles import (
    OV_TEAM_ADMIN_ROLE_CODE,
    OV_USER_ROLE_CODE,
    SUPER_ADMIN_ROLE_CODE,
    dashboard_role_of,
)
from app.plugin.module_ov_user.schema import (
    OVUserCreateRequest,
    OVUserProvisionRequest,
    OVUserResetPasswordRequest,
)
from app.plugin.module_ov_user.service import TargetUser
from app.utils.common_util import search_to_dict
from app.utils.password_util import PwdUtil

#: 用户列表/详情预加载（与 FA UserService 保持一致）
_USER_PRELOAD = ["dept", "roles", "positions"]
#: OV 托管的三个 FA 角色编码（由 ``sync_fa_roles`` 决定，用户经 FA 页提交的 role_ids 不触碰它们）
_MANAGED_ROLE_CODES = (SUPER_ADMIN_ROLE_CODE, OV_TEAM_ADMIN_ROLE_CODE, OV_USER_ROLE_CODE)

_NO_USER_ADMIN_MSG = "无用户管理权限"
_TEAM_ADMIN_ROLE_CHANGE_MSG = "团队管理员只能开通普通成员"
_TEAM_ADMIN_FORBIDDEN_CHANGE_MSG = "团队管理员不能变更角色或团队"
_ALREADY_PROVISIONED_TEAM_MSG = "已开通用户不支持变更团队"


def _actor_role(auth: AuthSchema) -> str:
    return dashboard_role_of(auth.user.is_superuser, auth.ov_role)


def _ensure_can_manage(auth: AuthSchema) -> str:
    """普通用户无用户管理权限（403）；返回 ``admin`` / ``team_admin``。"""
    role = _actor_role(auth)
    if role == "user":
        raise CustomException(msg=_NO_USER_ADMIN_MSG, code=RET.FORBIDDEN.code)
    return role


def _unscoped_auth() -> AuthSchema:
    """FA CRUD 的查询鉴权：不绑定用户 ID（不触发 ``Permission.data_scope`` 过滤）。

    team_admin 的 ``ov_team_admin`` 角色 ``data_scope=1`` 在 FA 的 ``Permission`` 下会把
    ``sys_user`` 查询收窄为「仅本人」；OV 团队隔离由本模块按 ``ov_user_profile.tenant_id``
    显式注入，因此查询层使用无用户上下文的 ``AuthSchema``。
    """
    return AuthSchema()


# ---------------------------------------------------------------------------
# 响应富化（只给状态位，绝不返回 key 密文/明文）
# ---------------------------------------------------------------------------


async def _profiles_by_user_ids(db: AsyncSession, user_ids: list[int]) -> dict[int, OVUserProfile]:
    if not user_ids:
        return {}
    rows = (await db.scalars(select(OVUserProfile).where(OVUserProfile.user_id.in_(user_ids)))).all()
    return {row.user_id: row for row in rows}


async def _tenants_by_ids(db: AsyncSession, tenant_ids: set[int]) -> dict[int, Tenant]:
    if not tenant_ids:
        return {}
    rows = (await db.scalars(select(Tenant).where(Tenant.id.in_(tenant_ids)))).all()
    return {row.id: row for row in rows}


def _apply_ov_fields(
    item: UserOutSchema,
    user: UserModel,
    profile: OVUserProfile | None,
    tenant: Tenant | None,
) -> UserOutSchema:
    has_ov_key = bool(profile.ov_user_key_encrypted) if profile is not None else False
    item.tenant_id = profile.tenant_id if profile is not None else None
    item.tenant_name = (tenant.display_name or tenant.ov_account_id) if tenant is not None else None
    item.account_id = tenant.ov_account_id if tenant is not None else None
    item.ov_user_id = profile.ov_user_id if profile is not None else None
    item.ov_role = profile.ov_role if profile is not None else None
    item.dashboard_role = dashboard_role_of(user.is_superuser, profile.ov_role if profile is not None else None)
    item.ov_provisioned = bool(
        profile is not None and profile.tenant_id is not None and profile.ov_user_id is not None
    )
    item.has_ov_key = has_ov_key
    item.key_state = "current" if has_ov_key else "pending"
    item.must_change_password = bool(profile.must_change_password) if profile is not None else False
    item.is_env_admin = is_env_admin(user.username)
    return item


def _base_out(user: UserModel) -> UserOutSchema:
    item = UserOutSchema.model_validate(user)
    item.dept_name = user.dept.name if getattr(user, "dept", None) else None
    item.role_ids = [r.id for r in getattr(user, "roles", None) or []]
    item.position_ids = [p.id for p in getattr(user, "positions", None) or []]
    return item


async def _enrich_users(db: AsyncSession, users: list[UserModel]) -> list[UserOutSchema]:
    profiles = await _profiles_by_user_ids(db, [u.id for u in users])
    tenant_ids = {p.tenant_id for p in profiles.values() if p.tenant_id is not None}
    tenants = await _tenants_by_ids(db, tenant_ids)
    result: list[UserOutSchema] = []
    for user in users:
        profile = profiles.get(user.id)
        tenant = tenants.get(profile.tenant_id) if profile is not None and profile.tenant_id is not None else None
        result.append(_apply_ov_fields(_base_out(user), user, profile, tenant))
    return result


# ---------------------------------------------------------------------------
# 列表 / 详情
# ---------------------------------------------------------------------------


async def _team_member_ids(db: AsyncSession, tenant_id: int) -> list[int]:
    rows = (await db.scalars(select(OVUserProfile.user_id).where(OVUserProfile.tenant_id == tenant_id))).all()
    return list(rows)


def _scoped_search(
    search: UserQueryParam | None,
    actor_role: str,
    tenant_id: int | None,
    allowed_ids: list[int] | None,
) -> dict[str, Any]:
    search_dict: dict[str, Any] = dict(search_to_dict(search) or {})
    if actor_role == "team_admin":
        if tenant_id is None:
            raise CustomException(msg=NO_TENANT_MSG, code=RET.FORBIDDEN.code)
        search_dict["id"] = ("in", allowed_ids if allowed_ids else [-1])
    return search_dict


async def page_users(
    auth: AuthSchema,
    db: AsyncSession,
    *,
    page_no: int,
    page_size: int,
    search: UserQueryParam | None,
    order_by: list[dict[str, str]] | None,
) -> PageResultSchema[UserOutSchema]:
    """FA 用户分页列表：保留筛选/排序/分页语义，team_admin 附加本团队用户 id 集合。"""
    actor_role = _ensure_can_manage(auth)
    allowed_ids = await _team_member_ids(db, auth.ov_tenant_id) if actor_role == "team_admin" and auth.ov_tenant_id is not None else None
    search_dict = _scoped_search(search, actor_role, auth.ov_tenant_id, allowed_ids)

    offset = (page_no - 1) * page_size
    page_result = await UserCRUD(_unscoped_auth(), db).page(
        offset=offset,
        limit=page_size,
        order_by=order_by or [{"id": "asc"}],
        search=search_dict,
        preload=_USER_PRELOAD,
    )
    users = list(page_result.items)
    page_result.items = await _enrich_users(db, users)
    return page_result  # type: ignore[return-value]


async def list_users(
    auth: AuthSchema,
    db: AsyncSession,
    *,
    search: UserQueryParam | None = None,
    order_by: list[dict[str, str]] | None = None,
) -> list[UserOutSchema]:
    """FA 用户未分页列表（导出等内部复用）。"""
    actor_role = _ensure_can_manage(auth)
    allowed_ids = await _team_member_ids(db, auth.ov_tenant_id) if actor_role == "team_admin" and auth.ov_tenant_id is not None else None
    search_dict = _scoped_search(search, actor_role, auth.ov_tenant_id, allowed_ids)

    users = list(
        await UserCRUD(_unscoped_auth(), db).get_list(
            search=search_dict,
            order_by=order_by,
            preload=_USER_PRELOAD,
        )
    )
    return await _enrich_users(db, users)


async def get_user(auth: AuthSchema, db: AsyncSession, user_id: int) -> UserOutSchema:
    """用户详情：团队隔离后返回富化响应（不含 key 密文/明文）。"""
    _ensure_can_manage(auth)
    target = await ov_service.get_target_scoped(db, auth, user_id)
    user = await UserCRUD(_unscoped_auth(), db).get(id=user_id, preload=_USER_PRELOAD)
    if user is None:
        raise CustomException(msg="用户不存在", code=RET.NOT_FOUND.code)
    profile = target.profile
    tenant = await db.get(Tenant, profile.tenant_id) if profile is not None and profile.tenant_id is not None else None
    return _apply_ov_fields(_base_out(user), user, profile, tenant)


# ---------------------------------------------------------------------------
# FA 字段校验 / 关联同步
# ---------------------------------------------------------------------------


async def _validate_dept_id(db: AsyncSession, dept_id: int | None) -> None:
    if dept_id is None:
        return
    dept = (
        await db.scalars(select(DeptModel).where(DeptModel.id == dept_id, DeptModel.is_deleted == False))  # noqa: E712
    ).first()
    if dept is None:
        raise CustomException(msg="该数据不存在", code=RET.BAD_REQUEST.code)
    if dept.status == 1:
        raise CustomException(msg="部门已被禁用", code=RET.BAD_REQUEST.code)


async def _check_create_unique(db: AsyncSession, data: UserCreateSchema) -> None:
    if data.username:
        exists = await db.scalar(
            select(UserModel.id).where(UserModel.username == data.username, UserModel.is_deleted == False)  # noqa: E712
        )
        if exists is not None:
            raise CustomException(msg="已存在相同用户名称的账号", code=RET.BAD_REQUEST.code)
    if data.mobile:
        exists = await db.scalar(
            select(UserModel.id).where(UserModel.mobile == data.mobile, UserModel.is_deleted == False)  # noqa: E712
        )
        if exists is not None:
            raise CustomException(msg="该数据已存在", code=RET.BAD_REQUEST.code)
    if data.email:
        exists = await db.scalar(
            select(UserModel.id).where(UserModel.email == data.email, UserModel.is_deleted == False)  # noqa: E712
        )
        if exists is not None:
            raise CustomException(msg="该数据已存在", code=RET.BAD_REQUEST.code)


async def _check_update_unique(db: AsyncSession, user_id: int, data: UserUpdateSchema) -> None:
    if data.username:
        exists = await db.scalar(
            select(UserModel.id).where(
                UserModel.username == data.username,
                UserModel.is_deleted == False,  # noqa: E712
                UserModel.id != user_id,
            )
        )
        if exists is not None:
            raise CustomException(msg="更新失败，账号已存在", code=RET.BAD_REQUEST.code)
    if data.mobile:
        exists = await db.scalar(
            select(UserModel.id).where(
                UserModel.mobile == data.mobile,
                UserModel.is_deleted == False,  # noqa: E712
                UserModel.id != user_id,
            )
        )
        if exists is not None:
            raise CustomException(msg="该数据已存在", code=RET.BAD_REQUEST.code)
    if data.email:
        exists = await db.scalar(
            select(UserModel.id).where(
                UserModel.email == data.email,
                UserModel.is_deleted == False,  # noqa: E712
                UserModel.id != user_id,
            )
        )
        if exists is not None:
            raise CustomException(msg="该数据已存在", code=RET.BAD_REQUEST.code)


async def _managed_role_ids(db: AsyncSession) -> set[int]:
    rows = (await db.scalars(select(RoleModel.id).where(RoleModel.code.in_(_MANAGED_ROLE_CODES)))).all()
    return set(rows)


async def _partition_role_ids(db: AsyncSession, role_ids: list[int] | None) -> tuple[set[int], list[int]]:
    """把提交的 role_ids 拆成「托管角色集合」与「自定义角色 id 列表」（去重保序）。"""
    managed_ids = await _managed_role_ids(db)
    deduped = list(dict.fromkeys(int(rid) for rid in (role_ids or [])))
    custom = [rid for rid in deduped if rid not in managed_ids]
    return managed_ids, custom


async def _resolve_custom_role_ids(db: AsyncSession, role_ids: list[int] | None) -> tuple[set[int], list[int]]:
    """校验自定义角色存在且启用（托管角色直接忽略，不参与校验）。"""
    managed_ids, custom_ids = await _partition_role_ids(db, role_ids)
    if not custom_ids:
        return managed_ids, []
    rows = (
        await db.scalars(
            select(RoleModel).where(RoleModel.id.in_(custom_ids), RoleModel.is_deleted == False)  # noqa: E712
        )
    ).all()
    found = {row.id for row in rows}
    missing = sorted(set(custom_ids) - found)
    if missing:
        raise CustomException(msg=f"角色不存在: {missing}", code=RET.BAD_REQUEST.code)
    if any(row.status != 0 for row in rows):
        raise CustomException(msg="部分角色已被禁用", code=RET.BAD_REQUEST.code)
    return managed_ids, custom_ids


async def _sync_custom_role_ids(
    db: AsyncSession, user_id: int, managed_ids: set[int], custom_ids: list[int]
) -> None:
    """只替换自定义角色关联，保留 ``sync_fa_roles`` 维护的托管角色行。"""
    existing = set(
        (await db.scalars(select(UserRolesModel.role_id).where(UserRolesModel.user_id == user_id))).all()
    )
    target = set(custom_ids)
    stale = existing - managed_ids - target
    if stale:
        await db.execute(
            delete(UserRolesModel).where(
                UserRolesModel.user_id == user_id, UserRolesModel.role_id.in_(stale)
            )
        )
    for role_id in custom_ids:
        if role_id not in existing:
            db.add(UserRolesModel(user_id=user_id, role_id=role_id))
    await db.flush()


async def _resolve_position_ids(db: AsyncSession, position_ids: list[int] | None) -> list[int]:
    ids = list(dict.fromkeys(int(pid) for pid in (position_ids or [])))
    if not ids:
        return []
    rows = (
        await db.scalars(
            select(PositionModel).where(PositionModel.id.in_(ids), PositionModel.is_deleted == False)  # noqa: E712
        )
    ).all()
    found = {row.id for row in rows}
    missing = sorted(set(ids) - found)
    if missing:
        raise CustomException(msg=f"岗位不存在: {missing}", code=RET.BAD_REQUEST.code)
    if any(row.status != 0 for row in rows):
        raise CustomException(msg="部分岗位已被禁用", code=RET.BAD_REQUEST.code)
    return ids


async def _sync_position_ids(db: AsyncSession, user_id: int, position_ids: list[int]) -> None:
    await db.execute(delete(UserPositionsModel).where(UserPositionsModel.user_id == user_id))
    for position_id in position_ids:
        db.add(UserPositionsModel(user_id=user_id, position_id=position_id))
    await db.flush()


def _prevalidate_password(password: str, *, label: str = "新密码") -> None:
    """桥接层的口令前置校验（与 OV 用户请求模型同约束，确保返回 400 中文错误而非 422/500）。

    错误文案绝不拼接口令原值——任何 ``ValidationError`` / 异常文本都不得回显明文密码。
    """
    if not password or not password.strip():
        raise CustomException(msg=f"{label}不能为空", code=RET.BAD_REQUEST.code)
    if len(password) < 8 or len(password) > 128:
        raise CustomException(msg=f"{label}长度需在 8-128 位之间", code=RET.BAD_REQUEST.code)
    weakness = PwdUtil.check_password_strength(password)
    if weakness is not None:
        raise CustomException(msg=weakness, code=RET.BAD_REQUEST.code)


# ---------------------------------------------------------------------------
# 创建
# ---------------------------------------------------------------------------


async def create_user(
    request: Request,
    auth: AuthSchema,
    db: AsyncSession,
    data: UserCreateSchema,
    *,
    ip: str | None,
    redis: Redis,
) -> UserOutSchema:
    """FA 建用户 → OV 开通链路；同一事务内补写 FA 基础字段、岗位与自定义角色。"""
    actor_role = _ensure_can_manage(auth)
    if data.is_superuser:
        raise CustomException(msg="不允许创建超级管理员", code=RET.BAD_REQUEST.code)
    if not data.username:
        raise CustomException(msg="用户名不能为空", code=RET.BAD_REQUEST.code)
    if not data.password:
        raise CustomException(msg="密码不能为空", code=RET.BAD_REQUEST.code)
    if is_env_admin(data.username):
        raise CustomException(msg="该用户名为环境配置的超管账号，不可重复创建", code=RET.BAD_REQUEST.code)
    # FA schema 允许 6 位密码（PASSWORD_MIN_LENGTH），OV 请求模型要求 8-128：
    # 必须在构造 OVUserCreateRequest 之前前置校验并返回 400 中文错误，
    # 避免 pydantic ValidationError 文本带入 input_value 明文密码。
    _prevalidate_password(data.password, label="密码")

    await _check_create_unique(db, data)
    await _validate_dept_id(db, data.dept_id)
    if actor_role == "team_admin" and "role_ids" in data.model_fields_set:
        _, requested_custom = await _partition_role_ids(db, data.role_ids or [])
        if requested_custom:
            raise CustomException(msg=_TEAM_ADMIN_FORBIDDEN_CHANGE_MSG, code=RET.FORBIDDEN.code)
    if actor_role == "team_admin" and data.position_ids:
        # 与编辑路径一致：team_admin 不得为新成员指定岗位（创建即赋岗等同越权变更）。
        raise CustomException(msg=_TEAM_ADMIN_FORBIDDEN_CHANGE_MSG, code=RET.FORBIDDEN.code)
    managed_ids, custom_role_ids = await _resolve_custom_role_ids(db, data.role_ids)
    position_ids = await _resolve_position_ids(db, data.position_ids)

    role = data.ov_role or "user"
    tenant_id = data.tenant_id
    if actor_role == "team_admin":
        if role != "user":
            raise CustomException(msg=_TEAM_ADMIN_ROLE_CHANGE_MSG, code=RET.FORBIDDEN.code)
        if auth.ov_tenant_id is None:
            raise CustomException(msg=NO_TENANT_MSG, code=RET.FORBIDDEN.code)
        tenant_id = auth.ov_tenant_id
    if tenant_id is None:
        # 无团队：忽略显式 ov_user_id/seed（开通时再定），角色仅允许 user（OV 服务校验）
        ov_user_id = None
        seed = None
    else:
        ov_user_id = data.ov_user_id
        seed = data.seed

    payload = OVUserCreateRequest(
        username=data.username,
        password=data.password,
        tenant_id=tenant_id,
        ov_user_id=ov_user_id,
        role=role,
        seed=seed,
    )
    # 仅在有团队（将要触达 OV）时解析 root 客户端；无团队本地创建不依赖 root key
    admin_api = get_root_admin_api(request) if tenant_id is not None else None
    target = await ov_service.create_user(db, admin_api, auth, payload, ip=ip)

    # 同一事务补写 FA 基础字段
    target.user.name = data.name or data.username
    for field in ("email", "mobile", "gender", "avatar", "description", "dept_id"):
        value = getattr(data, field)
        if value is not None:
            setattr(target.user, field, value)
    if auth.user.id:
        target.user.updated_id = auth.user.id
    await db.flush()

    await _sync_custom_role_ids(db, target.user.id, managed_ids, custom_role_ids)
    await _sync_position_ids(db, target.user.id, position_ids)
    await db.flush()
    return await get_user(auth, db, target.user.id)


# ---------------------------------------------------------------------------
# 编辑
# ---------------------------------------------------------------------------


async def _team_admin_changing_privileged(
    db: AsyncSession, data: UserUpdateSchema, target: TargetUser
) -> bool:
    fields_set = data.model_fields_set
    profile = target.profile
    current_tenant = profile.tenant_id if profile is not None else None
    if "tenant_id" in fields_set and data.tenant_id is not None and data.tenant_id != current_tenant:
        return True
    if "ov_role" in fields_set and data.ov_role is not None:
        current_ov_role = "team_admin" if (profile is not None and profile.ov_role == "admin") else "user"
        if data.ov_role != current_ov_role:
            return True
    if "ov_user_id" in fields_set and data.ov_user_id is not None:
        current_ov_user_id = profile.ov_user_id if profile is not None else None
        if data.ov_user_id != current_ov_user_id:
            return True
    if "seed" in fields_set and data.seed is not None:
        return True
    if "role_ids" in fields_set:
        _, requested_custom = await _partition_role_ids(db, data.role_ids or [])
        managed_ids = await _managed_role_ids(db)
        existing = set(
            (await db.scalars(select(UserRolesModel.role_id).where(UserRolesModel.user_id == target.user.id))).all()
        )
        if set(requested_custom) != (existing - managed_ids):
            return True
    if "position_ids" in fields_set:
        requested = {int(pid) for pid in (data.position_ids or [])}
        existing_positions = set(
            (
                await db.scalars(
                    select(UserPositionsModel.position_id).where(UserPositionsModel.user_id == target.user.id)
                )
            ).all()
        )
        if requested != existing_positions:
            return True
    return False


async def update_user(
    request: Request,
    auth: AuthSchema,
    db: AsyncSession,
    user_id: int,
    data: UserUpdateSchema,
    *,
    ip: str | None,
    redis: Redis,
) -> UserOutSchema:
    """FA 编辑用户：团队隔离 + OV 改角色/两段式开通 + FA 基础字段与关联更新。"""
    actor_role = _ensure_can_manage(auth)
    target = await ov_service.get_target_scoped(db, auth, user_id)
    ov_service._ensure_target_not_env_admin(target.user.username)  # noqa: SLF001

    fields_set = data.model_fields_set
    if actor_role == "team_admin" and await _team_admin_changing_privileged(db, data, target):
        raise CustomException(msg=_TEAM_ADMIN_FORBIDDEN_CHANGE_MSG, code=RET.FORBIDDEN.code)

    await _check_update_unique(db, user_id, data)
    if "dept_id" in fields_set and data.dept_id is not None:
        await _validate_dept_id(db, data.dept_id)

    custom_roles: list[int] | None = None
    managed_ids: set[int] = set()
    if "role_ids" in fields_set:
        managed_ids, custom_roles = await _resolve_custom_role_ids(db, data.role_ids or [])
    position_ids: list[int] | None = None
    if "position_ids" in fields_set:
        position_ids = await _resolve_position_ids(db, data.position_ids or [])
    if data.password:
        _prevalidate_password(data.password)

    # 基础字段（先写库并 flush：唯一约束等本地错误发生在触达 OV 之前）
    update_data = data.model_dump(
        exclude_unset=True,
        exclude_none=True,
        exclude={
            "tenant_id",
            "ov_role",
            "ov_user_id",
            "seed",
            "role_ids",
            "position_ids",
            "password",
            "status",
        },
    )
    for key, value in update_data.items():
        if hasattr(target.user, key):
            setattr(target.user, key, value)
    if auth.user.id and hasattr(target.user, "updated_id"):
        target.user.updated_id = auth.user.id
    await db.flush()

    profile = target.profile
    provisioned_before = profile is not None and profile.tenant_id is not None
    provisioned_now = False

    # 1) 团队归属：未开通用户可补选团队完成开通；已开通用户禁改团队
    requested_tenant_id = data.tenant_id if "tenant_id" in fields_set else None
    current_tenant_id = profile.tenant_id if profile is not None else None
    if requested_tenant_id is not None and requested_tenant_id != current_tenant_id:
        if provisioned_before:
            raise CustomException(msg=_ALREADY_PROVISIONED_TEAM_MSG, code=RET.BAD_REQUEST.code)
        if actor_role != "admin":
            raise CustomException(msg="仅平台管理员可执行开通操作", code=RET.FORBIDDEN.code)
        admin_api = get_root_admin_api(request)
        provision_payload = OVUserProvisionRequest(
            tenant_id=requested_tenant_id,
            role=data.ov_role or "user",
            ov_user_id=data.ov_user_id,
            seed=data.seed,
        )
        target = await ov_service.provision_user(db, admin_api, auth, target, provision_payload, ip=ip)
        provisioned_now = True
        profile = target.profile

    # 2) OV 角色变更（目标已开通且请求携带不同 ov_role）
    if not provisioned_now and "ov_role" in fields_set and data.ov_role is not None:
        profile = target.profile
        is_provisioned = (
            profile is not None and profile.tenant_id is not None and bool(profile.ov_user_id)
        )
        if is_provisioned:
            current_role = "team_admin" if profile.ov_role == "admin" else "user"
            if data.ov_role != current_role:
                if actor_role != "admin":
                    raise CustomException(msg="仅平台管理员可变更角色", code=RET.FORBIDDEN.code)
                admin_api = get_root_admin_api(request)
                await ov_service.set_role(db, admin_api, auth, target, data.ov_role, ip=ip)
        elif data.ov_role != "user":
            if target.role == "admin":
                raise CustomException(msg="平台管理员没有 OpenViking 角色", code=RET.BAD_REQUEST.code)
            raise CustomException(msg="该用户尚未开通，请先执行开通操作", code=RET.CONFLICT.code)

    # 3) 自定义角色 / 岗位关联
    if custom_roles is not None:
        await _sync_custom_role_ids(db, target.user.id, managed_ids, custom_roles)
    if position_ids is not None:
        await _sync_position_ids(db, target.user.id, position_ids)

    # 4) 口令：走 OV reset_password 的强度与置位语义（禁止直接写 FA 哈希）
    if data.password:
        reset_payload = OVUserResetPasswordRequest(new_password=data.password, regenerate_key=False)
        await ov_service.reset_password(db, None, auth, target, payload=reset_payload, ip=ip)

    # 5) 状态变更：复用 OV set_enabled（自操作/末位平台管理员/会话踢出守卫）
    if "status" in fields_set and data.status is not None and data.status != target.user.status:
        await ov_service.set_enabled(db, auth, target, data.status == 0, redis=redis, ip=ip)

    await db.flush()
    return await get_user(auth, db, user_id)


# ---------------------------------------------------------------------------
# 删除 / 重置密码 / 批量启停
# ---------------------------------------------------------------------------


async def delete_users(
    request: Request,
    auth: AuthSchema,
    db: AsyncSession,
    ids: list[int],
    *,
    redis: Redis,
    ip: str | None,
) -> None:
    """批量删除：先全量预检（任一失败整体拒绝），再逐个走 OV 销户/本地删除。"""
    if not ids:
        raise CustomException(msg="删除失败，删除对象不能为空", code=RET.BAD_REQUEST.code)
    _ensure_can_manage(auth)
    unique_ids = list(dict.fromkeys(ids))
    targets: list[TargetUser] = []
    for user_id in unique_ids:
        target = await ov_service.get_target_scoped(db, auth, user_id)
        ov_service._ensure_target_not_env_admin(target.user.username)  # noqa: SLF001
        targets.append(target)

    for target in targets:
        needs_ov = bool(target.profile is not None and target.profile.ov_user_id)
        admin_api = get_root_admin_api(request) if needs_ov else None
        await ov_service.delete_user(db, admin_api, auth, target, redis=redis, ip=ip)


async def reset_password(
    request: Request,
    auth: AuthSchema,
    db: AsyncSession,
    user_id: int,
    new_password: str,
    *,
    ip: str | None,
) -> UserOutSchema:
    """重置密码：团队隔离 + OV 语义（不联动重签、成功后置首登改密）。"""
    _ensure_can_manage(auth)
    target = await ov_service.get_target_scoped(db, auth, user_id)
    ov_service._ensure_target_not_env_admin(target.user.username)  # noqa: SLF001
    _prevalidate_password(new_password)
    payload = OVUserResetPasswordRequest(new_password=new_password, regenerate_key=False)
    await ov_service.reset_password(db, None, auth, target, payload=payload, ip=ip)
    return await get_user(auth, db, user_id)


async def batch_set_status(
    auth: AuthSchema,
    db: AsyncSession,
    data: BatchSetAvailable,
    *,
    redis: Redis,
    ip: str | None,
) -> None:
    """批量启停：先逐个团队隔离预检，再复用 OV set_enabled（会话踢出与守卫）。"""
    _ensure_can_manage(auth)
    unique_ids = list(dict.fromkeys(data.ids))
    targets: list[TargetUser] = []
    for user_id in unique_ids:
        target = await ov_service.get_target_scoped(db, auth, user_id)
        ov_service._ensure_target_not_env_admin(target.user.username)  # noqa: SLF001
        targets.append(target)

    active = data.status == 0
    for target in targets:
        await ov_service.set_enabled(db, auth, target, active, redis=redis, ip=ip)
