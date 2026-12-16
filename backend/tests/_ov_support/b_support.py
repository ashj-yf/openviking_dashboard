"""OV 测试共享件——B 类（模块级隔离）夹具（M16 共享测试基建）。

收拢来源（对账基准见 BLUEPRINT.md §2.3）：ov_rbac / ov_audit / ov_overview / ov_browse 四包
conftest 的复制演化件。与根 conftest 的共享应用完全隔离：每个测试模块各自获得独立的应用实例
与独立的临时 SQLite 库（PG 专项跑 ``TEST_DB_NAME`` 指定的库），按真实启动顺序完成
「建表 → FA 种子导入 → （按需）启动对账 sync_ov_rbac」；请求经 ``dependency_overrides`` 指向
本包会话工厂，认证走真实登录路径（``LoginService._collect_permissions`` 全链路），OV 调用一律
命中 M4 的 ``set_test_transport`` 测试传输层，绝不访问真实网络。

模块级隔离的原因：``test_m9_seeds`` 类用例需要观察「未对账」的库，而对账计数类用例需要精确
断言对账首次运行的新增计数——共享一个 session 级库会让两者互相污染。
"""

import asyncio
import os
import tempfile
import uuid
from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

import pytest
from alembic import command
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.pool import NullPool

from _ov_support.common import install_redis_scan_support
from app.config.path_conf import ALEMBIC_VERSION_DIR
from app.config.setting import settings
from app.core.base_model import MappedBase
from app.core.database import create_async_engine_and_session
from app.core.dependencies import db_getter
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.plugin.module_ov_tenant.model import Tenant
from app.plugin.module_ov_user.model import OVUserProfile
from app.scripts.initialize import InitializeData
from app.utils.password_util import PwdUtil

_TEST_DB_TYPE = os.getenv("TEST_DB_TYPE", "sqlite").lower()


def make_module_db_uri(prefix: str):
    """工厂：生成包内 ``_module_db_uri``。

    SQLite 模式下每个测试模块一个独立的库文件（模块级隔离，mkdtemp 前缀区分包）；
    PG 专项复用 ``TEST_DB_NAME`` 指定的库（每个模块夹具 drop_all + create_all 重置状态）。
    """
    _db_dir = Path(tempfile.mkdtemp(prefix=prefix))

    def _module_db_uri(module_name: str) -> str:
        if _TEST_DB_TYPE == "postgres":
            return settings.ASYNC_DB_URI
        return f"sqlite+aiosqlite:///{(_db_dir / f'{module_name}.db').as_posix()}"

    return _module_db_uri


@dataclass
class ModuleEnv:
    """单个测试模块独享的应用与数据库环境。"""

    client: TestClient
    engine: object
    session_factory: object


async def bootstrap_isolated_db(engine, session_factory) -> None:  # noqa: ANN001 - 引擎/工厂类型由工厂函数给出
    """建表 → 标记 alembic head → FA 种子导入（真实 ``__init_data`` 路径）→ 重置 admin 口令为已知值。

    与 FA 空库自举路径对齐（``InitializeData.__apply_migrations``）：create_all 之后必须
    ``stamp head``——本包在共享 PG 库（``TEST_DB_NAME``）上跑，后续包（ov_user 等）的
    根应用 lifespan 会执行 ``alembic upgrade head``，不 stamp 会从零跑上游迁移、
    撞上已裁剪模块的表（``example_demo`` 等）而炸掉整个包。

    PG 模式下每个模块夹具都先 drop_all：模块之间共享同一个 PG 库，靠全量重建隔离。
    """
    async with engine.begin() as conn:
        if _TEST_DB_TYPE == "postgres":
            await conn.run_sync(MappedBase.metadata.drop_all)
        await conn.run_sync(MappedBase.metadata.create_all)
    if any(p.name != "__init__.py" for p in ALEMBIC_VERSION_DIR.glob("*.py")):
        await asyncio.to_thread(command.stamp, _alembic_config(), "head")
    async with session_factory() as db, db.begin():
        # FA 启动的真实种子导入路径（私有方法；仓库测试已有先例：test_initialize_data_unit.py）
        await InitializeData()._InitializeData__init_data(db)  # noqa: SLF001
    async with session_factory() as db, db.begin():
        await db.execute(
            update(UserModel)
            .where(UserModel.username == "admin")
            .values(password=await PwdUtil.ahash_password("admin123"))
        )


def _alembic_config():
    """与 FA 启动同源的 alembic 配置（对齐 ``InitializeData.__apply_migrations``）。"""
    from alembic.config import Config

    from app.config.path_conf import BASE_DIR

    return Config(str(BASE_DIR / "alembic.ini"))


@asynccontextmanager
async def _package_lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """模块包的精简 lifespan：只接 Redis。

    根 conftest 已把 ``Redis.from_url`` patch 成会话级 mock——直接走同一缝隙取 mock
    （:func:`redis_connect` 会 ``await`` from_url，与该 patch 形态不兼容，故不经过它）。
    """
    from redis.asyncio import Redis

    app.state.redis = Redis.from_url(settings.REDIS_URI, encoding="utf-8", decode_responses=True)
    yield


def build_isolated_app(session_factory) -> FastAPI:  # noqa: ANN001
    """构建隔离应用：真实 create_app()，请求会话指向本包的库。"""
    from app import create_app  # 延迟导入：种子导入完成后再构建应用

    app = create_app()
    app.router.lifespan_context = _package_lifespan

    async def _request_session() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session, session.begin():
            yield session

    app.dependency_overrides[db_getter] = _request_session
    return app


def run_rbac_sync(session_factory) -> None:
    """对包库启动一次对账（``sync_ov_rbac``）：OV 角色与权限点播种。"""
    from app.plugin.ov_rbac import sync_ov_rbac

    async def _run() -> None:
        async with session_factory() as db, db.begin():
            await sync_ov_rbac(db)

    asyncio.run(_run())


def open_isolated_env(
    request,
    *,
    module_db_uri,  # noqa: ANN001 - 包 conftest 经 make_module_db_uri 生成
    sync: bool = False,
    redirect_oplog: bool = False,
) -> Generator[ModuleEnv, None, None]:
    """模块级隔离环境开启器（夹具体生成器）：bootstrap →（对账）→ 建应用 → TestClient。

    - ``sync``: bootstrap 后启动一次 ``sync_ov_rbac``（三角色矩阵播种）；
    - ``redirect_oplog``: 把 ``app.core.router_class.async_db_session`` 指向模块会话工厂，
      ``sys_operation_log`` 断言才与请求会话落在同一个库（SQLite 模式下两者不是同一个库），
      teardown 恢复原值（ov_browse 的操作日志落库会话重定向）。
    """
    poolclass = NullPool if _TEST_DB_TYPE == "postgres" else None
    engine, session_factory = create_async_engine_and_session(
        module_db_uri(request.module.__name__), poolclass=poolclass
    )
    asyncio.run(bootstrap_isolated_db(engine, session_factory))
    if sync:
        run_rbac_sync(session_factory)
    app = build_isolated_app(session_factory)

    import app.core.router_class as _router_class

    original_session_factory = _router_class.async_db_session
    if redirect_oplog:
        _router_class.async_db_session = session_factory
    try:
        with TestClient(app) as client:
            yield ModuleEnv(client=client, engine=engine, session_factory=session_factory)
    finally:
        if redirect_oplog:
            _router_class.async_db_session = original_session_factory
    asyncio.run(engine.dispose())


def login(client: TestClient, username: str, password: str) -> dict[str, str]:
    """走真实登录接口换取认证头（权限点集合由 LoginService 全链路收集）。"""
    headers, _token = login_raw(client, username, password)
    return headers


def login_raw(client: TestClient, username: str, password: str) -> tuple[dict[str, str], str]:
    """同 :func:`login`，但把 access token 一并返回（``/system/auth/logout`` 的裸字符串体需要）。"""
    resp = client.post("/system/auth/login", data={"username": username, "password": password})
    assert resp.status_code == 200, f"{username} 登录失败: {resp.text}"
    token = resp.json()["data"]["access_token"]
    return {"Authorization": f"Bearer {token}"}, token


def iter_api_routes(routes, prefix: str = ""):  # noqa: ANN001 - Starlette 路由对象
    """递归展开应用路由表：FastAPI 0.138 的 ``include_router`` 落成惰性 ``_IncludedRouter``，
    插件路由要沿 ``include_context.prefix + original_router`` 递归取（(METHOD, 全路径) → APIRoute）。"""
    from fastapi.routing import APIRoute

    for route in routes:
        if type(route).__name__ == "_IncludedRouter":
            sub_prefix = prefix + (route.include_context.prefix or "")
            yield from iter_api_routes(route.original_router.routes, sub_prefix)
        elif isinstance(route, APIRoute):
            yield prefix + route.path, route


async def make_accounts(session_factory, *, include_no_tenant: bool = False) -> dict[str, dict]:  # noqa: ANN201
    """创建两个团队 + 三角色账号 + 改密门禁账号，并返回登录信息（ov_overview 超集形）。

    ``include_no_tenant``: 是否落库无团队的团队管理员（有权限点、无所属团队 → 计数全 0
    而非 403，M11 关切②的实证形态）。ov_overview 取 True；ov_rbac 取 False 保持原状。
    """
    suffix = uuid.uuid4().hex[:8]

    async with session_factory() as db, db.begin():
        tenant_a = Tenant(ov_account_id=f"acme-a-{suffix}", admin_user_id="boss-a", display_name="团队A")
        tenant_b = Tenant(ov_account_id=f"acme-b-{suffix}", admin_user_id="boss-b", display_name="团队B")
        db.add_all([tenant_a, tenant_b])
        await db.flush()

        role_map = dict((await db.execute(select(RoleModel.code, RoleModel.id))).all())
        assert "ov_team_admin" in role_map and "ov_user" in role_map, "OV 角色未播种（synced_env 需先对账）"

        async def _user(username: str, *, tenant, ov_role, role_code, must_change=False) -> UserModel:  # noqa: ANN001
            user = UserModel(
                username=username,
                password=await PwdUtil.ahash_password("Passw0rd!x"),
                name=username,
                is_superuser=False,
                status=0,
            )
            db.add(user)
            await db.flush()
            db.add(
                OVUserProfile(
                    user_id=user.id,
                    tenant_id=tenant.id if tenant is not None else None,
                    ov_user_id=username,
                    ov_role=ov_role,
                    must_change_password=must_change,
                )
            )
            db.add(UserRolesModel(user_id=user.id, role_id=role_map[role_code]))
            return user

        team_admin_a = await _user(f"ta-{suffix}", tenant=tenant_a, ov_role="admin", role_code="ov_team_admin")
        member_a = await _user(f"member-{suffix}", tenant=tenant_a, ov_role="user", role_code="ov_user")
        gate_user = await _user(
            f"gate-{suffix}", tenant=tenant_a, ov_role="user", role_code="ov_user", must_change=True
        )
        team_admin_b = await _user(f"ta-b-{suffix}", tenant=tenant_b, ov_role="admin", role_code="ov_team_admin")
        member_b = await _user(f"member-b-{suffix}", tenant=tenant_b, ov_role="user", role_code="ov_user")
        if include_no_tenant:
            # 团队被删后残留 ov_team_admin 角色的账号：有权限点、无所属团队（M11 简报：计数全 0 而非 403）
            team_admin_no_tenant = await _user(f"ta-notenant-{suffix}", tenant=None, ov_role="admin", role_code="ov_team_admin")

    info = {
        "suffix": suffix,
        "tenant_a_id": tenant_a.id,
        "tenant_b_id": tenant_b.id,
        "team_admin_a": {"id": team_admin_a.id, "username": team_admin_a.username, "password": "Passw0rd!x"},
        "member_a": {"id": member_a.id, "username": member_a.username, "password": "Passw0rd!x"},
        "gate_user": {"id": gate_user.id, "username": gate_user.username, "password": "Passw0rd!x"},
        "team_admin_b": {"id": team_admin_b.id, "username": team_admin_b.username, "password": "Passw0rd!x"},
        "member_b": {"id": member_b.id, "username": member_b.username, "password": "Passw0rd!x"},
    }
    if include_no_tenant:
        info["team_admin_no_tenant"] = {
            "id": team_admin_no_tenant.id,
            "username": team_admin_no_tenant.username,
            "password": "Passw0rd!x",
        }
    return info


def make_accounts_fixture(*, login_keys: tuple[str, ...], include_no_tenant: bool):
    """工厂：生成 ``accounts`` 夹具（两团队 + 三角色账号 + 特殊账号，全部持已登录会话）。

    账号创建经 :func:`make_accounts`，会话经 ``synced_env`` 的客户端真实登录（admin +
    ``login_keys`` 逐个换头）。
    """

    @pytest.fixture(scope="module")
    def accounts(request) -> dict[str, dict]:
        """两个团队 + 三角色账号 + 特殊账号；返回用户信息与已登录会话头。"""
        env = request.getfixturevalue("synced_env")
        client = env.client
        info = asyncio.run(make_accounts(env.session_factory, include_no_tenant=include_no_tenant))
        info["admin_headers"], info["admin_token"] = login_raw(client, "admin", "admin123")
        for key in login_keys:
            headers, token = login_raw(client, info[key]["username"], info[key]["password"])
            info[f"{key}_headers"] = headers
            info[f"{key}_token"] = token
        return info

    return accounts


@pytest.fixture(autouse=True)
def mock_redis_scan_support_isolated():
    """给 mock Redis 补 ``scan_iter`` 与 ``mget``（B 形：mock 经根 conftest 的 ``Redis.from_url`` 全局 patch 取得）。

    改密 / 停用 / 登出会吊销在线会话（``OnlineService`` 按 SCAN ``access_token:*`` +
    ``mget`` 枚举）；mock 缺这两个命令时每处吊销留下一条 unawaited coroutine 的
    RuntimeWarning（``-W error`` 门禁会放大成失败），吊销本身也空转。补齐后按真实语义工作。
    包 conftest 绑定名 ``_mock_redis_scan_support``（与提炼前一致）。
    """
    from redis.asyncio import Redis

    install_redis_scan_support(Redis.from_url(settings.REDIS_URI))
    yield
