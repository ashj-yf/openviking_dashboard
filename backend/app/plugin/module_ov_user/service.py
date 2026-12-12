"""OV 用户域服务（M5 先交付初始团队管理员创建；M6 在此扩展用户 CRUD / 改密 / 角色等）。"""

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ov_crypto import encrypt_secret
from app.modules.system.user.model import UserModel
from app.plugin.module_ov_user.model import KeyRecord, OVUserProfile
from app.utils.password_util import PwdUtil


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
