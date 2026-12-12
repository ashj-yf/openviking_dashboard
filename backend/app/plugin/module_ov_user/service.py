"""OV 用户域服务（M6.2 ``/me`` 与改密；M6.3 用户管理 10 操作在此扩展）。

行为逐条对照现网 ``app/services/user_service.py`` 与 ``app/services/auth_service.py::change_password``：

- 本体从 ``dashboard_users`` 变为 ``sys_user`` + ``ov_user_profile``，看板三角色按
  :func:`roles.dashboard_role_of` 派生（不落列）；
- 会话模型从「服务内多次 commit」变为「请求事务」（``db_getter``）：本模块不 commit，
  两类例外——OV 成功后本地写失败的补偿语义（先回滚再用独立短会话落 fail 审计），以及
  「异常路径也要留审计」的先 commit 再 raise（OV 拒绝销户、key 签发失败落半成品）；
- 明文口令与明文 key 绝不出现在日志、审计与任何响应里。
"""

from datetime import UTC, datetime

from redis.asyncio.client import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.core.ov_crypto import encrypt_secret
from app.core.ov_identity import assert_not_env_admin
from app.modules.monitor.online.service import OnlineService
from app.modules.system.user.model import UserModel
from app.plugin.module_ov_audit.service import record_audit
from app.plugin.module_ov_user.model import KeyRecord, OVUserProfile
from app.plugin.module_ov_user.roles import dashboard_role_of
from app.utils.password_util import PwdUtil

#: ``.env`` 超管在界面改密被拒的文案（沿用现网）
ENV_ADMIN_CHANGE_PASSWORD_MSG = "超管账号密码仅可通过 .env 配置修改，重启服务后生效"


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


async def me(db: AsyncSession, auth: AuthSchema):
    """当前登录用户信息（DEC-054：对任何已登录用户都给出 200 数据；无档案行各字段取空值）。"""
    from app.plugin.module_ov_tenant.model import Tenant
    from app.plugin.module_ov_user.schema import OVMeOutSchema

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
