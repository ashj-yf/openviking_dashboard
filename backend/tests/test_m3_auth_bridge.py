"""M3b.5 认证桥接：OV 身份、改密门禁、.env 超管同步与守卫、团队隔离辅助（DEC-011 / DEC-025 / DEC-027）。

- 门禁与 AuthSchema 新字段：真实应用 + TestClient，把身份加载函数 ``_load_ov_identity`` 换成可控的桩；
- ``load_ov_identity`` 的正向路径：用一次性的内存 SQLite 建一张与 M6 约定同形的 ``ov_user_profile`` 表，
  锁定「core 只按表名与列名取数」这条字符串契约；
- 超管同步：直接调用 ``sync_env_admin()``，经 TestClient 的事件循环访问同一个测试库，结束后清理自建账号并还原种子账号。
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import partial
from types import SimpleNamespace
from typing import Annotated, Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import StaticPool

from app.common.enums import RET, EnvironmentEnum
from app.config.setting import settings
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema
from app.core.database import async_db_session
from app.core.dependencies import get_current_user
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.utils.password_util import PwdUtil

PROBE_IDENTITY = "/m3probe/identity"
GATE_MSG = "必须先修改初始密码"
TENANT_FORBIDDEN_MSG = "权限不足：不能访问其他团队的数据"
NO_TENANT_MSG = "权限不足：当前账号未绑定团队"
WHITELISTED_ENDPOINTS = ("/ov_user/me", "/ov_user/change-password", "/system/auth/logout", "/system/user/current/info")

ENV_ADMIN_NAME = "m3_env_admin"
ENV_ADMIN_PASSWORD = "Env-Admin-Pass-9c31"
SEED_PASSWORD = "123456"
SEED_USERNAMES = ("super", "admin", "user")
SUPER_ADMIN_ROLE = "SUPER_ADMIN"
FORBIDDEN = RET.FORBIDDEN.code


# ---------------------------------------------------------------------------
# 探针路由：把注入的 AuthSchema 上的 OV 身份字段原样返回
# ---------------------------------------------------------------------------


def _install_probes(app: FastAPI) -> None:
    if getattr(app.state, "m3b5_probes_installed", False):
        return
    router = APIRouter()

    @router.get(PROBE_IDENTITY)
    async def identity(request: Request, auth: Annotated[AuthSchema, Depends(get_current_user)]) -> dict[str, Any]:
        return {
            "user_id": auth.user.id,
            "username": auth.user.username,
            "is_superuser": auth.user.is_superuser,
            "ov_tenant_id": auth.ov_tenant_id,
            "ov_role": auth.ov_role,
            "ov_user_id": auth.ov_user_id,
            "has_ov_profile": auth.has_ov_profile,
            "is_env_admin": auth.is_env_admin,
            "must_change_password": auth.must_change_password,
        }

    app.router.routes[0:0] = list(router.routes)
    app.state.m3b5_probes_installed = True


@pytest.fixture
def probe_client(test_client: TestClient) -> TestClient:
    _install_probes(test_client.app)
    return test_client


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------


@pytest.fixture
def stub_identity(monkeypatch: pytest.MonkeyPatch) -> Callable[[Any], None]:
    """替换 get_current_user 使用的身份加载函数（模块级名字 _load_ov_identity）。"""

    def _install(identity: Any) -> None:
        import app.core.dependencies as dependencies

        async def _fake(db: AsyncSession, user_id: int) -> Any:
            return identity

        monkeypatch.setattr(dependencies, "_load_ov_identity", _fake)

    return _install


@pytest.fixture
def env_admin_unconfigured(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """锁定为「.env 未配置超管」；用例内可再覆盖。"""
    monkeypatch.setattr(settings, "FIRST_ADMIN_USERNAME", "")
    monkeypatch.setattr(settings, "FIRST_ADMIN_PASSWORD", "")
    yield


@contextmanager
def _captured_logs(level: str = "INFO") -> Iterator[list[str]]:
    """捕获应用日志，连堆栈一起断言（显式带出 {exception}，并开启 diagnose / backtrace）。"""
    lines: list[str] = []
    sink_id = logger.add(lambda message: lines.append(str(message)), level=level, format="{level} {name}: {message}\n{exception}", diagnose=True, backtrace=True)
    try:
        yield lines
    finally:
        logger.remove(sink_id)


def _on_loop(client: TestClient, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """在 TestClient 的事件循环上执行协程（与请求共用同一个连接池）。"""
    portal = client.portal
    assert portal is not None
    return portal.call(partial(fn, **kwargs), *args)


def _login(client: TestClient, username: str = "admin", password: str = "admin123") -> dict[str, str]:
    resp = client.post("/system/auth/login", data={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    return {"access_token": data["access_token"]}


# ---- 库访问（全部走 _on_loop）----


async def _fetch_user(username: str) -> dict[str, Any] | None:
    async with async_db_session() as db:
        row = (await db.execute(select(UserModel).where(UserModel.username == username))).scalars().first()
        if row is None:
            return None
        role_codes = (await db.execute(select(RoleModel.code).join(UserRolesModel, UserRolesModel.role_id == RoleModel.id).where(UserRolesModel.user_id == row.id))).scalars().all()
        return {
            "id": row.id,
            "password": row.password,
            "is_superuser": row.is_superuser,
            "status": row.status,
            "is_deleted": row.is_deleted,
            "roles": sorted(role_codes),
        }


async def _count_users() -> int:
    async with async_db_session() as db:
        return int(await db.scalar(select(func.count()).select_from(UserModel)) or 0)


async def _delete_user(username: str) -> None:
    async with async_db_session() as db, db.begin():
        user_id = (await db.execute(select(UserModel.id).where(UserModel.username == username))).scalars().first()
        if user_id is not None:
            await db.execute(delete(UserRolesModel).where(UserRolesModel.user_id == user_id))
            await db.execute(delete(UserModel).where(UserModel.id == user_id))


async def _snapshot_seeds() -> dict[str, tuple[str, int, bool, bool]]:
    async with async_db_session() as db:
        rows = (await db.execute(select(UserModel).where(UserModel.username.in_(SEED_USERNAMES)))).scalars().all()
        return {row.username: (row.password, row.status, row.is_superuser, row.is_deleted) for row in rows}


async def _restore_seeds(snapshot: dict[str, tuple[str, int, bool, bool]]) -> None:
    async with async_db_session() as db, db.begin():
        for username, (password, status, is_superuser, is_deleted) in snapshot.items():
            await db.execute(
                update(UserModel).where(UserModel.username == username).values(password=password, status=status, is_superuser=is_superuser, is_deleted=is_deleted)
            )


async def _tamper_user(username: str, **values: Any) -> None:
    async with async_db_session() as db, db.begin():
        await db.execute(update(UserModel).where(UserModel.username == username).values(**values))


@pytest.fixture
def cleanup_env_admin(test_client: TestClient) -> Iterator[None]:
    """用例结束后删除本文件自建的超管账号，并还原三个种子账号。"""
    seeds_before = _on_loop(test_client, _snapshot_seeds)
    try:
        yield
    finally:
        _on_loop(test_client, _delete_user, ENV_ADMIN_NAME)
        _on_loop(test_client, _restore_seeds, seeds_before)


# ---------------------------------------------------------------------------
# 改密门禁
# ---------------------------------------------------------------------------


def _gated_identity() -> Any:
    from app.core.ov_identity import OVIdentity

    return OVIdentity(user_id=2, tenant_id=7, ov_role="user", ov_user_id="ovu-1", must_change_password=True)


def test_gate_returns_403_outside_whitelist(test_client: TestClient, auth_headers: dict[str, str], stub_identity: Callable[[Any], None]) -> None:
    stub_identity(_gated_identity())
    for method, path in (
        ("GET", "/system/user/list"),
        ("PUT", "/system/user/password/change"),  # FA 内置改密不在白名单：它不会解除门禁，必须走 /ov_user/change-password
    ):
        resp = test_client.request(method, path, headers=auth_headers, **({"json": {"old_password": "admin123", "new_password": "admin123"}} if method == "PUT" else {}))
        assert resp.status_code == 403, (method, path, resp.text)
        body = resp.json()
        assert body["msg"] == GATE_MSG
        assert body["code"] == FORBIDDEN


def test_gate_allows_whitelisted_routes(test_client: TestClient, stub_identity: Callable[[Any], None]) -> None:
    stub_identity(_gated_identity())
    tokens = _login(test_client)
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    resp = test_client.get("/system/user/current/info", headers=headers)
    assert resp.status_code == 200, resp.text

    resp = test_client.post("/system/auth/logout", json=tokens["access_token"], headers=headers)
    assert resp.status_code == 200, resp.text


def test_gate_is_the_same_with_api_v1_prefix(test_client: TestClient, stub_identity: Callable[[Any], None]) -> None:
    stub_identity(_gated_identity())
    tokens = _login(test_client)
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    blocked = test_client.get("/api/v1/system/user/list", headers=headers)
    assert blocked.status_code == 403
    assert blocked.json()["msg"] == GATE_MSG

    assert test_client.get("/api/v1/system/user/current/info", headers=headers).status_code == 200
    assert test_client.post("/api/v1/system/auth/logout", json=tokens["access_token"], headers=headers).status_code == 200


@pytest.mark.parametrize("endpoint_path", WHITELISTED_ENDPOINTS)
def test_whitelist_matches_whitelisted_endpoints(endpoint_path: str) -> None:
    """白名单按接口路径精确匹配：/ov_user 的两个端点要到 M6 才存在，这里直接锁定匹配规则。"""
    from app.core.dependencies import is_must_change_password_whitelisted

    assert is_must_change_password_whitelisted(endpoint_path) is True


@pytest.mark.parametrize(
    "endpoint_path",
    (
        "/ov_user",
        "/ov_user/",
        "/ov_user/me/extra",
        "/ov_user/change-password/1",
        "/system/user/list",
        "/system/user/password/change",
        "/system/auth/login",
        "/system/auth/logout/all",
        "/system/user/current/info/update",
        "/api/v1/system/auth/logout",  # 去前缀是 get_endpoint_path 的职责，匹配器只认不带前缀的路径
    ),
)
def test_whitelist_rejects_other_endpoints(endpoint_path: str) -> None:
    from app.core.dependencies import is_must_change_password_whitelisted

    assert is_must_change_password_whitelisted(endpoint_path) is False


def test_gate_is_inactive_without_must_change_password(probe_client: TestClient, auth_headers: dict[str, str], stub_identity: Callable[[Any], None]) -> None:
    from app.core.ov_identity import OVIdentity

    stub_identity(OVIdentity(user_id=2, tenant_id=7, ov_role="admin", ov_user_id="ovu-1", must_change_password=False))
    resp = probe_client.get(PROBE_IDENTITY, headers=auth_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json() == {
        "user_id": 2,
        "username": "admin",
        "is_superuser": True,
        "ov_tenant_id": 7,
        "ov_role": "admin",
        "ov_user_id": "ovu-1",
        "has_ov_profile": True,
        "is_env_admin": False,
        "must_change_password": False,
    }


def test_user_without_ov_profile_keeps_working(probe_client: TestClient, auth_headers: dict[str, str], env_admin_unconfigured: None) -> None:
    """没有 ov_user_profile 行的 FA 用户（表尚不存在）照常登录使用，各 OV 字段取默认值（DEC-054）。"""
    resp = probe_client.get(PROBE_IDENTITY, headers=auth_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json() == {
        "user_id": 2,
        "username": "admin",
        "is_superuser": True,
        "ov_tenant_id": None,
        "ov_role": None,
        "ov_user_id": None,
        "has_ov_profile": False,
        "is_env_admin": False,
        "must_change_password": False,
    }


def test_env_admin_flag_follows_settings(probe_client: TestClient, auth_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "FIRST_ADMIN_USERNAME", "admin")
    monkeypatch.setattr(settings, "FIRST_ADMIN_PASSWORD", "whatever-Pass-1")
    resp = probe_client.get(PROBE_IDENTITY, headers=auth_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["is_env_admin"] is True


def test_builtin_endpoints_still_work_after_auth_schema_extension(test_client: TestClient, auth_headers: dict[str, str]) -> None:
    """AuthSchema 新字段带默认值：FA 内置接口不受影响。"""
    resp = test_client.get("/system/user/current/info", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["username"] == "admin"
    resp = test_client.get("/system/user/list", headers=auth_headers)
    assert resp.status_code == 200, resp.text


def test_auth_schema_new_fields_default_values() -> None:
    auth = AuthSchema()
    assert auth.ov_tenant_id is None
    assert auth.ov_role is None
    assert auth.ov_user_id is None
    assert auth.has_ov_profile is False
    assert auth.is_env_admin is False
    assert auth.must_change_password is False


# ---------------------------------------------------------------------------
# load_ov_identity / is_env_admin
# ---------------------------------------------------------------------------


async def test_load_ov_identity_returns_none_when_table_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.plugin.module_ov_user.model  # noqa: F401 - 确保真实模型已注册进 metadata（M5 交付）
    from app.core import ov_identity
    from app.core.ov_identity import load_ov_identity

    # M5 起插件模型已把 ov_user_profile 注册进 metadata；改写读取键名模拟「缺表」场景，
    # 锁定 load_ov_identity 对不存在表的降级行为（返回 None，不抛错）
    assert ov_identity.OV_USER_PROFILE_TABLE == "ov_user_profile"
    monkeypatch.setattr(ov_identity, "OV_USER_PROFILE_TABLE", "ov_user_profile__missing")
    async with async_db_session() as db:
        assert await load_ov_identity(db, 1) is None


async def test_load_ov_identity_reads_profile_row_by_column_names() -> None:
    """按表名取表对象、按列名取数：M5 起契约表由插件模型真实定义，直接用真实表锁定这条字符串契约（DEC-027）。"""
    import app.plugin.module_ov_user.model  # noqa: F401 - 确保真实模型已注册进 metadata（M5 交付）
    from app.core.ov_identity import OVIdentity, load_ov_identity

    table = MappedBase.metadata.tables["ov_user_profile"]
    # 内存库每个连接各是一个独立数据库，StaticPool 让建表与查询共用同一个连接
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    try:
        async with engine.begin() as conn:
            await conn.run_sync(lambda sync_conn: table.create(bind=sync_conn))
            await conn.execute(table.insert().values(user_id=42, tenant_id=7, ov_role="admin", ov_user_id="ovu-42", must_change_password=True))
            await conn.execute(table.insert().values(user_id=43, tenant_id=None, ov_role=None, ov_user_id=None, must_change_password=False))
        async with AsyncSession(engine) as db:
            assert await load_ov_identity(db, 42) == OVIdentity(user_id=42, tenant_id=7, ov_role="admin", ov_user_id="ovu-42", must_change_password=True)
            assert await load_ov_identity(db, 43) == OVIdentity(user_id=43, tenant_id=None, ov_role=None, ov_user_id=None, must_change_password=False)
            assert await load_ov_identity(db, 404) is None
    finally:
        await engine.dispose()


@pytest.mark.parametrize(
    ("configured", "username", "expected"),
    (
        ("ovadmin", "ovadmin", True),
        ("ovadmin", "OvAdmin", False),
        ("ovadmin", "other", False),
        ("  ovadmin  ", "ovadmin", True),  # 与旧实现一致：配置值去空白后比较
        ("", "ovadmin", False),
        ("", "", False),
        ("ovadmin", None, False),
    ),
)
def test_is_env_admin(monkeypatch: pytest.MonkeyPatch, configured: str, username: str | None, expected: bool) -> None:
    from app.core.ov_identity import is_env_admin

    monkeypatch.setattr(settings, "FIRST_ADMIN_USERNAME", configured)
    assert is_env_admin(username) is expected


# ---------------------------------------------------------------------------
# 团队隔离辅助
# ---------------------------------------------------------------------------


def _auth(*, is_superuser: bool = False, tenant_id: int | None = None) -> AuthSchema:
    from app.core.base_schema import CoreUserSchema

    return AuthSchema(user=CoreUserSchema(id=2, username="u", is_superuser=is_superuser), ov_tenant_id=tenant_id)


def test_tenant_scope_matrix() -> None:
    from app.core.ov_identity import tenant_scope

    assert tenant_scope(_auth(is_superuser=True)) is None  # 平台管理员不过滤
    assert tenant_scope(_auth(is_superuser=True, tenant_id=9)) is None
    assert tenant_scope(_auth(tenant_id=7)) == 7
    with pytest.raises(CustomException) as exc_info:  # 非超管没有团队：无权访问团队数据
        tenant_scope(_auth(tenant_id=None))
    assert exc_info.value.status_code == FORBIDDEN
    assert exc_info.value.msg == NO_TENANT_MSG


def test_assert_tenant_access_matrix() -> None:
    from app.core.ov_identity import assert_tenant_access

    assert assert_tenant_access(_auth(is_superuser=True), None) is None
    assert assert_tenant_access(_auth(is_superuser=True), 999) is None
    assert assert_tenant_access(_auth(tenant_id=7), 7) is None

    for tenant_id in (8, None):  # 越权；以及不带团队的资源（None 不能当作「不过滤」放行）
        with pytest.raises(CustomException) as exc_info:
            assert_tenant_access(_auth(tenant_id=7), tenant_id)
        assert exc_info.value.status_code == FORBIDDEN
        assert exc_info.value.msg == TENANT_FORBIDDEN_MSG

    with pytest.raises(CustomException) as exc_info:  # 非超管没有团队：一律拒绝
        assert_tenant_access(_auth(tenant_id=None), 7)
    assert exc_info.value.status_code == FORBIDDEN


def test_assert_not_env_admin() -> None:
    from app.core.ov_identity import assert_not_env_admin

    assert assert_not_env_admin(AuthSchema(is_env_admin=False), "不可修改") is None
    with pytest.raises(CustomException) as exc_info:
        assert_not_env_admin(AuthSchema(is_env_admin=True), ".env 超管的口令只能在配置文件中修改")
    assert exc_info.value.status_code == FORBIDDEN
    assert exc_info.value.msg == ".env 超管的口令只能在配置文件中修改"


# ---------------------------------------------------------------------------
# .env 超管同步
# ---------------------------------------------------------------------------


def test_sync_is_a_noop_when_unconfigured(test_client: TestClient, env_admin_unconfigured: None) -> None:
    from app.scripts.ov_bootstrap import sync_env_admin

    before = _on_loop(test_client, _count_users)
    _on_loop(test_client, sync_env_admin)
    assert _on_loop(test_client, _count_users) == before
    assert _on_loop(test_client, _fetch_user, ENV_ADMIN_NAME) is None


def test_sync_creates_superadmin_with_seed_role_and_verified_password(test_client: TestClient, env_admin_unconfigured: None, monkeypatch: pytest.MonkeyPatch, cleanup_env_admin: None) -> None:
    from app.scripts.ov_bootstrap import sync_env_admin

    monkeypatch.setattr(settings, "FIRST_ADMIN_USERNAME", ENV_ADMIN_NAME)
    monkeypatch.setattr(settings, "FIRST_ADMIN_PASSWORD", ENV_ADMIN_PASSWORD)
    _on_loop(test_client, sync_env_admin)

    user = _on_loop(test_client, _fetch_user, ENV_ADMIN_NAME)
    assert user is not None
    assert user["is_superuser"] is True
    assert user["status"] == 0
    assert user["is_deleted"] is False
    assert SUPER_ADMIN_ROLE in user["roles"]
    assert PwdUtil.verify_password(ENV_ADMIN_PASSWORD, user["password"]) is True


def test_sync_is_idempotent(test_client: TestClient, env_admin_unconfigured: None, monkeypatch: pytest.MonkeyPatch, cleanup_env_admin: None) -> None:
    from app.scripts.ov_bootstrap import sync_env_admin

    monkeypatch.setattr(settings, "FIRST_ADMIN_USERNAME", ENV_ADMIN_NAME)
    monkeypatch.setattr(settings, "FIRST_ADMIN_PASSWORD", ENV_ADMIN_PASSWORD)
    _on_loop(test_client, sync_env_admin)
    first = _on_loop(test_client, _fetch_user, ENV_ADMIN_NAME)
    _on_loop(test_client, sync_env_admin)
    second = _on_loop(test_client, _fetch_user, ENV_ADMIN_NAME)

    assert first is not None and second is not None
    assert first["id"] == second["id"]
    assert second["roles"].count(SUPER_ADMIN_ROLE) == 1
    assert PwdUtil.verify_password(ENV_ADMIN_PASSWORD, second["password"]) is True


def test_sync_refreshes_existing_account(test_client: TestClient, env_admin_unconfigured: None, monkeypatch: pytest.MonkeyPatch, cleanup_env_admin: None) -> None:
    """已存在则更新：口令、超管位、启用位、未删除位都以 .env 为准（含已软删除的同名账号）。"""
    from app.scripts.ov_bootstrap import sync_env_admin

    monkeypatch.setattr(settings, "FIRST_ADMIN_USERNAME", ENV_ADMIN_NAME)
    monkeypatch.setattr(settings, "FIRST_ADMIN_PASSWORD", ENV_ADMIN_PASSWORD)
    _on_loop(test_client, sync_env_admin)
    _on_loop(
        test_client,
        _tamper_user,
        ENV_ADMIN_NAME,
        password=PwdUtil.hash_password("Another-Pass-77"),
        is_superuser=False,
        status=1,
        is_deleted=True,
    )
    _on_loop(test_client, sync_env_admin)

    user = _on_loop(test_client, _fetch_user, ENV_ADMIN_NAME)
    assert user is not None
    assert user["is_superuser"] is True
    assert user["status"] == 0
    assert user["is_deleted"] is False
    assert PwdUtil.verify_password(ENV_ADMIN_PASSWORD, user["password"]) is True


def test_sync_grants_super_admin_role_to_existing_plain_user(test_client: TestClient, env_admin_unconfigured: None, monkeypatch: pytest.MonkeyPatch, cleanup_env_admin: None) -> None:
    from app.scripts.ov_bootstrap import sync_env_admin

    async def _seed_plain_user() -> None:
        admin_role_id = (await _scalar(select(RoleModel.id).where(RoleModel.code == "ADMIN")))
        async with async_db_session() as db, db.begin():
            db.add(UserModel(username=ENV_ADMIN_NAME, password=PwdUtil.hash_password("Plain-Pass-123"), name="占位", is_superuser=False, status=0))
            await db.flush()
            user_id = (await db.execute(select(UserModel.id).where(UserModel.username == ENV_ADMIN_NAME))).scalars().one()
            db.add(UserRolesModel(user_id=user_id, role_id=admin_role_id))

    monkeypatch.setattr(settings, "FIRST_ADMIN_USERNAME", ENV_ADMIN_NAME)
    monkeypatch.setattr(settings, "FIRST_ADMIN_PASSWORD", ENV_ADMIN_PASSWORD)
    _on_loop(test_client, _seed_plain_user)

    _on_loop(test_client, sync_env_admin)

    user = _on_loop(test_client, _fetch_user, ENV_ADMIN_NAME)
    assert user is not None
    assert user["is_superuser"] is True
    assert user["roles"] == ["ADMIN", SUPER_ADMIN_ROLE]


def test_sync_never_logs_the_password(test_client: TestClient, env_admin_unconfigured: None, monkeypatch: pytest.MonkeyPatch, cleanup_env_admin: None) -> None:
    from app.scripts.ov_bootstrap import sync_env_admin

    monkeypatch.setattr(settings, "FIRST_ADMIN_USERNAME", ENV_ADMIN_NAME)
    monkeypatch.setattr(settings, "FIRST_ADMIN_PASSWORD", ENV_ADMIN_PASSWORD)
    with _captured_logs() as lines:
        _on_loop(test_client, sync_env_admin)
        _on_loop(test_client, sync_env_admin)
    logged = "\n".join(lines)
    assert ENV_ADMIN_NAME in logged  # 只记用户名
    assert ENV_ADMIN_PASSWORD not in logged


def test_sync_calls_ensure_env_admin_profile_at_the_end(test_client: TestClient, env_admin_unconfigured: None, monkeypatch: pytest.MonkeyPatch, cleanup_env_admin: None) -> None:
    """``ensure_env_admin_profile``（M5 已实现：为超管补档案行）在同步流程末尾被调用（拿到的是超管的 user_id）。"""
    import app.scripts.ov_bootstrap as ov_bootstrap

    calls: list[tuple[Any, ...]] = []

    async def _spy(db: Any, user_id: int) -> bool:
        calls.append((db, user_id))
        return False

    monkeypatch.setattr(settings, "FIRST_ADMIN_USERNAME", ENV_ADMIN_NAME)
    monkeypatch.setattr(settings, "FIRST_ADMIN_PASSWORD", ENV_ADMIN_PASSWORD)
    monkeypatch.setattr(ov_bootstrap, "ensure_env_admin_profile", _spy)

    _on_loop(test_client, ov_bootstrap.sync_env_admin)

    user = _on_loop(test_client, _fetch_user, ENV_ADMIN_NAME)
    assert user is not None
    assert len(calls) == 1
    assert calls[0][1] == user["id"]


# M3 曾在此锁定 ``ensure_env_admin_profile`` 是恒 False 的桩（M5 的行程线）。
# M5 实现该函数后，桩断言失效并被移除；其行为级用例（幂等建档、无团队/无角色/不须改密）
# 在 tests/ov_domain/test_tenant_service.py::test_ensure_env_admin_profile_is_idempotent，
# 调用点与参数由上方 test_sync_calls_ensure_env_admin_profile_at_the_end 继续锁定。


def test_sync_disables_other_seed_accounts_in_prod(test_client: TestClient, env_admin_unconfigured: None, monkeypatch: pytest.MonkeyPatch, cleanup_env_admin: None) -> None:
    """PROD：其余种子账号停用并换掉公开口令；超管本人（此处正好是种子名 admin）保持可用、口令取自 .env。"""
    from app.scripts.ov_bootstrap import sync_env_admin

    monkeypatch.setattr(settings, "ENVIRONMENT", EnvironmentEnum.PROD)
    monkeypatch.setattr(settings, "FIRST_ADMIN_USERNAME", "admin")
    monkeypatch.setattr(settings, "FIRST_ADMIN_PASSWORD", ENV_ADMIN_PASSWORD)

    assert _on_loop(test_client, _fetch_user, "super")["status"] == 0  # 前置：种子账号原本启用
    _on_loop(test_client, sync_env_admin)

    for seed in ("super", "user"):
        user = _on_loop(test_client, _fetch_user, seed)
        assert user["status"] == 1, seed
        assert PwdUtil.verify_password(SEED_PASSWORD, user["password"]) is False
    admin = _on_loop(test_client, _fetch_user, "admin")
    assert admin["status"] == 0
    assert PwdUtil.verify_password(ENV_ADMIN_PASSWORD, admin["password"]) is True


def test_sync_leaves_seed_accounts_alone_in_dev(test_client: TestClient, env_admin_unconfigured: None, monkeypatch: pytest.MonkeyPatch, cleanup_env_admin: None) -> None:
    from app.scripts.ov_bootstrap import sync_env_admin

    monkeypatch.setattr(settings, "ENVIRONMENT", EnvironmentEnum.DEV)
    monkeypatch.setattr(settings, "FIRST_ADMIN_USERNAME", ENV_ADMIN_NAME)
    monkeypatch.setattr(settings, "FIRST_ADMIN_PASSWORD", ENV_ADMIN_PASSWORD)
    before = _on_loop(test_client, _snapshot_seeds)

    _on_loop(test_client, sync_env_admin)

    assert _on_loop(test_client, _snapshot_seeds) == before
    for seed in ("super", "user"):  # admin 的口令在测试夹具里被改成 admin123，其余两个种子仍是公开口令
        assert PwdUtil.verify_password(SEED_PASSWORD, before[seed][0]) is True


# ---------------------------------------------------------------------------
# lifespan 接线
# ---------------------------------------------------------------------------


async def test_lifespan_runs_env_admin_sync_right_after_init_db() -> None:
    from app import lifespan

    order: list[str] = []

    async def _init_db(self: Any) -> None:
        order.append("init_db")

    async def _sync_env_admin() -> None:
        order.append("sync_env_admin")

    app = SimpleNamespace(state=SimpleNamespace(redis=object()))
    with (
        patch("app.validate_settings"),
        patch("app.scripts.initialize.InitializeData.init_db", new=_init_db),
        patch("app.scripts.ov_bootstrap.sync_env_admin", new=_sync_env_admin),
        patch("app.core.redis_crud.redis_connect", new=AsyncMock()),
        patch("app.modules.system.params.service.ParamsService.init_cache", new=AsyncMock()),
        patch("app.modules.system.dict.service.DictDataService.init_cache", new=AsyncMock()),
        patch("app.core.database.async_engine") as engine,
        patch("app.console_start", new=MagicMock()),
        patch("app.console_end", new=MagicMock()),
    ):
        engine.dispose = AsyncMock()
        async with lifespan(app):
            pass
    assert order == ["init_db", "sync_env_admin"]


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------


async def _scalar(stmt: Any) -> Any:
    async with async_db_session() as db:
        return (await db.execute(stmt)).scalars().one()
