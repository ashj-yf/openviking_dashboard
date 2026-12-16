"""团队领域逻辑：列表 / 详情聚合 / 本地编辑 / 同步 / 创建（含初始 team_admin）/ 硬删。

行为逐条对照现网 ``app/services/tenant_service.py``（迁移基座为 FA）：

- 本地成员从 ``dashboard_users`` 变为 ``sys_user`` + ``ov_user_profile``；
- 会话模型从「服务内多次 commit」变为「请求事务」（``db_getter``）：本模块**不 commit**，
  唯一例外是删除团队时 OV 拒绝的失败路径——fail 审计必须在透传错误前提交落库；
- 团队删除沿用现网的物理删除语义并按 DEC-034 扩展：团队成员的 ``sys_user`` 行一并删除。
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema
from app.core.database import async_db_session
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.modules.system.user.model import UserModel
from app.plugin.module_ov_audit.service import record_audit
from app.plugin.module_ov_openviking.admin import OVAdminAPI
from app.plugin.module_ov_openviking.client import OpenVikingError
from app.plugin.module_ov_openviking.payloads import (
    extract_admin_key,
    extract_remote_role,
    extract_remote_user_id,
    extract_users_list,
)
from app.plugin.module_ov_tenant.model import Tenant
from app.plugin.module_ov_tenant.schema import (
    SyncUserInfo,
    TenantCreatedOut,
    TenantCreateRequest,
    TenantDetailOut,
    TenantListItem,
    TenantSyncReport,
)
from app.plugin.module_ov_user.model import OVUserProfile
from app.plugin.module_ov_user.service import create_initial_team_admin

_CONFLICT_ACCOUNT_MSG = "团队 account_id 已存在"
_CONFLICT_USERNAME_MSG = "登录名已存在"
_LOCAL_WRITE_FAILED_MSG = "OpenViking 账户已创建但本地记录失败，请在列表执行同步补偿"
_NOT_FOUND_MSG = "团队不存在"
_CONFIRM_REQUIRED_MSG = "请确认删除操作"


def to_list_item(tenant: Tenant, user_count: int) -> TenantListItem:
    return TenantListItem(
        id=tenant.id,
        account_id=tenant.ov_account_id,
        display_name=tenant.display_name,
        remark=tenant.remark,
        admin_user_id=tenant.admin_user_id,
        user_count=user_count,
        synced_at=tenant.synced_at,
        created_at=tenant.created_time,
    )


_to_list_item = to_list_item  # 模块内沿用旧短名


async def list_tenants(db: AsyncSession, q: str | None) -> list[TenantListItem]:
    """本地聚合用户数（一条 group_by 查询），不触达 OV。"""
    stmt = (
        select(Tenant, func.count(OVUserProfile.id))
        .outerjoin(OVUserProfile, OVUserProfile.tenant_id == Tenant.id)
        .group_by(Tenant.id)
        .order_by(Tenant.id)
    )
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Tenant.ov_account_id.ilike(like), Tenant.display_name.ilike(like)))
    rows = (await db.execute(stmt)).all()
    return [_to_list_item(tenant, int(count)) for tenant, count in rows]


async def user_count(db: AsyncSession, tenant_id: int) -> int:
    return await db.scalar(
        select(func.count()).select_from(OVUserProfile).where(OVUserProfile.tenant_id == tenant_id)
    ) or 0


async def _ov_section(call) -> tuple[Any | None, str | None]:  # noqa: ANN001 - 现网同款签名
    try:
        return await call(), None
    except OpenVikingError as exc:
        logger.warning("OV 聚合区降级 path={} status={}", exc.path, exc.status_code)
        return None, exc.message


async def get_detail(db: AsyncSession, admin_api: OVAdminAPI, tenant_id: int) -> TenantDetailOut | None:
    """本地信息 + OV 三个区块；任一区块失败时降级并写入 ``ov_error``，不整体失败。"""
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        return None
    count = await user_count(db, tenant_id)
    ov_account, e1 = await _ov_section(lambda: admin_api.get_account(tenant.ov_account_id))
    configuration, e2 = await _ov_section(lambda: admin_api.get_configuration(tenant.ov_account_id))
    settings, e3 = await _ov_section(lambda: admin_api.get_settings(tenant.ov_account_id))
    errors = [e for e in (e1, e2, e3) if e]
    item = _to_list_item(tenant, count)
    return TenantDetailOut(
        **item.model_dump(),
        ov_account=ov_account,
        configuration=configuration,
        settings=settings,
        ov_error="；".join(errors) if errors else None,
    )


async def update_local(
    db: AsyncSession, tenant_id: int, display_name: str | None, remark: str | None
) -> Tenant | None:
    """只改本地 ``display_name`` / ``remark``（提交由请求事务收口）。"""
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        return None
    if display_name is not None:
        tenant.display_name = display_name
    if remark is not None:
        tenant.remark = remark
    await db.flush()
    return tenant


async def sync_users(db: AsyncSession, admin_api: OVAdminAPI, tenant: Tenant) -> TenantSyncReport:
    """以 OV 用户列表校准本地映射；只报告差异，不自动建账（Q：绑定已有 OV 用户默认不允许）。"""
    payload = await admin_api.list_users(tenant.ov_account_id)
    remote: dict[str, str | None] = {}
    for entry in extract_users_list(payload):
        ov_user_id = extract_remote_user_id(entry)
        if ov_user_id:
            remote[ov_user_id] = extract_remote_role(entry)

    locals_ = (
        await db.execute(
            select(OVUserProfile, UserModel.username)
            .join(UserModel, UserModel.id == OVUserProfile.user_id)
            .where(OVUserProfile.tenant_id == tenant.id)
        )
    ).all()
    # 只把已映射到 OV 的本地用户纳入对账（两段式开通前的档案行没有 ov_user_id）
    local_map = {
        profile.ov_user_id: SyncUserInfo(ov_user_id=profile.ov_user_id, username=username)
        for profile, username in locals_
        if profile.ov_user_id
    }

    missing_local = [
        SyncUserInfo(ov_user_id=ov_user_id, ov_role=role)
        for ov_user_id, role in remote.items()
        if ov_user_id not in local_map
    ]
    extra_local = [info for ov_user_id, info in local_map.items() if ov_user_id not in remote]
    matched = len(set(remote) & set(local_map))

    tenant.synced_at = datetime.now(UTC)
    await db.flush()

    return TenantSyncReport(
        account_id=tenant.ov_account_id,
        ov_user_count=len(remote),
        local_user_count=len(local_map),
        matched=matched,
        missing_local=missing_local,
        extra_local=extra_local,
        synced_at=tenant.synced_at,
    )


async def get_raw(db: AsyncSession, tenant_id: int) -> Tenant | None:
    return await db.get(Tenant, tenant_id)


async def create_tenant(
    db: AsyncSession,
    admin_api: OVAdminAPI,
    auth: AuthSchema,
    payload: TenantCreateRequest,
    *,
    ip: str | None,
) -> TenantCreatedOut:
    """创建团队：本地查重 → 先调 OV（失败零写入）→ 写 tenant → 建初始 team_admin → 审计两条。"""
    # 本地先拦重复，避免无谓 OV 调用
    exists = await db.scalar(select(Tenant).where(Tenant.ov_account_id == payload.account_id))
    if exists is not None:
        raise CustomException(msg=_CONFLICT_ACCOUNT_MSG, code=RET.CONFLICT.code)

    username_exists = await db.scalar(select(UserModel).where(UserModel.username == payload.admin_username))
    if username_exists is not None:
        raise CustomException(msg=_CONFLICT_USERNAME_MSG, code=RET.CONFLICT.code)

    # 先 OV：OV 失败时本地零写入（OpenVikingError 由全局处理器透传）
    resp = await admin_api.create_account(
        payload.account_id,
        payload.admin_user_id,
        seed=payload.seed,
    )

    tenant = Tenant(
        ov_account_id=payload.account_id,
        admin_user_id=payload.admin_user_id,
        display_name=payload.display_name,
        remark=payload.remark,
    )
    db.add(tenant)
    try:
        await db.flush()  # 拿到 tenant.id
        # 初始 team_admin：先落用户行拿到 id，再写 key_record
        admin_key = extract_admin_key(resp)
        team_admin = await create_initial_team_admin(
            db,
            tenant_id=tenant.id,
            username=payload.admin_username,
            password=payload.admin_password,
            ov_user_id=payload.admin_user_id,
            admin_key=admin_key,
            seed_used=payload.seed is not None,
            issued_by=auth.user.id if auth else None,
        )
    except CustomException:
        raise  # AST 护栏（test_ast_guard_broad_except_requires_custom_exception_passthrough）：转换异常前先透传业务异常
    except Exception:  # noqa: BLE001 - OV 成功后的任一本地写失败（含 name 溢出类 DB 异常）统一转补偿语义
        # OV 账户已成，本地回滚丢弃半成品行；fail 审计必须落库留存——请求事务会随异常回滚，
        # 不能在挂有半成品写的事务里直接 commit；先回滚释放写锁（SQLite 双写者互斥），
        # 再用独立短会话落审计（与 tenant.delete.fail 同语义）
        logger.error("OV 账户已创建但本地记录失败，需要人工同步补偿 account={}", payload.account_id)
        await db.rollback()
        async with async_db_session() as audit_db:
            await record_audit(
                audit_db,
                "tenant.create.fail",
                actor=auth,
                target_type="tenant",
                target_id=payload.account_id,
                detail={"display_name": payload.display_name},
                ip=ip,
            )
            await audit_db.commit()
        raise CustomException(msg=_LOCAL_WRITE_FAILED_MSG, code=RET.INTERNAL_SERVER_ERROR.code)

    await record_audit(
        db,
        "tenant.create",
        actor=auth,
        target_type="tenant",
        target_id=payload.account_id,
        detail={"display_name": payload.display_name, "key_provisioned": bool(admin_key)},
        ip=ip,
    )
    await record_audit(
        db,
        "user.create",
        actor=auth,
        target_type="dashboard_user",
        target_id=str(team_admin.id),
        detail={
            "source": "tenant_init_admin",
            "tenant": payload.account_id,
            "username": payload.admin_username,
            "key_provisioned": bool(admin_key),
            "seed_used": payload.seed is not None,
        },
        ip=ip,
    )

    return TenantCreatedOut(
        id=tenant.id,
        account_id=payload.account_id,
        admin_user_id=payload.admin_user_id,
        team_admin_id=team_admin.id,
        team_admin_username=team_admin.username,
        key_provisioned=bool(admin_key),
    )


async def delete_tenant(
    db: AsyncSession,
    admin_api: OVAdminAPI,
    tenant_id: int,
    *,
    confirm: bool,
    auth: AuthSchema,
    ip: str | None,
) -> None:
    """删除团队：confirm 守卫 → 先调 OV → 失败审计 fail 后透传 / 成功审计后物理删除（级联）。"""
    if not confirm:
        raise CustomException(msg=_CONFIRM_REQUIRED_MSG, code=RET.BAD_REQUEST.code)
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise CustomException(msg=_NOT_FOUND_MSG, code=RET.NOT_FOUND.code)
    try:
        await admin_api.delete_account(tenant.ov_account_id)
    except OpenVikingError:
        await record_audit(
            db, "tenant.delete.fail", actor=auth, target_type="tenant", target_id=tenant.ov_account_id, ip=ip
        )
        # 现网语义：失败审计要真正落库留存；请求事务会随异常回滚，这里先提交再透传。
        # 前提（评审 Minor-2 锁定）：OV 调用前本事务无任何挂起写（confirm 守卫与 get 均为只读），
        # 本次 commit 只会把 fail 审计落库，不会夹带半成品行。
        await db.commit()
        raise
    await record_audit(
        db,
        "tenant.delete",
        actor=auth,
        target_type="tenant",
        target_id=tenant.ov_account_id,
        detail={"user_count": await user_count(db, tenant_id)},
        ip=ip,
    )
    # 物理删除（DEC-034）：先删团队成员的 sys_user 行（档案/密钥/角色关联随外键级联），
    # 再删团队行（兜底清掉剩余档案与密钥记录）
    member_ids = (
        (await db.execute(select(OVUserProfile.user_id).where(OVUserProfile.tenant_id == tenant.id)))
        .scalars()
        .all()
    )
    if member_ids:
        await db.execute(delete(UserModel).where(UserModel.id.in_(member_ids)))
    await db.delete(tenant)
    await db.flush()
