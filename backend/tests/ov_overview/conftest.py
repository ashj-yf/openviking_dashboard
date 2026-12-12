"""OV 总览插件测试包（M11）共享夹具。

搭建方式与 M9 的 ``tests/ov_rbac/conftest.py`` 同构：每个测试模块各自获得独立的应用
实例与独立的临时 SQLite 库（PG 专项跑 ``TEST_DB_NAME`` 指定的库），按真实启动顺序完成
「建表 → FA 种子导入 → 启动对账 sync_ov_rbac」；请求经 ``dependency_overrides`` 指向
本包会话工厂，认证走真实登录路径，OV 调用一律命中 M4 的 ``set_test_transport`` 测试
传输层，绝不访问真实网络。

夹具：

- ``synced_env`` / ``synced_client``：种子自举 + 启动对账一次——三角色账号与
  ``/healthz`` 探活用例的基线；
- ``accounts``：两个团队 + 三角色账号 + 无团队团队管理员 + 改密门禁账号的已登录会话。
"""

import asyncio
import os
import tempfile
import uuid
from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from alembic import command
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.pool import NullPool

from app.config.path_conf import ALEMBIC_VERSION_DIR
from app.config.setting import settings
from app.core.base_model import MappedBase
from app.core.database import create_async_engine_and_session
from app.core.dependencies import db_getter
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.plugin.module_ov_openviking.client import reset_test_transport, set_test_transport
from app.plugin.module_ov_tenant.model import Tenant
from app.plugin.module_ov_user.model import OVUserProfile
from app.scripts.initialize import InitializeData
from app.utils.password_util import PwdUtil

#: 包内统一使用的 root key（经 settings 缝钉死，测试不读真实配置）
TEST_ROOT_KEY = "ov-overview-test-root-key"

_TEST_DB_TYPE = os.getenv("TEST_DB_TYPE", "sqlite").lower()

#: SQLite 模式下每个测试模块一个独立的库文件（模块级隔离）
_DB_DIR = Path(tempfile.mkdtemp(prefix="ov_overview_test_"))

if _TEST_DB_TYPE == "postgres":
    # PG 专项：复用 TEST_DB_NAME 指定的库（每个模块夹具 drop_all + create_all 重置状态）
    def _module_db_uri(module_name: str) -> str:  # noqa: ARG001 - 与 SQLite 分支同签名
        return settings.ASYNC_DB_URI
else:
    def _module_db_uri(module_name: str) -> str:
        return f"sqlite+aiosqlite:///{(_DB_DIR / f'{module_name}.db').as_posix()}"


@pytest.fixture(autouse=True)
def _pin_ov_root_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "OPENVIKING_ROOT_KEY", TEST_ROOT_KEY)


@pytest.fixture(autouse=True)
def _ov_transport_sandbox() -> AsyncGenerator[None, None]:
    """包内所有测试默认注入 MockTransport（200 空对象），杜绝真实网络。"""
    set_test_transport(httpx.MockTransport(lambda req: httpx.Response(200, json={})))
    yield
    reset_test_transport()


@dataclass
class ModuleEnv:
    """单个测试模块独享的应用与数据库环境。"""

    client: TestClient
    engine: object
    session_factory: object


async def _bootstrap_db(engine, session_factory) -> None:  # noqa: ANN001 - 引擎/工厂类型由工厂函数给出
    """建表 → 标记 alembic head → FA 种子导入（真实 ``__init_data`` 路径）→ 重置 admin 口令为已知值。

    与 FA 空库自举路径对齐（``InitializeData.__apply_migrations``）：create_all 之后必须
    ``stamp head``——本包在共享 PG 库（``TEST_DB_NAME``）上跑，后续包的根应用 lifespan
    会执行 ``alembic upgrade head``，不 stamp 会从零跑上游迁移、撞上已裁剪模块的表而炸掉整个包。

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


def _build_app(session_factory) -> FastAPI:  # noqa: ANN001
    """构建隔离应用：真实 create_app()，请求会话指向本包的库。"""
    from app import create_app  # 延迟导入：种子导入完成后再构建应用

    app = create_app()
    app.router.lifespan_context = _package_lifespan

    async def _request_session() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session, session.begin():
            yield session

    app.dependency_overrides[db_getter] = _request_session
    return app


@pytest.fixture(scope="module")
def synced_env(request) -> Generator[ModuleEnv, None, None]:
    """种子自举 + 启动对账（sync_ov_rbac）：本包所有测试模块的基线环境。"""
    poolclass = NullPool if _TEST_DB_TYPE == "postgres" else None
    engine, session_factory = create_async_engine_and_session(
        _module_db_uri(request.module.__name__), poolclass=poolclass
    )
    asyncio.run(_bootstrap_db(engine, session_factory))

    from app.plugin.ov_rbac import sync_ov_rbac

    async def _sync() -> None:
        async with session_factory() as db, db.begin():
            await sync_ov_rbac(db)

    asyncio.run(_sync())

    app = _build_app(session_factory)
    with TestClient(app) as client:
        yield ModuleEnv(client=client, engine=engine, session_factory=session_factory)
    asyncio.run(engine.dispose())


@pytest.fixture(scope="module")
def synced_client(synced_env: ModuleEnv) -> TestClient:
    return synced_env.client


def _login_raw(client: TestClient, username: str, password: str) -> tuple[dict[str, str], str]:
    """走真实登录接口换取认证头（权限点集合由 LoginService 全链路收集）。"""
    resp = client.post("/system/auth/login", data={"username": username, "password": password})
    assert resp.status_code == 200, f"{username} 登录失败: {resp.text}"
    token = resp.json()["data"]["access_token"]
    return {"Authorization": f"Bearer {token}"}, token


async def _make_accounts(session_factory) -> dict[str, dict]:  # noqa: ANN201
    """创建两个团队 + 三角色账号 + 无团队团队管理员 + 改密门禁账号，并返回登录信息。"""
    suffix = uuid.uuid4().hex[:8]

    async with session_factory() as db, db.begin():
        tenant_a = Tenant(ov_account_id=f"acme-a-{suffix}", admin_user_id="boss-a", display_name="团队A")
        tenant_b = Tenant(ov_account_id=f"acme-b-{suffix}", admin_user_id="boss-b", display_name="团队B")
        db.add_all([tenant_a, tenant_b])
        await db.flush()

        role_map = dict((await db.execute(select(RoleModel.code, RoleModel.id))).all())
        assert "ov_team_admin" in role_map and "ov_user" in role_map, "OV 角色未播种（synced_env 需先对账）"

        async def _user(username: str, *, tenant, ov_role, role_code, must_change=False) -> UserModel:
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
        "team_admin_no_tenant": {"id": team_admin_no_tenant.id, "username": team_admin_no_tenant.username, "password": "Passw0rd!x"},
    }
    return info


@pytest.fixture(scope="module")
def accounts(synced_env: ModuleEnv) -> dict[str, dict]:
    """两个团队 + 三角色账号 + 特殊账号；返回用户信息与已登录会话头。"""
    client = synced_env.client
    info = asyncio.run(_make_accounts(synced_env.session_factory))
    info["admin_headers"], info["admin_token"] = _login_raw(client, "admin", "admin123")
    for key in ("team_admin_a", "team_admin_b", "member_a", "member_b", "gate_user", "team_admin_no_tenant"):
        headers, token = _login_raw(client, info[key]["username"], info[key]["password"])
        info[f"{key}_headers"] = headers
        info[f"{key}_token"] = token
    return info


@pytest.fixture(autouse=True)
def _mock_redis_scan_support():
    """给 mock Redis 补 ``scan_iter`` 与 ``mget``（复制 ``tests/ov_rbac/conftest.py`` 的做法）。

    改密 / 停用 / 登出会吊销在线会话（``OnlineService`` 按 SCAN ``access_token:*`` +
    ``mget`` 枚举）；mock 缺这两个命令时每处吊销留下一条 unawaited coroutine 的
    RuntimeWarning（``-W error`` 门禁会放大成失败）。mock 实例经根 conftest 的
    ``Redis.from_url`` 全局 patch 取得（与本包 lifespan 同一缝隙）。
    """
    from redis.asyncio import Redis

    redis_mock = Redis.from_url(settings.REDIS_URI)

    async def _scan_iter(match: str = "*", count: int = 100):  # noqa: ARG001 - 与 redis-py 签名一致
        prefix = str(match).replace("*", "")
        for key in await redis_mock.keys(b"*"):
            key_str = key.decode() if isinstance(key, bytes) else key
            if key_str.startswith(prefix):
                yield key_str

    async def _mget(*keys):
        return [await redis_mock.get(key) for key in keys]

    redis_mock.scan_iter = _scan_iter
    redis_mock.mget = AsyncMock(side_effect=_mget)
    yield
