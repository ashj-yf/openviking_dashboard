"""``.env`` 权威超管的启动同步（DEC-025）。

看板的超管账密以 ``.env`` 的 ``FIRST_ADMIN_USERNAME`` / ``FIRST_ADMIN_PASSWORD`` 为权威来源：启动时按它创建或刷新
``sys_user`` 里的对应账号（界面不可改，见 ``app.core.ov_identity.assert_not_env_admin``）。生产环境另外停用
FA 种子里使用公开口令的 ``super`` / ``admin`` / ``user``（超管本人除外），并把其口令换成不可猜测的随机值。
"""

import asyncio
import secrets

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import EnvironmentEnum
from app.config.setting import settings
from app.core.database import async_db_session
from app.core.logger import logger
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.utils.password_util import PwdUtil

#: 种子数据（``backend/sql/sys_user.json``）里使用公开口令的账号，生产环境启动时停用
SEED_USERNAMES: tuple[str, ...] = ("super", "admin", "user")
#: 种子中的超级管理员角色编码
SUPER_ADMIN_ROLE_CODE = "SUPER_ADMIN"


async def sync_env_admin() -> None:
    """按 ``.env`` 同步超管账号，重复执行结果幂等。

    - ``FIRST_ADMIN_USERNAME`` / ``FIRST_ADMIN_PASSWORD`` 成对配置时：按用户名查 ``sys_user``，不存在则创建，
      存在则刷新，并保证它是启用、未删除、拥有超级管理员角色的超管；
    - 未成对配置时什么都不做（生产环境必须配置这一对，由启动配置校验负责）；
    - 生产环境另外停用其余种子账号并替换其口令。

    日志只记用户名，不记口令或其哈希。
    """
    username = settings.FIRST_ADMIN_USERNAME.strip()
    password = settings.FIRST_ADMIN_PASSWORD
    if not username or not password.strip():
        logger.info(".env 未配置超管账号（FIRST_ADMIN_USERNAME / FIRST_ADMIN_PASSWORD），跳过同步")
        return

    # PBKDF2 派生是纯 CPU 计算（默认 60 万次迭代），放到线程池里做，避免占住事件循环
    password_hash = await asyncio.to_thread(PwdUtil.hash_password, password)
    async with async_db_session() as db, db.begin():
        user = await _upsert_env_admin(db, username, password_hash)
        await ensure_env_admin_profile(db, user.id)

    if settings.ENVIRONMENT == EnvironmentEnum.PROD:
        await _neutralize_seed_accounts(username)


async def _upsert_env_admin(db: AsyncSession, username: str, password_hash: str) -> UserModel:
    """创建或刷新超管账号，并保证它拥有种子中的超级管理员角色。"""
    # 不按 is_deleted 过滤：username 全局唯一，已软删除的同名账号要被恢复，而不是再建一个撞唯一约束
    user = (await db.execute(select(UserModel).where(UserModel.username == username))).scalars().first()
    if user is None:
        user = UserModel(
            username=username,
            password=password_hash,
            name=username,
            is_superuser=True,
            status=0,
            description=".env 配置的超管账号（账密以配置文件为准，界面不可修改）",
        )
        db.add(user)
        await db.flush()
        logger.info("已按 .env 配置创建超管账号 {}", username)
    else:
        user.password = password_hash
        user.is_superuser = True
        user.status = 0
        user.is_deleted = False
        logger.info("已按 .env 配置刷新超管账号 {}", username)

    await _grant_super_admin_role(db, user)
    return user


async def _grant_super_admin_role(db: AsyncSession, user: UserModel) -> None:
    """让账号拥有种子中的超级管理员角色（已有则不重复加；账号原有的其他角色保留）。"""
    role_id = (
        (await db.execute(select(RoleModel.id).where(RoleModel.code == SUPER_ADMIN_ROLE_CODE, RoleModel.is_deleted == False)))  # noqa: E712
        .scalars()
        .first()
    )
    if role_id is None:
        logger.warning("未找到超级管理员角色 {}，超管账号 {} 仅凭 is_superuser 生效", SUPER_ADMIN_ROLE_CODE, user.username)
        return
    linked = (
        (await db.execute(select(UserRolesModel.user_id).where(UserRolesModel.user_id == user.id, UserRolesModel.role_id == role_id)))
        .scalars()
        .first()
    )
    if linked is None:
        db.add(UserRolesModel(user_id=user.id, role_id=role_id))


async def _neutralize_seed_accounts(env_admin_username: str) -> None:
    """生产环境：停用其余种子账号，并把公开口令换成不可猜测的随机值。

    只针对三个种子用户名，不碰之后创建的账号；超管本人（恰好是种子用户名时）除外。
    """
    # 先在事务外算好哈希，不把纯 CPU 计算带进打开的事务
    random_hashes = [await asyncio.to_thread(PwdUtil.hash_password, secrets.token_urlsafe(48)) for _ in SEED_USERNAMES]
    async with async_db_session() as db, db.begin():
        users = (
            (
                await db.execute(
                    select(UserModel).where(UserModel.username.in_(SEED_USERNAMES), UserModel.username != env_admin_username)
                )
            )
            .scalars()
            .all()
        )
        for index, user in enumerate(users):
            user.status = 1
            user.password = random_hashes[index]
        if users:
            logger.info("生产环境：已停用种子账号 {}", ", ".join(user.username for user in users))


async def ensure_env_admin_profile(db: AsyncSession, user_id: int) -> bool:
    """为 ``.env`` 超管准备 OV 身份档案（``ov_user_profile`` 行，M5 实现）。

    档案行没有团队与 OV 身份（``tenant_id`` / ``ov_role`` / ``ov_user_id`` 均为空）、
    ``must_change_password=False``（超管账密以配置文件为权威来源，不走初始改密门禁）。
    已有档案时幂等跳过。返回 ``True`` 表示本次新建了档案。
    它在 ``sync_env_admin`` 的同步流程末尾被调用，拿到的是超管的 ``user_id``。
    """
    from app.plugin.module_ov_user.model import OVUserProfile  # 延迟导入：插件模型按需加载

    existing = (
        (await db.execute(select(OVUserProfile.user_id).where(OVUserProfile.user_id == user_id))).scalars().first()
    )
    if existing is not None:
        return False
    db.add(OVUserProfile(user_id=user_id, must_change_password=False))
    return True


async def sync_ov_rbac_on_startup() -> None:
    """启动对账 OV 三角色权限矩阵与菜单行（M9 / DEC-037），在启动序列里跟在 ``sync_env_admin`` 之后。

    FA 的种子只在空表导入一次，已有库不会拿到 19 个 ``ov:*`` 权限点与两个 OV 角色——
    所以每次启动都要对账一次：只补不删、只修结构字段（DEC-037），管理员在界面上的调整
    不会被覆盖。汇总日志由 :func:`app.plugin.ov_rbac.sync_ov_rbac` 打一行。
    """
    from app.plugin.ov_rbac import sync_ov_rbac  # 延迟导入：插件按需加载

    async with async_db_session() as db, db.begin():
        await sync_ov_rbac(db)
