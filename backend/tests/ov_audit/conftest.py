"""OV 审计端点测试包（M9 #30 / #31）共享夹具。

结构复制 ``tests/ov_rbac/conftest.py``：独立应用实例 + 独立临时 SQLite 库（PG 专项用
``TEST_DB_NAME`` 指定的库），种子自举 + 启动对账一次；认证走真实登录路径；OV 调用一律
命中 M4 测试传输层。审计域的账号侧多一个「带 ov_team_admin 角色但无 OV 档案」的
无团队用户（#30 的「非超管且没有所属团队时 403」必须以持有 ``ov:audit:query`` 权限点
为前提，否则先撞权限点拒绝）。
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
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, update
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

TEST_ROOT_KEY = "ov-audit-test-root-key"

_TEST_DB_TYPE = os.getenv("TEST_DB_TYPE", "sqlite").lower()

#: SQLite 模式下每个测试模块一个独立的库文件
_DB_DIR = Path(tempfile.mkdtemp(prefix="ov_audit_test_"))

if _TEST_DB_TYPE == "postgres":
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
    set_test_transport(httpx.MockTransport(lambda req: httpx.Response(200, json={})))
    yield
    reset_test_transport()


@dataclass
class AuditEnv:
    client: TestClient
    engine: object
    session_factory: object


async def _bootstrap_db(engine, session_factory) -> None:  # noqa: ANN001
    """建表 → 标记 alembic head → FA 种子导入（对齐 FA 空库自举路径，理由见 ov_rbac 包同款注释）。"""
    async with engine.begin() as conn:
        if _TEST_DB_TYPE == "postgres":
            await conn.run_sync(MappedBase.metadata.drop_all)
        await conn.run_sync(MappedBase.metadata.create_all)
    if any(p.name != "__init__.py" for p in ALEMBIC_VERSION_DIR.glob("*.py")):
        from app.config.path_conf import BASE_DIR

        await asyncio.to_thread(command.stamp, Config(str(BASE_DIR / "alembic.ini")), "head")
    async with session_factory() as db, db.begin():
        await InitializeData()._InitializeData__init_data(db)  # noqa: SLF001 - FA 启动的真实种子导入路径
    async with session_factory() as db, db.begin():
        await db.execute(
            update(UserModel)
            .where(UserModel.username == "admin")
            .values(password=await PwdUtil.ahash_password("admin123"))
        )


@asynccontextmanager
async def _audit_lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """模块包的精简 lifespan：只接 Redis（根 conftest 已把 ``Redis.from_url`` patch 成会话级 mock）。"""
    from redis.asyncio import Redis

    app.state.redis = Redis.from_url(settings.REDIS_URI, encoding="utf-8", decode_responses=True)
    yield


@pytest.fixture(scope="module")
def audit_env(request) -> Generator[AuditEnv, None, None]:
    """独立应用 + 独立库：种子自举 + 启动对账一次。"""
    from app.plugin.ov_rbac import sync_ov_rbac

    poolclass = NullPool if _TEST_DB_TYPE == "postgres" else None
    engine, session_factory = create_async_engine_and_session(
        _module_db_uri(request.module.__name__), poolclass=poolclass
    )

    async def _setup() -> None:
        await _bootstrap_db(engine, session_factory)
        async with session_factory() as db, db.begin():
            await sync_ov_rbac(db)

    asyncio.run(_setup())
    from app import create_app  # 延迟导入：种子导入完成后再构建应用

    app = create_app()
    app.router.lifespan_context = _audit_lifespan

    async def _request_session() -> AsyncGenerator:
        async with session_factory() as session, session.begin():
            yield session

    app.dependency_overrides[db_getter] = _request_session
    with TestClient(app) as client:
        yield AuditEnv(client=client, engine=engine, session_factory=session_factory)
    asyncio.run(engine.dispose())


def _login(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post("/system/auth/login", data={"username": username, "password": password})
    assert resp.status_code == 200, f"{username} 登录失败: {resp.text}"
    return {"Authorization": f"Bearer {resp.json()['data']['access_token']}"}


@pytest.fixture(scope="module")
def audit_accounts(audit_env: AuditEnv) -> dict[str, dict]:
    """审计域账号：超管 / 团队管理员 / 普通用户（团队 A）+ 无团队非超管（持 ov_team_admin 角色）。"""
    suffix = uuid.uuid4().hex[:8]

    async def _make() -> dict[str, dict]:
        async with audit_env.session_factory() as db, db.begin():
            tenant_a = Tenant(ov_account_id=f"acme-audit-{suffix}", admin_user_id="boss", display_name="审计团队A")
            db.add(tenant_a)
            await db.flush()
            role_rows = (await db.execute(select(RoleModel.code, RoleModel.id))).all()
            role_map = dict(role_rows)
            ta = UserModel(username=f"ta-{suffix}", password=await PwdUtil.ahash_password("Passw0rd!x"), name=f"ta-{suffix}", status=0)
            member = UserModel(username=f"member-{suffix}", password=await PwdUtil.ahash_password("Passw0rd!x"), name=f"member-{suffix}", status=0)
            noteam = UserModel(username=f"noteam-{suffix}", password=await PwdUtil.ahash_password("Passw0rd!x"), name=f"noteam-{suffix}", status=0)
            db.add_all([ta, member, noteam])
            await db.flush()
            db.add(OVUserProfile(user_id=ta.id, tenant_id=tenant_a.id, ov_user_id=ta.username, ov_role="admin"))
            db.add(OVUserProfile(user_id=member.id, tenant_id=tenant_a.id, ov_user_id=member.username, ov_role="user"))
            # 无团队：不建档案行，但授予 ov_team_admin 角色（持有 ov:audit:query 权限点）
            db.add(UserRolesModel(user_id=ta.id, role_id=role_map["ov_team_admin"]))
            db.add(UserRolesModel(user_id=member.id, role_id=role_map["ov_user"]))
            db.add(UserRolesModel(user_id=noteam.id, role_id=role_map["ov_team_admin"]))
            return {
                "suffix": suffix,
                "tenant_a_id": tenant_a.id,
                "team_admin": {"id": ta.id, "username": ta.username},
                "member": {"id": member.id, "username": member.username},
                "noteam": {"id": noteam.id, "username": noteam.username},
            }

    info = asyncio.run(_make())
    client = audit_env.client
    info["admin_headers"] = _login(client, "admin", "admin123")
    info["team_admin_headers"] = _login(client, info["team_admin"]["username"], "Passw0rd!x")
    info["member_headers"] = _login(client, info["member"]["username"], "Passw0rd!x")
    info["noteam_headers"] = _login(client, info["noteam"]["username"], "Passw0rd!x")
    return info


@pytest.fixture(autouse=True)
def _mock_redis_scan_support():
    """给 mock Redis 补 ``scan_iter`` 与 ``mget``（复制 ``tests/ov_user/conftest.py`` 的做法）。

    改密 / 停用 / 登出会吊销在线会话（``OnlineService`` 按 SCAN ``access_token:*`` +
    ``mget`` 枚举）；mock 缺这两个命令时每处吊销留下一条 unawaited coroutine 的
    RuntimeWarning（``-W error`` 门禁会放大成失败），吊销本身也空转。补齐后按真实语义工作。
    mock 实例经根 conftest 的 ``Redis.from_url`` 全局 patch 取得（与本包 lifespan 同一缝隙）。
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
