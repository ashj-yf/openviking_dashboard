"""M6.1 角色派生与 FA 角色同步（``module_ov_user.roles``）。

- 看板三角色不再落列，按 ``dashboard_role_of(is_superuser, ov_role)`` 派生；
- ``sync_fa_roles`` 把用户在 ``sys_user_roles`` 里的 OV 托管角色对齐到派生角色；
  角色编码（ov_team_admin / ov_user，M9 播种）尚不存在时跳过并记 warning，不报错。
"""

import uuid

import pytest
from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserRolesModel


class _LogSink:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def __call__(self, message) -> None:  # noqa: ANN001 - loguru Message
        self.messages.append(str(message))


def test_ov_role_by_dashboard_constant() -> None:
    from app.plugin.module_ov_user.roles import OV_ROLE_BY_DASHBOARD

    assert OV_ROLE_BY_DASHBOARD == {"team_admin": "admin", "user": "user"}


@pytest.mark.parametrize(
    ("is_superuser", "ov_role", "expected"),
    [
        (True, None, "admin"),
        (True, "admin", "admin"),
        (True, "user", "admin"),
        (False, "admin", "team_admin"),
        (False, "user", "user"),
        (False, None, "user"),
        (False, "unknown", "user"),
    ],
)
def test_dashboard_role_of_matrix(is_superuser: bool, ov_role: str | None, expected: str) -> None:
    from app.plugin.module_ov_user.roles import dashboard_role_of

    assert dashboard_role_of(is_superuser, ov_role) == expected


async def _role_ids_of_user(db: AsyncSession, user_id: int) -> set[int]:
    rows = (await db.execute(select(UserRolesModel.role_id).where(UserRolesModel.user_id == user_id))).scalars().all()
    return set(rows)


async def _code_id_map(db: AsyncSession, *codes: str) -> dict[str, int]:
    rows = (await db.execute(select(RoleModel).where(RoleModel.code.in_(codes)))).scalars().all()
    return {r.code: r.id for r in rows}


async def _ensure_role(db: AsyncSession, code: str, name: str) -> RoleModel:
    """共享测试库跨用例存活：OV 托管角色行 get-or-create（等价 M9 种子）。"""
    row = (await db.execute(select(RoleModel).where(RoleModel.code == code))).scalars().first()
    if row is None:
        row = RoleModel(name=name, code=code, order=91)
        db.add(row)
        await db.commit()
        await db.refresh(row)
    return row


async def test_sync_fa_roles_skips_when_role_code_missing(db: AsyncSession, make_user) -> None:  # noqa: ANN001
    """目标角色编码不存在（M9 播种前）：跳过并记 warning，不报错、不建角色。

    共享测试库跨用例、跨运行存活——其他用例可能已建出托管角色行；本用例在同一事务内
    先删掉编码行（不提交），结束后 rollback 恢复，使 skip 分支在任意库状态下可复现。
    """
    from sqlalchemy import delete

    from app.plugin.module_ov_user.roles import sync_fa_roles

    await db.execute(delete(RoleModel).where(RoleModel.code.in_(["ov_team_admin", "ov_user"])))
    user = await make_user(f"r1-{uuid.uuid4().hex[:8]}", "Passw0rd!", ov_role="user")
    sink = _LogSink()
    handler_id = logger.add(sink, level="WARNING")
    try:
        await sync_fa_roles(db, user.id, "team_admin")
    finally:
        logger.remove(handler_id)
    assert await _role_ids_of_user(db, user.id) == set()
    assert any("ov_team_admin" in m for m in sink.messages), sink.messages
    await db.rollback()  # 丢弃角色行删除，恢复共享库状态


async def test_sync_fa_roles_aligns_team_admin(db: AsyncSession, make_user) -> None:  # noqa: ANN001
    from app.plugin.module_ov_user.roles import OV_TEAM_ADMIN_ROLE_CODE, sync_fa_roles

    # 预置 M9 才播种的 OV 托管角色行（get-or-create，等价种子；共享库跨用例存活）
    await _ensure_role(db, OV_TEAM_ADMIN_ROLE_CODE, "OV 团队管理员")
    await _ensure_role(db, "ov_user", "OV 普通成员")
    ids = await _code_id_map(db, OV_TEAM_ADMIN_ROLE_CODE, "ov_user")

    user = await make_user(f"r2-{uuid.uuid4().hex[:8]}", "Passw0rd!", ov_role="user")
    await sync_fa_roles(db, user.id, "team_admin")
    assert await _role_ids_of_user(db, user.id) == {ids[OV_TEAM_ADMIN_ROLE_CODE]}


async def test_sync_fa_roles_switch_removes_old_role(db: AsyncSession, make_user) -> None:  # noqa: ANN001
    from app.plugin.module_ov_user.roles import OV_TEAM_ADMIN_ROLE_CODE, sync_fa_roles

    await _ensure_role(db, OV_TEAM_ADMIN_ROLE_CODE, "OV 团队管理员")
    await _ensure_role(db, "ov_user", "OV 普通成员")
    ids = await _code_id_map(db, OV_TEAM_ADMIN_ROLE_CODE, "ov_user")

    user = await make_user(f"r3-{uuid.uuid4().hex[:8]}", "Passw0rd!", ov_role="user")
    await sync_fa_roles(db, user.id, "team_admin")
    await sync_fa_roles(db, user.id, "user")
    assert await _role_ids_of_user(db, user.id) == {ids["ov_user"]}


async def test_sync_fa_roles_is_noop_when_already_aligned(db: AsyncSession, make_user) -> None:  # noqa: ANN001
    from app.plugin.module_ov_user.roles import OV_TEAM_ADMIN_ROLE_CODE, sync_fa_roles

    await _ensure_role(db, OV_TEAM_ADMIN_ROLE_CODE, "OV 团队管理员")
    ids = await _code_id_map(db, OV_TEAM_ADMIN_ROLE_CODE)

    user = await make_user(f"r4-{uuid.uuid4().hex[:8]}", "Passw0rd!", ov_role="admin")
    db.add(UserRolesModel(user_id=user.id, role_id=ids[OV_TEAM_ADMIN_ROLE_CODE]))
    await db.commit()
    await sync_fa_roles(db, user.id, "team_admin")
    assert await _role_ids_of_user(db, user.id) == {ids[OV_TEAM_ADMIN_ROLE_CODE]}


async def test_sync_fa_roles_admin_maps_to_seed_super_admin(db: AsyncSession, make_user) -> None:  # noqa: ANN001
    """admin（平台管理员）对齐到种子里的超级管理员角色（SUPER_ADMIN，FA 自带种子）。"""
    from app.plugin.module_ov_user.roles import sync_fa_roles

    ids = await _code_id_map(db, "SUPER_ADMIN")
    assert ids, "FA 种子应已含 SUPER_ADMIN 角色"

    user = await make_user(f"r5-{uuid.uuid4().hex[:8]}", "Passw0rd!", is_superuser=True)
    await sync_fa_roles(db, user.id, "admin")
    assert await _role_ids_of_user(db, user.id) == {ids["SUPER_ADMIN"]}


async def test_sync_fa_roles_keeps_unmanaged_roles(db: AsyncSession, make_user) -> None:  # noqa: ANN001
    """OV 托管集合之外的角色行（如种子 ADMIN）不被同步清除。"""
    from app.plugin.module_ov_user.roles import OV_TEAM_ADMIN_ROLE_CODE, sync_fa_roles

    await _ensure_role(db, OV_TEAM_ADMIN_ROLE_CODE, "OV 团队管理员")
    managed = await _code_id_map(db, OV_TEAM_ADMIN_ROLE_CODE)
    other = (await db.execute(select(RoleModel).where(RoleModel.code == "ADMIN"))).scalars().first()
    assert other is not None, "FA 种子应已含 ADMIN 角色"

    user = await make_user(f"r6-{uuid.uuid4().hex[:8]}", "Passw0rd!")
    db.add(UserRolesModel(user_id=user.id, role_id=other.id))
    await db.commit()
    await sync_fa_roles(db, user.id, "team_admin")
    assert await _role_ids_of_user(db, user.id) == {other.id, managed[OV_TEAM_ADMIN_ROLE_CODE]}
