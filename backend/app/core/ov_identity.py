"""OV 身份桥接：core 层读取 OpenViking 侧身份、团队隔离辅助与 ``.env`` 超管判定（DEC-011 / DEC-025 / DEC-027）。

本模块不 import 任何插件模型：``ov_user_profile`` 表由 OV 用户插件定义，这里只依赖「表名 + 列名」两个字符串约定，
在调用时经 ``MappedBase.metadata`` 取表对象（core 导入期插件模型未必已加载）。
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.config.setting import settings
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException

#: OV 用户档案表的表名（由插件定义，这里只按名字取）
OV_USER_PROFILE_TABLE = "ov_user_profile"
TENANT_FORBIDDEN_MSG = "权限不足：不能访问其他团队的数据"
NO_TENANT_MSG = "权限不足：当前账号未绑定团队"


@dataclass(frozen=True)
class OVIdentity:
    """看板用户在 OpenViking 侧的身份（``ov_user_profile`` 一行）。"""

    user_id: int
    tenant_id: int | None
    #: OV 侧角色（admin / user，沿用现网 ``dashboard_users.ov_role`` 的含义），不是看板的三角色；
    #: 看板里的「平台管理员」对应 ``auth.user.is_superuser``
    ov_role: str | None
    ov_user_id: str | None
    must_change_password: bool


async def load_ov_identity(db: AsyncSession, user_id: int) -> OVIdentity | None:
    """读取用户的 OV 身份。

    表尚不存在（插件未装）或没有对应行时返回 ``None``：该用户按普通 FA 用户使用（DEC-054）。
    """
    table = MappedBase.metadata.tables.get(OV_USER_PROFILE_TABLE)
    if table is None:
        return None
    row = (
        await db.execute(
            select(
                table.c.user_id,
                table.c.tenant_id,
                table.c.ov_role,
                table.c.ov_user_id,
                table.c.must_change_password,
            ).where(table.c.user_id == user_id)
        )
    ).first()
    if row is None:
        return None
    return OVIdentity(
        user_id=int(row.user_id),
        tenant_id=row.tenant_id,
        ov_role=row.ov_role,
        ov_user_id=row.ov_user_id,
        must_change_password=bool(row.must_change_password),
    )


def is_env_admin(username: str | None) -> bool:
    """该用户名是否为 ``.env`` 配置的超管账号（其账密以配置文件为权威来源，UI 不可修改）。"""
    configured = settings.FIRST_ADMIN_USERNAME.strip()
    return bool(configured) and username is not None and username == configured


def tenant_scope(auth: AuthSchema) -> int | None:
    """团队隔离的取值口径（DEC-011）：返回 ``None`` 表示不过滤，否则只能取本团队的数据。

    平台管理员（``auth.user.is_superuser``）不受团队限制；其余用户返回自己的 ``ov_tenant_id``；
    没有团队的非超管用户无权访问团队数据，抛 403。
    """
    if auth.user.is_superuser:
        return None
    if auth.ov_tenant_id is None:
        raise CustomException(msg=NO_TENANT_MSG, code=RET.FORBIDDEN.code)
    return auth.ov_tenant_id


def assert_tenant_access(auth: AuthSchema, tenant_id: int | None) -> None:
    """断言当前用户可以操作指定团队的数据，否则抛 403。

    ``tenant_id`` 为 ``None``（不带团队的资源）对非超管同样拒绝：不能把「没有团队」当成「不过滤」放行。
    """
    if auth.user.is_superuser:
        return
    if tenant_id is None or tenant_id != auth.ov_tenant_id:
        raise CustomException(msg=TENANT_FORBIDDEN_MSG, code=RET.FORBIDDEN.code)


def assert_not_env_admin(auth: AuthSchema, msg: str) -> None:
    """``.env`` 超管不可经界面改动：对其执行受禁的操作时抛 403，文案由调用方给出。"""
    if auth.is_env_admin:
        raise CustomException(msg=msg, code=RET.FORBIDDEN.code)
