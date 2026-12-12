"""OV 用户域服务：``/me``、改密与用户管理 10 操作（M5 交付的 ``create_initial_team_admin`` 同文件保留）。

行为逐条对照现网 ``app/services/user_service.py`` 与 ``app/services/auth_service.py::change_password``：

- 本体从 ``dashboard_users`` 变为 ``sys_user`` + ``ov_user_profile``，看板三角色按
  :func:`roles.dashboard_role_of` 派生（不落列）；
- 会话模型从「服务内多次 commit」变为「请求事务」（``db_getter``）：本模块不 commit，
  三类例外——
  1. key 签发失败：半成品行（停用 + OV 归属、无密文）与 ``user.key.issue_failed`` 审计
     必须留存，先 commit 再抛 502；
  2. OV 拒绝销户：fail 审计必须留存，先 commit 再透传（M5 报告 §8-6 范式）；
  3. OV 成功后本地写失败：回滚半成品，用独立短会话落 ``user.create.fail`` /
     ``user.provision.fail`` 审计再抛 500（DEC-058 §10.1 统一补偿语义）；
- 明文口令与明文 key 绝不出现在日志、审计与任何响应里；团队隔离在 :func:`get_target_scoped`
  单点注入（DEC-011），不使用 FA 的 ``Permission.data_scope``。
"""

from dataclasses import dataclass
from datetime import UTC, datetime

from redis.asyncio.client import Redis
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.core.ov_crypto import encrypt_secret
from app.core.ov_identity import assert_not_env_admin, is_env_admin, tenant_scope
from app.modules.monitor.online.service import OnlineService
from app.modules.system.user.model import UserModel
from app.plugin.module_ov_audit.service import record_audit
from app.plugin.module_ov_openviking.client import OpenVikingError
from app.plugin.module_ov_openviking.payloads import (
    extract_remote_role,
    extract_remote_user_id,
    extract_user_key,
    extract_users_list,
)
from app.plugin.module_ov_tenant.model import Tenant
from app.plugin.module_ov_user.model import KeyRecord, OVUserProfile
from app.plugin.module_ov_user.roles import OV_ROLE_BY_DASHBOARD, dashboard_role_of, sync_fa_roles
from app.plugin.module_ov_user.schema import (
    OVMeOutSchema,
    OVUserCreateRequest,
    OVUserOut,
    OVUserProvisionRequest,
    OVUserResetPasswordRequest,
    OVUserSyncReport,
)
from app.utils.password_util import PwdUtil

#: ``.env`` 超管在界面改密被拒的文案（沿用现网）
ENV_ADMIN_CHANGE_PASSWORD_MSG = "超管账号密码仅可通过 .env 配置修改，重启服务后生效"
#: ``.env`` 超管作为操作目标时的一致文案（沿用现网）
ENV_ADMIN_PROTECTED_MSG = "超管账号受环境配置保护，无法在界面修改"

_NOT_FOUND_MSG = "用户不存在"
_PROVISION_NOT_OPEN_MSG = "该用户尚未开通，请先执行开通操作"
_ALREADY_PROVISIONED_MSG = "该用户已开通"
_LOCAL_USER_WRITE_FAILED_MSG = "OpenViking 用户已创建但本地记录失败，请在用户列表执行同步补偿"
_KEY_ISSUE_FAILED_MSG = "OpenViking 用户已创建但密钥签发失败，请稍后重试签发"


# ---------------------------------------------------------------------------
# M5 交付：初始团队管理员创建（团队插件创建流程复用）
# ---------------------------------------------------------------------------


async def create_initial_team_admin(
    db: AsyncSession,
    *,
    tenant_id: int,
    username: str,
    password: str,
    ov_user_id: str,
    admin_key: str | None = None,
    seed_used: bool = False,
    issued_by: int | None = None,
) -> UserModel:
    """创建团队的初始管理员：一条 ``sys_user`` + 一条 ``ov_user_profile``（+ 有 key 时的 ``key_records``）。

    - ``sys_user``：登录名、口令用 FA 的 pbkdf2 哈希（``ahash_password`` 在线程池执行，
      避免 60 万次迭代占住事件循环）、展示名用登录名、启用（``status=0``）；
    - ``ov_user_profile``：绑定团队与 OV 身份、``ov_role="admin"``、``must_change_password=True``
      （首次登录先改密）；有 admin key 时用 ``OV_CRYPTO_SECRET`` 加密留存；
    - ``key_records``：有 admin key 时再写一条，只存前 8 位 ``key_hint``，绝不存明文。

    明文 key 与口令不出现在返回值（返回 ``sys_user`` 行）、日志与任何响应里。
    本函数只 ``flush`` 不 commit——与调用方（创建团队流程）共用同一个请求事务。
    """
    user = UserModel(
        username=username,
        password=await PwdUtil.ahash_password(password),
        name=username,
        is_superuser=False,
        status=0,
    )
    db.add(user)
    await db.flush()  # 拿到 user.id
    db.add(
        OVUserProfile(
            user_id=user.id,
            tenant_id=tenant_id,
            ov_user_id=ov_user_id,
            ov_role="admin",
            ov_user_key_encrypted=encrypt_secret(admin_key) if admin_key else None,
            key_synced_at=datetime.now(UTC) if admin_key else None,
            must_change_password=True,
        )
    )
    if admin_key:
        db.add(
            KeyRecord(
                tenant_id=tenant_id,
                user_id=user.id,
                ov_user_id=ov_user_id,
                key_kind="admin",
                key_hint=admin_key[:8],
                seed_used=seed_used,
                issued_by=issued_by,
            )
        )
    await db.flush()
    return user


# ---------------------------------------------------------------------------
# 会话吊销（复用 FA 在线用户服务，DEC-054）
# ---------------------------------------------------------------------------


async def kick_user_sessions(redis: Redis, user_id: int) -> int:
    """踢出某用户当前全部在线会话（访问令牌、刷新令牌、会话键一并删除）。"""
    sessions = await OnlineService.get_current_user_sessions(redis, user_id)
    for session in sessions:
        await OnlineService.delete_online(redis, session["session_id"])
    return len(sessions)


# ---------------------------------------------------------------------------
# /me 与改密（对账表 #3 / #4）
# ---------------------------------------------------------------------------


async def get_profile(db: AsyncSession, user_id: int) -> OVUserProfile | None:
    """按 user_id 取 OV 档案行（无行返回 None：FA 系统用户页建立的账号）。"""
    return (await db.scalars(select(OVUserProfile).where(OVUserProfile.user_id == user_id))).first()


async def me(db: AsyncSession, auth: AuthSchema) -> OVMeOutSchema:
    """当前登录用户信息（DEC-054：对任何已登录用户都给出 200 数据；无档案行各字段取空值）。"""
    user = await db.get(UserModel, auth.user.id)
    if user is None:  # 认证链路刚校验过存在性；防御分支
        raise CustomException(msg="用户不存在", code=RET.NOT_FOUND.code)
    profile = await get_profile(db, user.id)
    tenant_id = profile.tenant_id if profile else None
    account_id = None
    if tenant_id is not None:
        tenant = await db.get(Tenant, tenant_id)
        account_id = tenant.ov_account_id if tenant else None
    return OVMeOutSchema(
        id=user.id,
        username=user.username,
        role=dashboard_role_of(user.is_superuser, profile.ov_role if profile else None),
        is_active=user.status == 0,
        tenant_id=tenant_id,
        account_id=account_id,
        ov_user_id=profile.ov_user_id if profile else None,
        ov_role=profile.ov_role if profile else None,
        has_ov_key=bool(profile.ov_user_key_encrypted) if profile else False,
        key_synced_at=profile.key_synced_at if profile else None,
        must_change_password=profile.must_change_password if profile else False,
        is_env_admin=auth.is_env_admin,
    )


async def change_password(
    db: AsyncSession,
    auth: AuthSchema,
    *,
    old_password: str,
    new_password: str,
    redis: Redis,
    ip: str | None,
) -> None:
    """自助改密：校验旧口令（M3a 兼容校验、不做强度检查）、新旧相同拒绝、新口令走 FA 强度规则。

    成功后 ``must_change_password=False`` 解除改密门禁，并吊销该用户全部在线会话
    （含发起本次请求的那一个——初始口令换来的令牌也必须作废，DEC-054）。
    """
    assert_not_env_admin(auth, ENV_ADMIN_CHANGE_PASSWORD_MSG)
    user = await db.get(UserModel, auth.user.id)
    if user is None:
        raise CustomException(msg="用户不存在", code=RET.NOT_FOUND.code)
    if not await PwdUtil.averify_password(old_password, user.password):
        raise CustomException(msg="旧密码不正确", code=RET.BAD_REQUEST.code)
    if new_password == old_password:
        raise CustomException(msg="新密码不能与旧密码相同", code=RET.BAD_REQUEST.code)
    weakness = PwdUtil.check_password_strength(new_password)
    if weakness is not None:
        raise CustomException(msg=weakness, code=RET.BAD_REQUEST.code)

    user.password = await PwdUtil.ahash_password(new_password)
    profile = await get_profile(db, user.id)
    if profile is not None:
        profile.must_change_password = False
    await db.flush()
    kicked = await kick_user_sessions(redis, user.id)
    logger.info("自助改密成功并吊销会话 user_id={} kicked={}", user.id, kicked)
    await record_audit(db, "auth.password.change", actor=auth, ip=ip)


# ---------------------------------------------------------------------------
# 用户管理 10 操作（对账表 #16–#25）
# ---------------------------------------------------------------------------


@dataclass
class TargetUser:
    """取数结果：``sys_user`` 行 + OV 档案行 + 派生看板角色。"""

    user: UserModel
    profile: OVUserProfile | None
    role: str


def _ensure_target_not_env_admin(username: str | None) -> None:
    """目标账号是 ``.env`` 超管时拒绝（该断言针对目标的用户名，与操作者无关，01 AUTH-3）。"""
    if is_env_admin(username):
        raise CustomException(msg=ENV_ADMIN_PROTECTED_MSG, code=RET.FORBIDDEN.code)


def _ensure_create_username_not_env_admin(username: str) -> None:
    """建用户与 ``.env`` 超管同名的守卫（400，文案沿用现网）。"""
    if is_env_admin(username):
        raise CustomException(msg="该用户名为环境配置的超管账号，不可重复创建", code=RET.BAD_REQUEST.code)


async def _count_team_admins(db: AsyncSession, tenant_id: int) -> int:
    return (
        await db.scalar(
            select(func.count())
            .select_from(OVUserProfile)
            .join(UserModel, UserModel.id == OVUserProfile.user_id)
            .where(
                OVUserProfile.tenant_id == tenant_id,
                OVUserProfile.ov_role == "admin",
                UserModel.is_deleted == False,  # noqa: E712
            )
        )
        or 0
    )


async def _last_active_platform_admin(db: AsyncSession, exclude_id: int | None = None) -> bool:
    stmt = (
        select(func.count())
        .select_from(UserModel)
        .where(UserModel.is_superuser.is_(True), UserModel.status == 0, UserModel.is_deleted == False)  # noqa: E712
    )
    if exclude_id is not None:
        stmt = stmt.where(UserModel.id != exclude_id)
    return (await db.scalar(stmt) or 0) == 0


async def get_target_scoped(db: AsyncSession, auth: AuthSchema, user_id: int) -> TargetUser:
    """统一取数函数（带团队隔离）：所有按 id 取目标用户的入口都必须经过它。

    - 不存在 → 404；操作者角色为 ``user`` → 403；
    - ``team_admin`` 只能取到本团队普通成员（跨团队 / 团队管理员席位一律 403，与现网一致）；
    - 平台管理员（超管）不限团队。
    """
    user = (
        await db.scalars(select(UserModel).where(UserModel.id == user_id, UserModel.is_deleted == False))  # noqa: E712
    ).first()
    if user is None:
        raise CustomException(msg=_NOT_FOUND_MSG, code=RET.NOT_FOUND.code)
    profile = await get_profile(db, user.id)
    role = dashboard_role_of(user.is_superuser, profile.ov_role if profile else None)
    actor_role = dashboard_role_of(auth.user.is_superuser, auth.ov_role)
    if actor_role == "user":
        raise CustomException(msg="无用户管理权限", code=RET.FORBIDDEN.code)
    if actor_role == "team_admin":
        target_tenant = profile.tenant_id if profile else None
        if target_tenant != auth.ov_tenant_id:
            raise CustomException(msg="只能管理本团队成员", code=RET.FORBIDDEN.code)
        if role == "team_admin":
            raise CustomException(msg="团队管理员席位仅平台管理员可操作", code=RET.FORBIDDEN.code)
    return TargetUser(user=user, profile=profile, role=role)


def _make_out(user: UserModel, profile: OVUserProfile | None, account_id: str | None) -> OVUserOut:
    has_key = bool(profile.ov_user_key_encrypted) if profile else False
    return OVUserOut(
        id=user.id,
        username=user.username,
        role=dashboard_role_of(user.is_superuser, profile.ov_role if profile else None),
        is_active=user.status == 0,
        tenant_id=profile.tenant_id if profile else None,
        account_id=account_id,
        ov_user_id=profile.ov_user_id if profile else None,
        ov_role=profile.ov_role if profile else None,
        has_key=has_key,
        key_state="current" if has_key else "pending",
        key_synced_at=profile.key_synced_at if profile else None,
        must_change_password=profile.must_change_password if profile else False,
        last_login_at=user.last_login,
        created_at=user.created_time,
        is_env_admin=is_env_admin(user.username),
    )


async def build_out(db: AsyncSession, target: TargetUser) -> OVUserOut:
    """目标用户 → 响应模型（控制器用；单次团队查询补 ``account_id``）。"""
    account_id = None
    if target.profile is not None and target.profile.tenant_id is not None:
        tenant = await db.get(Tenant, target.profile.tenant_id)
        account_id = tenant.ov_account_id if tenant else None
    return _make_out(target.user, target.profile, account_id)


async def list_users(
    db: AsyncSession,
    auth: AuthSchema,
    *,
    tenant_id: int | None = None,
    keyword: str | None = None,
) -> list[OVUserOut]:
    """用户列表：team_admin 强制本团队；平台管理员可按 ``tenant_id`` 筛选；keyword 匹配登录名 / OV 用户ID。"""
    actor_role = dashboard_role_of(auth.user.is_superuser, auth.ov_role)
    if actor_role == "user":
        raise CustomException(msg="无用户管理权限", code=RET.FORBIDDEN.code)
    scope = tenant_scope(auth)  # 非超管没有团队时 403（DEC-011）
    stmt = (
        select(UserModel, OVUserProfile, Tenant.ov_account_id)
        .outerjoin(OVUserProfile, OVUserProfile.user_id == UserModel.id)
        .outerjoin(Tenant, Tenant.id == OVUserProfile.tenant_id)
        .where(UserModel.is_deleted == False)  # noqa: E712
        .order_by(UserModel.id)
    )
    if scope is not None:
        stmt = stmt.where(OVUserProfile.tenant_id == scope)
    elif tenant_id is not None:
        stmt = stmt.where(OVUserProfile.tenant_id == tenant_id)
    if keyword:
        like = f"%{keyword.strip()}%"
        stmt = stmt.where(or_(UserModel.username.ilike(like), OVUserProfile.ov_user_id.ilike(like)))
    rows = (await db.execute(stmt)).all()
    return [_make_out(user, profile, account_id) for user, profile, account_id in rows]


async def _issue_initial_key(
    db: AsyncSession,
    admin_api,
    auth: AuthSchema,
    user: UserModel,
    profile: OVUserProfile,
    *,
    register_resp,
    tenant: Tenant,
    ov_user_id: str,
    seed: str | None,
    ip: str | None,
) -> str:
    """注册响应优先取 key，缺失时向 OV 补签；失败审计后以 502 中断。

    create_user 与 provision_user 共用：调用方保证 OV 注册已成功，key 到手之前
    本地不提交（key 签发失败由 :func:`_provision_failed` 提交半成品）。
    """
    new_key = extract_user_key(register_resp)
    if new_key is None:
        try:
            key_resp = await admin_api.regenerate_key(tenant.ov_account_id, ov_user_id, seed=seed)
            new_key = extract_user_key(key_resp)
        except OpenVikingError as exc:
            await _provision_failed(db, auth, user, profile, exc, ip)
    if not new_key:
        await _provision_failed(
            db,
            auth,
            user,
            profile,
            OpenVikingError(502, "OpenViking 响应中未找到 key 字段", "/key"),
            ip,
        )
    return new_key


async def _provision_failed(
    db: AsyncSession,
    auth: AuthSchema,
    user: UserModel,
    profile: OVUserProfile,
    exc: OpenVikingError,
    ip: str | None,
) -> None:
    """key 签发失败收口：fail 审计 + 半成品行（停用、OV 归属、无密文）先 commit 再抛 502。"""
    logger.error("OV 用户已创建但 key 签发失败 username={} status={}", user.username, exc.status_code)
    await record_audit(
        db,
        "user.key.issue_failed",
        actor=auth,
        target_type="dashboard_user",
        target_id=str(user.id),
        detail={"ov_user_id": profile.ov_user_id},
        ip=ip,
    )
    await db.commit()
    raise CustomException(
        msg=_KEY_ISSUE_FAILED_MSG,
        code=RET.BAD_GATEWAY.code,
        data={"user_id": user.id, "ov_user_id": profile.ov_user_id},
    )


async def _store_fresh_key(
    db: AsyncSession,
    user: UserModel,
    profile: OVUserProfile,
    plain_key: str,
    *,
    seed_used: bool,
    issued_by: int | None,
) -> None:
    """覆盖密文并翻转 current 记录（部分唯一索引保证一人一条 current）；调用方负责事务收口。"""
    current = (
        await db.scalars(select(KeyRecord).where(KeyRecord.user_id == user.id, KeyRecord.is_current.is_(True)))
    ).first()
    if current is not None:
        current.is_current = False
    profile.ov_user_key_encrypted = encrypt_secret(plain_key)
    profile.key_synced_at = datetime.now(UTC)
    db.add(
        KeyRecord(
            tenant_id=profile.tenant_id,
            user_id=user.id,
            ov_user_id=profile.ov_user_id,
            key_kind="admin" if profile.ov_role == "admin" else "user",
            key_hint=plain_key[:8],
            seed_used=seed_used,
            is_current=True,
            issued_by=issued_by,
        )
    )
    await db.flush()


async def _compensate_local_failure(
    db: AsyncSession,
    auth: AuthSchema,
    *,
    action: str,
    username: str,
    tenant_account: str | None,
    ip: str | None,
) -> None:
    """OV 成功后本地写失败的统一补偿：回滚半成品、独立短会话落 fail 审计（DEC-058 §10.1）。"""
    logger.error("OV 用户已创建但本地记录失败 username={} action={}", username, action)
    await db.rollback()
    from app.core.database import async_db_session

    async with async_db_session() as audit_db:
        await record_audit(
            audit_db,
            action,
            actor=auth,
            target_type="dashboard_user",
            target_id=username,
            detail={"tenant": tenant_account, "username": username, "stage": "local_write_failed"},
            ip=ip,
        )
        await audit_db.commit()
    raise CustomException(msg=_LOCAL_USER_WRITE_FAILED_MSG, code=RET.INTERNAL_SERVER_ERROR.code)


async def create_user(
    db: AsyncSession,
    admin_api,
    auth: AuthSchema,
    payload: OVUserCreateRequest,
    *,
    ip: str | None,
) -> TargetUser:
    """建用户：查重 → 分叉（无团队落未开通本地账号 / 有团队先 OV 注册后落本地）→ 签发 → 审计。

    - 禁止与 ``.env`` 超管同名；登录名全局唯一；同团队 ``ov_user_id`` 唯一（都在触达 OV 前 409）；
    - ``team_admin`` 强制本团队且只能建 ``role="user"``；
    - 先 OV 后本地：OV 失败零写入（``OpenVikingError`` 透传）；注册成功即落半成品
      （停用 + must_change_password=True），签发完成激活并审计；
    - 有团队路径本地写失败时走统一补偿（回滚 + fail 审计 + 500）。
    """
    _ensure_create_username_not_env_admin(payload.username)
    if (await db.scalars(select(UserModel).where(UserModel.username == payload.username))).first() is not None:
        raise CustomException(msg="登录名已存在", code=RET.CONFLICT.code)
    weakness = PwdUtil.check_password_strength(payload.password)
    if weakness is not None:
        raise CustomException(msg=weakness, code=RET.BAD_REQUEST.code)

    actor_role = dashboard_role_of(auth.user.is_superuser, auth.ov_role)
    if actor_role == "team_admin":
        if payload.role != "user":
            raise CustomException(msg="团队管理员只能开通普通成员", code=RET.FORBIDDEN.code)
        tenant_id = auth.ov_tenant_id
    else:
        if payload.role == "team_admin" and not payload.tenant_id:
            raise CustomException(msg="未选择团队时角色只能为普通用户", code=RET.BAD_REQUEST.code)
        if not payload.tenant_id:
            # 无团队：落可登录的未开通本地账号，不触 OV；显式传入的 ov_user_id/seed 被忽略（开通时再定）
            return await _create_local_unprovisioned(db, auth, payload, ip=ip)
        tenant_id = payload.tenant_id

    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise CustomException(msg="团队不存在", code=RET.NOT_FOUND.code)
    ov_user_id = payload.ov_user_id or payload.username
    if (
        await db.scalars(
            select(OVUserProfile).where(OVUserProfile.tenant_id == tenant_id, OVUserProfile.ov_user_id == ov_user_id)
        )
    ).first() is not None:
        raise CustomException(msg="团队内 ov_user_id 已存在", code=RET.CONFLICT.code)

    ov_role = OV_ROLE_BY_DASHBOARD[payload.role]
    # 先 OV 注册；OpenVikingError 交全局处理器透传，本地零写入
    register_resp = await admin_api.register_user(tenant.ov_account_id, ov_user_id, role=ov_role, seed=payload.seed)

    try:
        # 注册成功即落本地映射，保证 OV 用户可被追踪；签发完成前不激活
        user = UserModel(
            username=payload.username,
            password=await PwdUtil.ahash_password(payload.password),
            name=payload.username,
            is_superuser=False,
            status=1,
        )
        db.add(user)
        await db.flush()
        profile = OVUserProfile(
            user_id=user.id,
            tenant_id=tenant.id,
            ov_user_id=ov_user_id,
            ov_role=ov_role,
            must_change_password=True,
        )
        db.add(profile)
        await db.flush()
        new_key = await _issue_initial_key(
            db, admin_api, auth, user, profile,
            register_resp=register_resp, tenant=tenant, ov_user_id=ov_user_id,
            seed=payload.seed, ip=ip,
        )
        await _store_fresh_key(db, user, profile, new_key, seed_used=payload.seed is not None, issued_by=auth.user.id)
        user.status = 0  # 签发完成即激活
        await sync_fa_roles(db, user.id, payload.role)
        await db.flush()
    except CustomException:
        raise  # key 签发失败已先提交半成品与 fail 审计（_provision_failed），原样透传
    except Exception:  # noqa: BLE001 - OV 成功后的任一本地写失败统一走补偿语义
        await _compensate_local_failure(
            db, auth, action="user.create.fail", username=payload.username, tenant_account=tenant.ov_account_id, ip=ip
        )

    await record_audit(
        db,
        "user.create",
        actor=auth,
        target_type="dashboard_user",
        target_id=str(user.id),
        detail={
            "tenant": tenant.ov_account_id,
            "ov_user_id": ov_user_id,
            "role": payload.role,
            "seed_used": payload.seed is not None,
        },
        ip=ip,
    )
    return TargetUser(user=user, profile=profile, role=payload.role)


async def _create_local_unprovisioned(
    db: AsyncSession,
    auth: AuthSchema,
    payload: OVUserCreateRequest,
    *,
    ip: str | None,
) -> TargetUser:
    """无团队路径：落可登录但未开通 OV 的本地账号（两段式开通的前半段），不触 OV。"""
    user = UserModel(
        username=payload.username,
        password=await PwdUtil.ahash_password(payload.password),
        name=payload.username,
        is_superuser=False,
        status=0,
    )
    db.add(user)
    await db.flush()
    profile = OVUserProfile(user_id=user.id, must_change_password=True)  # tenant/ov 字段全空的档案行
    db.add(profile)
    await sync_fa_roles(db, user.id, "user")
    await db.flush()
    await record_audit(
        db,
        "user.create",
        actor=auth,
        target_type="dashboard_user",
        target_id=str(user.id),
        detail={"unprovisioned": True, "role": "user"},
        ip=ip,
    )
    return TargetUser(user=user, profile=profile, role="user")


async def provision_user(
    db: AsyncSession,
    admin_api,
    auth: AuthSchema,
    target: TargetUser,
    payload: OVUserProvisionRequest,
    *,
    ip: str | None,
) -> TargetUser:
    """两段式开通（非 LDAP 专属）：为无团队 / 无 OV 身份的用户补全归属并注册 OV、签发 key。

    仅平台 admin 可操作；复用 create_user 的 OV 先行顺序——注册失败零写入；注册成功即落
    半成品（停用且无密文，保留 OV 归属），签发失败先 commit 半成品与 fail 审计再抛 502，
    事后经 regenerate-key 复活补救；签发成功则激活并审计 user.provision。
    """
    _ensure_target_not_env_admin(target.user.username)
    actor_role = dashboard_role_of(auth.user.is_superuser, auth.ov_role)
    if actor_role != "admin":
        raise CustomException(msg="仅平台管理员可执行开通操作", code=RET.FORBIDDEN.code)
    if target.profile is not None and target.profile.tenant_id is not None:
        raise CustomException(msg=_ALREADY_PROVISIONED_MSG, code=RET.CONFLICT.code)
    tenant = await db.get(Tenant, payload.tenant_id)
    if tenant is None:
        raise CustomException(msg="团队不存在", code=RET.NOT_FOUND.code)
    ov_user_id = payload.ov_user_id or target.user.username
    if (
        await db.scalars(
            select(OVUserProfile).where(OVUserProfile.tenant_id == tenant.id, OVUserProfile.ov_user_id == ov_user_id)
        )
    ).first() is not None:
        raise CustomException(msg="团队内 ov_user_id 已存在", code=RET.CONFLICT.code)

    ov_role = OV_ROLE_BY_DASHBOARD[payload.role]
    # OV 先行：注册失败透传 OpenVikingError，本地零写入
    register_resp = await admin_api.register_user(tenant.ov_account_id, ov_user_id, role=ov_role, seed=payload.seed)

    try:
        profile = target.profile if target.profile is not None else OVUserProfile(user_id=target.user.id)
        profile.tenant_id = tenant.id
        profile.ov_role = ov_role
        profile.ov_user_id = ov_user_id
        if target.profile is None:
            db.add(profile)
        # 本地预建用户保留创建时的首登改密语义（D6：无 LDAP JIT 置 False 分支）
        target.user.status = 1  # 签发完成前不激活
        await db.flush()
        new_key = await _issue_initial_key(
            db, admin_api, auth, target.user, profile,
            register_resp=register_resp, tenant=tenant, ov_user_id=ov_user_id,
            seed=payload.seed, ip=ip,
        )
        await _store_fresh_key(
            db, target.user, profile, new_key, seed_used=payload.seed is not None, issued_by=auth.user.id
        )
        target.user.status = 0  # 签发完成即恢复启用：半成品仅存在于签发失败的窗口期
        await sync_fa_roles(db, target.user.id, payload.role)
        await db.flush()
    except CustomException:
        raise
    except Exception:  # noqa: BLE001 - OV 成功后的任一本地写失败统一走补偿语义
        await _compensate_local_failure(
            db, auth, action="user.provision.fail", username=target.user.username, tenant_account=tenant.ov_account_id, ip=ip
        )

    await record_audit(
        db,
        "user.provision",
        actor=auth,
        target_type="dashboard_user",
        target_id=str(target.user.id),
        detail={
            "tenant": tenant.ov_account_id,
            "ov_user_id": ov_user_id,
            "role": payload.role,
            "seed_used": payload.seed is not None,
        },
        ip=ip,
    )
    return TargetUser(user=target.user, profile=profile, role=payload.role)


async def set_role(
    db: AsyncSession,
    admin_api,
    auth: AuthSchema,
    target: TargetUser,
    new_role: str,
    *,
    ip: str | None,
) -> None:
    """角色变更：先 OV 后本地（OV 失败本地不变），对齐 ``sys_user_roles`` 的 OV 托管角色。"""
    _ensure_target_not_env_admin(target.user.username)
    if auth.user.id == target.user.id:
        raise CustomException(msg="不能对自己执行角色变更", code=RET.BAD_REQUEST.code)
    # 未开通用户（无团队 / 无 OV 身份）须先开通；平台管理员没有 OV 角色
    if target.profile is None or target.profile.tenant_id is None or not target.profile.ov_user_id:
        if target.role != "admin":
            raise CustomException(msg=_PROVISION_NOT_OPEN_MSG, code=RET.CONFLICT.code)
        raise CustomException(msg="平台管理员没有 OpenViking 角色", code=RET.BAD_REQUEST.code)
    if target.role == new_role:
        raise CustomException(msg="角色未变更", code=RET.BAD_REQUEST.code)
    if target.role == "team_admin" and new_role == "user":
        if await _count_team_admins(db, target.profile.tenant_id) <= 1:
            raise CustomException(msg="团队最后一个团队管理员不可降级", code=RET.CONFLICT.code)
    tenant = await db.get(Tenant, target.profile.tenant_id)
    # 先 OV，失败由全局处理器透传、本地不变
    await admin_api.set_role(tenant.ov_account_id, target.profile.ov_user_id, OV_ROLE_BY_DASHBOARD[new_role])
    target.profile.ov_role = OV_ROLE_BY_DASHBOARD[new_role]
    await sync_fa_roles(db, target.user.id, new_role)
    await db.flush()
    await record_audit(
        db,
        "user.role.change",
        actor=auth,
        target_type="dashboard_user",
        target_id=str(target.user.id),
        detail={"role": new_role},
        ip=ip,
    )


async def reset_password(
    db: AsyncSession,
    admin_api,
    auth: AuthSchema,
    target: TargetUser,
    *,
    payload: OVUserResetPasswordRequest,
    ip: str | None,
) -> None:
    """重置口令：新口令走 FA 强度规则；可选联动重签；重置后 ``must_change_password=True``。"""
    _ensure_target_not_env_admin(target.user.username)
    weakness = PwdUtil.check_password_strength(payload.new_password)
    if weakness is not None:
        raise CustomException(msg=weakness, code=RET.BAD_REQUEST.code)
    if payload.regenerate_key:
        if target.profile is None or target.profile.tenant_id is None or not target.profile.ov_user_id:
            raise CustomException(msg="该账号没有 OpenViking key，无法联动重签", code=RET.BAD_REQUEST.code)
        await rotate_user_key(db, admin_api, auth, target, seed=payload.seed, ip=ip)
    target.user.password = await PwdUtil.ahash_password(payload.new_password)
    if target.profile is not None:
        target.profile.must_change_password = True
    await db.flush()
    await record_audit(
        db,
        "user.password.reset",
        actor=auth,
        target_type="dashboard_user",
        target_id=str(target.user.id),
        detail={"regenerate_key": payload.regenerate_key},
        ip=ip,
    )


async def set_enabled(
    db: AsyncSession,
    auth: AuthSchema,
    target: TargetUser,
    active: bool,
    *,
    redis: Redis,
    ip: str | None,
) -> None:
    """启停：同步写 ``sys_user.status``（启用 0 / 停用 1）；停用踢出该用户在线会话。"""
    _ensure_target_not_env_admin(target.user.username)
    if auth.user.id == target.user.id:
        raise CustomException(msg="不能对自己执行该操作", code=RET.BAD_REQUEST.code)
    if not active and target.user.is_superuser:
        if await _last_active_platform_admin(db, exclude_id=target.user.id):
            raise CustomException(msg="最后一个平台管理员不可禁用", code=RET.CONFLICT.code)
    target.user.status = 0 if active else 1
    await db.flush()
    if not active:
        kicked = await kick_user_sessions(redis, target.user.id)
        logger.info("停用用户并踢出会话 user_id={} kicked={}", target.user.id, kicked)
    await record_audit(
        db,
        "user.enable" if active else "user.disable",
        actor=auth,
        target_type="dashboard_user",
        target_id=str(target.user.id),
        ip=ip,
    )


async def rotate_user_key(
    db: AsyncSession,
    admin_api,
    auth: AuthSchema,
    target: TargetUser,
    *,
    seed: str | None,
    ip: str | None,
    action: str = "user.key.regenerate",
) -> str:
    """重签 key：OV 成功后覆盖密文、翻转 record（部分唯一索引保证单人一条 current）。

    仅激活「已注册但从未取到 key」的半成品（停用且 key 密文为空）；正常停用的账号重签
    不改变启用位——密钥卫生操作不得复活被停用的账号（USER-5）。返回新明文（仅服务内部使用，
    绝不出现在响应里）。
    """
    _ensure_target_not_env_admin(target.user.username)
    if target.profile is None or target.profile.tenant_id is None or not target.profile.ov_user_id:
        raise CustomException(msg="该账号没有 OpenViking 身份", code=RET.CONFLICT.code)
    tenant = await db.get(Tenant, target.profile.tenant_id)
    resp = await admin_api.regenerate_key(tenant.ov_account_id, target.profile.ov_user_id, seed=seed)
    new_key = extract_user_key(resp)  # OpenVikingError 直接透传，本地不动
    if not new_key:
        raise OpenVikingError(
            502,
            "OpenViking 响应中未找到 key 字段",
            f"/api/v1/admin/accounts/{tenant.ov_account_id}/users/{target.profile.ov_user_id}/key",
        )
    # 判定必须先于 _store_fresh_key：该调用会把新密文写到同一属性上
    if not target.profile.ov_user_key_encrypted:
        target.user.status = 0  # 补救半成品；正常停用账号重签不改变启用位（USER-5）
    await _store_fresh_key(
        db, target.user, target.profile, new_key, seed_used=seed is not None, issued_by=auth.user.id if auth else None
    )
    await db.flush()
    await record_audit(
        db,
        action,
        actor=auth,
        target_type="dashboard_user",
        target_id=str(target.user.id),
        detail={"seed_used": seed is not None},
        ip=ip,
    )
    return new_key


async def delete_user(
    db: AsyncSession,
    admin_api,
    auth: AuthSchema,
    target: TargetUser,
    *,
    redis: Redis,
    ip: str | None,
) -> None:
    """销户：物理删除 ``ov_user_profile``、``key_records``、``sys_user`` 行与 ``sys_user_roles``（DEC-034）。

    - ``audit_logs.actor_user_id`` 按外键置空（操作者姓名保留）；
    - 先 OV 后本地：OV 拒绝时 fail 审计先 commit 再透传，本地不变；
    - 守卫顺序与现网一致：``.env`` 超管 403 → 自删 400 → 平台管理员 403（末位活跃保护 409）
      → 账户初始管理员 409 → 团队最后一个 ``team_admin`` 409。
    """
    _ensure_target_not_env_admin(target.user.username)
    if auth.user.id == target.user.id:
        raise CustomException(msg="不能删除自己", code=RET.BAD_REQUEST.code)
    ov_user_id = target.profile.ov_user_id if target.profile else None
    if not ov_user_id:
        # 本地无 OV 身份（未开通 / 平台管理员）：跳过 OV 删除与团队相关守卫
        if target.user.is_superuser and (target.profile is None or target.profile.tenant_id is None):
            if target.user.status == 0 and await _last_active_platform_admin(db, exclude_id=target.user.id):
                raise CustomException(msg="最后一个平台管理员不可删除", code=RET.CONFLICT.code)
            raise CustomException(msg="平台管理员账号不支持销户", code=RET.FORBIDDEN.code)
        await record_audit(
            db,
            "user.delete",
            actor=auth,
            target_type="dashboard_user",
            target_id=str(target.user.id),
            detail={"username": target.user.username},
            ip=ip,
        )
        await kick_user_sessions(redis, target.user.id)
        await db.delete(target.user)
        await db.flush()
        return
    if target.profile.tenant_id is None:
        raise CustomException(msg="平台管理员账号不支持销户", code=RET.FORBIDDEN.code)
    tenant = await db.get(Tenant, target.profile.tenant_id)
    if ov_user_id == tenant.admin_user_id:
        raise CustomException(msg="账户初始管理员不可删除", code=RET.CONFLICT.code)
    if target.role == "team_admin" and await _count_team_admins(db, target.profile.tenant_id) <= 1:
        raise CustomException(msg="团队最后一个团队管理员不可删除", code=RET.CONFLICT.code)
    try:
        await admin_api.delete_user(tenant.ov_account_id, ov_user_id)
    except OpenVikingError:
        await record_audit(
            db,
            "user.delete.fail",
            actor=auth,
            target_type="dashboard_user",
            target_id=str(target.user.id),
            detail={"tenant": tenant.ov_account_id, "ov_user_id": ov_user_id},
            ip=ip,
        )
        # 失败审计要真正落库留存；请求事务会随异常回滚，这里先提交再透传。
        # 前提（与 M5 delete_tenant 同款锁定）：OV 调用前本事务无任何挂起写（各守卫均只读）。
        await db.commit()
        raise
    await record_audit(
        db,
        "user.delete",
        actor=auth,
        target_type="dashboard_user",
        target_id=str(target.user.id),
        detail={"tenant": tenant.ov_account_id, "ov_user_id": ov_user_id, "username": target.user.username},
        ip=ip,
    )
    await kick_user_sessions(redis, target.user.id)
    await db.delete(target.user)
    await db.flush()


async def sync_user(db: AsyncSession, admin_api, auth: AuthSchema, target: TargetUser) -> OVUserSyncReport:
    """只读核对 OV 侧用户存在性与角色一致性；无 OV 身份 409。"""
    _ensure_target_not_env_admin(target.user.username)
    if target.profile is None or target.profile.tenant_id is None or not target.profile.ov_user_id:
        raise CustomException(msg="该账号没有 OpenViking 身份", code=RET.CONFLICT.code)
    tenant = await db.get(Tenant, target.profile.tenant_id)
    payload = await admin_api.list_users(tenant.ov_account_id)
    remote: dict[str, str | None] = {}
    for entry in extract_users_list(payload):
        uid = extract_remote_user_id(entry)
        if uid:
            remote[uid] = extract_remote_role(entry)
    ov_role = remote.get(target.profile.ov_user_id)
    return OVUserSyncReport(
        account_id=tenant.ov_account_id,
        ov_user_id=target.profile.ov_user_id,
        ov_exists=target.profile.ov_user_id in remote,
        local_ov_role=target.profile.ov_role,
        ov_role=ov_role,
        consistent=ov_role is not None and ov_role == target.profile.ov_role,
    )
