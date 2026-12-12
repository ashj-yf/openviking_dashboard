"""我的凭证服务：组装打码视图、显式揭露（审计）、自助重签。

行为逐条对照现网 ``app/services/credential_service.py``（本域是全项目明文纪律最锋利的地方）：

- ``mask_key`` 打码规则逐字移植（<=8 全打码；其余留前 4 后 4，星号上限 12）；
- 「未绑 OV 身份」409 走 M6 统一口径的三连判与文案「该账号没有 OpenViking 身份」；
  「未托管」409 沿用现网文案「凭证尚未托管，请先重签 key」；
- reveal / copy 显式写 ``key.view`` / ``key.copy`` 语义审计（detail 不含任何 key 材料），
  审计不自动提交、随请求事务收口（DEC-058 ④）；
- regenerate 复用 M6 的 :func:`module_ov_user.service.rotate_user_key`（``action="key.regenerate"``，
  现网动作名），取其返回的新明文进响应；
- 明文 key 绝不进日志、审计、异常消息与 URL；C4 加解密复用 ``app.core.ov_crypto``（M5/M6 桥接）。
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.config.setting import settings
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.ov_crypto import decrypt_secret
from app.modules.system.user.model import UserModel
from app.plugin.module_ov_audit.service import record_audit
from app.plugin.module_ov_credential.schema import OVCredentialView, OVRevealedKey
from app.plugin.module_ov_tenant.model import Tenant
from app.plugin.module_ov_user.model import KeyRecord, OVUserProfile
from app.plugin.module_ov_user.roles import dashboard_role_of
from app.plugin.module_ov_user.service import TargetUser, get_profile, rotate_user_key

_NO_OV_IDENTITY_MSG = "该账号没有 OpenViking 身份"
_KEY_NOT_PROVISIONED_MSG = "凭证尚未托管，请先重签 key"


def mask_key(key: str) -> str:
    """打码规则（现网逐字移植）：<=8 位全打码；其余留前 4 后 4，星号数上限 12。"""
    if len(key) <= 8:
        return "*" * len(key)
    stars = min(12, len(key) - 8)
    return f"{key[:4]}{'*' * stars}{key[-4:]}"


async def _bound_identity(db: AsyncSession, profile: OVUserProfile | None) -> Tenant:
    """三连判（M6 统一口径）+ 团队行存在性；未绑一律 409，返回团队行供 account_id。"""
    if profile is None or profile.tenant_id is None or not profile.ov_user_id:
        raise CustomException(msg=_NO_OV_IDENTITY_MSG, code=RET.CONFLICT.code)
    tenant = await db.get(Tenant, profile.tenant_id)
    if tenant is None:
        raise CustomException(msg=_NO_OV_IDENTITY_MSG, code=RET.CONFLICT.code)
    return tenant


async def _current_key_record(db: AsyncSession, user_id: int) -> KeyRecord | None:
    return (
        await db.scalars(select(KeyRecord).where(KeyRecord.user_id == user_id, KeyRecord.is_current.is_(True)))
    ).first()


async def build_view(db: AsyncSession, auth: AuthSchema) -> OVCredentialView:
    """组装打码视图：C4 解密后打码，响应只含 ``key_masked`` / ``key_hint``，永不含明文。"""
    profile = await get_profile(db, auth.user.id)
    tenant = await _bound_identity(db, profile)
    record = await _current_key_record(db, auth.user.id)
    has_key = bool(profile.ov_user_key_encrypted)
    masked = mask_key(decrypt_secret(profile.ov_user_key_encrypted)) if has_key else None
    return OVCredentialView(
        endpoint=settings.OPENVIKING_BASE_URL,
        account_id=tenant.ov_account_id,
        ov_user_id=profile.ov_user_id,
        has_key=has_key,
        key_masked=masked,
        key_hint=record.key_hint if record else None,
        seed_used=record.seed_used if record else False,
        key_synced_at=profile.key_synced_at,
    )


async def get_view(db: AsyncSession, auth: AuthSchema) -> OVCredentialView:
    """打码读取（#26）：GET 不触发操作日志，明文不出响应。"""
    return await build_view(db, auth)


async def expose(db: AsyncSession, auth: AuthSchema, action: str, *, ip: str | None) -> OVRevealedKey:
    """显式揭露 / 复制（#27 / #28）：审计 ``key.view`` / ``key.copy`` 后返回明文。

    守卫顺序与现网一致：未绑 OV 身份 409 → 未托管 409；审计在返回前写入同一请求事务
    （不自动提交），detail 为空——任何 key 材料都不进审计。
    """
    profile = await get_profile(db, auth.user.id)
    await _bound_identity(db, profile)
    if not profile.ov_user_key_encrypted:
        raise CustomException(msg=_KEY_NOT_PROVISIONED_MSG, code=RET.CONFLICT.code)
    view = await build_view(db, auth)
    plain = decrypt_secret(profile.ov_user_key_encrypted)
    await record_audit(db, action, actor=auth, target_type="dashboard_user", target_id=str(auth.user.id), ip=ip)
    return OVRevealedKey(**view.model_dump(), key=plain)


async def regenerate_self(
    db: AsyncSession, admin_api, auth: AuthSchema, seed: str | None, *, ip: str | None
) -> OVRevealedKey:
    """自助重签（#29）：复用 M6 :func:`rotate_user_key`（动作名 ``key.regenerate``），新明文进响应。

    未绑 OV 身份 409 与 ``.env`` 超管 403 守卫均在 :func:`rotate_user_key` 内（现网同序）；
    OV 失败透传、本地不动。调用方（本域控制器）绑定 ``NoResponseBodyOperationLogRoute``。
    """
    user = await db.get(UserModel, auth.user.id)
    if user is None:  # 认证链路刚校验过存在性；防御分支
        raise CustomException(msg="用户不存在", code=RET.NOT_FOUND.code)
    profile = await get_profile(db, user.id)
    target = TargetUser(
        user=user,
        profile=profile,
        role=dashboard_role_of(user.is_superuser, profile.ov_role if profile else None),
    )
    plain = await rotate_user_key(db, admin_api, auth, target, seed=seed, ip=ip, action="key.regenerate")
    view = await build_view(db, auth)
    return OVRevealedKey(**view.model_dump(), key=plain)
