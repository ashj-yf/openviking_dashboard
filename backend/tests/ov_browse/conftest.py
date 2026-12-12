"""OV 数据看板（M10）测试包共享夹具。

搭建方式与 ``tests/ov_rbac/conftest.py`` 同款（M9 已验证）：每个测试模块一份独立的
真实应用 + 独立临时 SQLite 库（PG 专项跑 ``TEST_DB_NAME`` 指定的共享库，逐模块
drop_all + create_all 重置），建表 → ``stamp head`` → FA 种子导入 → 启动对账
``sync_ov_rbac``；请求经 ``dependency_overrides`` 指向本包会话工厂，认证走真实登录
路径；OV 调用一律命中 ``set_test_transport`` 测试传输层，绝不访问真实网络。

与 M9 夹具的两处差异：

- 看板账号带留存的 ``ov_user_key_encrypted``（数据面代理要解密构造客户端），
  另有按需造账号的工厂夹具（停用 / 软删 / 无 key / 不可解密 / 无权限等）；
- 操作日志落库（``app.core.router_class._write_operation_log_async``）直连全局
  ``async_db_session``，本包在 ``synced_env`` 里把它指向模块会话工厂，
  ``sys_operation_log`` 断言才与请求会话落在同一个库（SQLite 模式下两者不是同一个库）。

每个用例结束后断言进程内没有残留未关闭的 ``OVClient``（M4 ``_active_clients`` 全部关闭）。
"""

import asyncio
import gc
import json
import os
import tempfile
import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Generator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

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
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.database import create_async_engine_and_session
from app.core.dependencies import db_getter
from app.core.ov_crypto import encrypt_secret
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.plugin.module_ov_openviking import client as ov_client
from app.plugin.module_ov_openviking.client import reset_test_transport, set_test_transport
from app.plugin.module_ov_tenant.model import Tenant
from app.plugin.module_ov_user.model import OVUserProfile
from app.scripts.initialize import InitializeData
from app.utils.password_util import PwdUtil

#: 包内统一使用的 root key（经 settings 缝钉死，测试不读真实配置）
TEST_ROOT_KEY = "ov-browse-test-root-key"

_TEST_DB_TYPE = os.getenv("TEST_DB_TYPE", "sqlite").lower()

#: SQLite 模式下每个测试模块一个独立的库文件（模块级隔离）
_DB_DIR = Path(tempfile.mkdtemp(prefix="ov_browse_test_"))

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


@pytest.fixture(autouse=True)
def _assert_no_leaked_ov_clients() -> Generator[None, None, None]:
    """每个用例结束后：进程内所有存活 OVClient 的连接池必须已关闭（M10 明文纪律之外的连接纪律）。

    ``_active_clients`` 是弱引用集合：断言前必须先 ``gc.collect()`` 强制回收循环引用
    （``-W error`` 下异常链会持有帧引用，gc 时机竞争会让已正常关闭的 client 因引用
    尚未释放而被误判为泄漏）。
    """
    yield
    gc.collect()
    leaked = [
        client
        for client in list(ov_client._active_clients)  # noqa: SLF001 - 测试观察 M4 的存活集合
        if client._client is not None and not client._client.is_closed  # noqa: SLF001
    ]
    assert not leaked, f"用例结束后仍有未关闭的 OVClient: {leaked}"


@dataclass
class ModuleEnv:
    """单个测试模块独享的应用与数据库环境。"""

    client: TestClient
    engine: object
    session_factory: object


async def _bootstrap_db(engine, session_factory) -> None:  # noqa: ANN001 - 引擎/工厂类型由工厂函数给出
    """建表 → 标记 alembic head → FA 种子导入 → 重置 admin 口令（对齐 M9 包与 FA 空库自举）。"""
    async with engine.begin() as conn:
        if _TEST_DB_TYPE == "postgres":
            await conn.run_sync(MappedBase.metadata.drop_all)
        await conn.run_sync(MappedBase.metadata.create_all)
    if any(p.name != "__init__.py" for p in ALEMBIC_VERSION_DIR.glob("*.py")):
        await asyncio.to_thread(command.stamp, _alembic_config(), "head")
    async with session_factory() as db, db.begin():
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
    """模块包的精简 lifespan：只接 Redis（根 conftest 已把 ``Redis.from_url`` patch 成会话级 mock）。"""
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
    """种子自举 + 启动对账一次：本包全部用例的基线环境（每模块独立）。"""
    poolclass = NullPool if _TEST_DB_TYPE == "postgres" else None
    engine, session_factory = create_async_engine_and_session(
        _module_db_uri(request.module.__name__), poolclass=poolclass
    )
    asyncio.run(_bootstrap_db(engine, session_factory))
    app = _build_app(session_factory)

    from app.plugin.ov_rbac import sync_ov_rbac

    async def _run_sync() -> None:
        async with session_factory() as db, db.begin():
            await sync_ov_rbac(db)

    asyncio.run(_run_sync())

    # 操作日志落库（router_class._write_operation_log_async）直连全局 async_db_session：
    # 本包把它指向模块会话工厂，sys_operation_log 断言才与请求会话落在同一个库
    # （SQLite 模式下两者不是同一个库）
    import app.core.router_class as _router_class

    original_session_factory = _router_class.async_db_session
    _router_class.async_db_session = session_factory
    try:
        with TestClient(app) as client:
            yield ModuleEnv(client=client, engine=engine, session_factory=session_factory)
    finally:
        _router_class.async_db_session = original_session_factory
    asyncio.run(engine.dispose())


@pytest.fixture(scope="module")
def synced_client(synced_env: ModuleEnv) -> TestClient:
    return synced_env.client


def _login_raw(client: TestClient, username: str, password: str) -> tuple[dict[str, str], str]:
    """走真实登录接口换取认证头，并返回 access token。"""
    resp = client.post("/system/auth/login", data={"username": username, "password": password})
    assert resp.status_code == 200, f"{username} 登录失败: {resp.text}"
    token = resp.json()["data"]["access_token"]
    return {"Authorization": f"Bearer {token}"}, token


@dataclass
class Account:
    """一个已建好的看板账号（库内行 + 登录态）。"""

    id: int
    username: str
    password: str
    tenant_id: int | None
    headers: dict[str, str]
    ov_role: str | None = None


async def _make_accounts(session_factory) -> dict:  # noqa: ANN201
    """两个团队 + 三角色账号（带留存 key 密文）+ 一个无团队账号，返回登录信息。"""
    suffix = uuid.uuid4().hex[:8]

    async with session_factory() as db, db.begin():
        tenant_a = Tenant(ov_account_id=f"acme-a-{suffix}", admin_user_id="boss-a", display_name="团队A")
        tenant_b = Tenant(ov_account_id=f"acme-b-{suffix}", admin_user_id="boss-b", display_name="团队B")
        db.add_all([tenant_a, tenant_b])
        await db.flush()

        role_map = dict((await db.execute(select(RoleModel.code, RoleModel.id))).all())
        assert "ov_team_admin" in role_map and "ov_user" in role_map, "OV 角色未播种（synced_env 需先对账）"

        async def _user(
            username: str,
            *,
            tenant: Tenant | None,
            ov_role: str | None,
            role_code: str | None,
            ov_user_id: str | None = None,
            ov_key: str | None = "seeded-plain-key",
        ) -> UserModel:
            user = UserModel(
                username=username,
                password=await PwdUtil.ahash_password("Passw0rd!x"),
                name=username,
                is_superuser=False,
                status=0,
            )
            db.add(user)
            await db.flush()
            if tenant is not None or ov_role is not None or ov_user_id is not None:
                db.add(
                    OVUserProfile(
                        user_id=user.id,
                        tenant_id=tenant.id if tenant is not None else None,
                        ov_user_id=ov_user_id,
                        ov_role=ov_role,
                        ov_user_key_encrypted=encrypt_secret(ov_key) if ov_key else None,
                        must_change_password=False,
                    )
                )
            if role_code is not None:
                db.add(UserRolesModel(user_id=user.id, role_id=role_map[role_code]))
            return user

        team_admin_a = await _user(
            f"ta-{suffix}", tenant=tenant_a, ov_role="admin", role_code="ov_team_admin", ov_user_id=f"ovu-ta-{suffix}"
        )
        member_a = await _user(
            f"member-{suffix}", tenant=tenant_a, ov_role="user", role_code="ov_user", ov_user_id=f"ovu-ma-{suffix}"
        )
        team_admin_b = await _user(
            f"ta-b-{suffix}", tenant=tenant_b, ov_role="admin", role_code="ov_team_admin", ov_user_id=f"ovu-tab-{suffix}"
        )
        member_b = await _user(
            f"member-b-{suffix}", tenant=tenant_b, ov_role="user", role_code="ov_user", ov_user_id=f"ovu-mb-{suffix}"
        )
        # 两段式开通形态：有档案行、无团队（tenant_id 为空），指向他人应 403
        no_team = await _user(f"noteam-{suffix}", tenant=None, ov_role=None, role_code="ov_user")

    info: dict = {
        "suffix": suffix,
        "tenant_a_id": tenant_a.id,
        "tenant_b_id": tenant_b.id,
        "team_admin_a": {"id": team_admin_a.id, "username": team_admin_a.username, "password": "Passw0rd!x", "tenant_id": tenant_a.id, "ov_role": "admin"},
        "member_a": {"id": member_a.id, "username": member_a.username, "password": "Passw0rd!x", "tenant_id": tenant_a.id, "ov_role": "user"},
        "team_admin_b": {"id": team_admin_b.id, "username": team_admin_b.username, "password": "Passw0rd!x", "tenant_id": tenant_b.id, "ov_role": "admin"},
        "member_b": {"id": member_b.id, "username": member_b.username, "password": "Passw0rd!x", "tenant_id": tenant_b.id, "ov_role": "user"},
        "no_team_user": {"id": no_team.id, "username": no_team.username, "password": "Passw0rd!x", "tenant_id": None, "ov_role": None},
    }
    return info


@pytest.fixture(scope="module")
def accounts(synced_env: ModuleEnv) -> dict[str, Account]:
    """两个团队 + 三角色账号（带 key）+ 无团队账号；全部持已登录会话。

    ``admin`` 是 FA 种子超管：无 OV 档案行（.env 超管形态）。
    """
    client = synced_env.client
    info = asyncio.run(_make_accounts(synced_env.session_factory))
    result: dict[str, Account] = {}
    admin_id = asyncio.run(_admin_id(synced_env.session_factory))
    result["admin"] = Account(
        id=admin_id, username="admin", password="admin123", tenant_id=None,
        headers=_login_raw(client, "admin", "admin123")[0],
    )
    for key in ("team_admin_a", "member_a", "team_admin_b", "member_b", "no_team_user"):
        row = info[key]
        result[key] = Account(
            id=row["id"], username=row["username"], password=row["password"], tenant_id=row["tenant_id"],
            headers=_login_raw(client, row["username"], row["password"])[0], ov_role=row["ov_role"],
        )
    return result


async def _admin_id(session_factory) -> int:
    async with session_factory() as db:
        return (await db.scalars(select(UserModel.id).where(UserModel.username == "admin"))).one()


@pytest.fixture
def db_session(synced_env: ModuleEnv) -> Callable[[], AsyncSession]:
    """断言用直连会话工厂（调用方自行 ``async with``）。"""
    return synced_env.session_factory


# ---------------------------------------------------------------------------
# 按需造账号
# ---------------------------------------------------------------------------


# make_account 的 ov_user_id 缺省哨兵：None 表示「档案行不写 ov_user_id」
_AUTO_OV_USER_ID = object()


@pytest.fixture
def make_account(synced_env: ModuleEnv) -> Callable[..., Account]:
    """在模块库中按需建账号并登录，返回 :class:`Account`。

    - ``with_tenant``: True（缺省）新建一个团队并挂到档案行；``tenant_account_id``
      指定该团队的 ``ov_account_id``（传空串构造「团队没有 ov_account_id」）；
    - ``ov_user_id``: 传 ``None`` 时档案行不写 ov_user_id（未绑 OV 身份）；缺省自动生成；
    - ``ov_key``: 缺省托管一把可解密的 key；None 不托管；``"garbage"`` 落不可解密密文；
    - ``ov_role`` / ``role_code``: OV 侧角色与 FA 角色编码；``role_code=None`` 不挂角色
      （permissions 为空 → 权限点 403「无权限操作」）；
    - ``active`` / ``deleted``: 停用 / 软删（两者都跳过登录：登录链路会直接拒绝）；
    - ``profile``: False 不建档案行。
    """
    suffix = uuid.uuid4().hex[:8]

    def _make(  # noqa: ANN202, ANN003
        *,
        with_tenant: bool = True,
        tenant_account_id: str | None = None,
        ov_role: str | None = "user",
        role_code: str | None = "ov_user",
        ov_user_id: Any = _AUTO_OV_USER_ID,
        ov_key: str | None = "factory-plain-key",
        active: bool = True,
        deleted: bool = False,
        profile: bool = True,
    ) -> Account:
        username = f"m10-{suffix}"
        if ov_user_id is _AUTO_OV_USER_ID:
            ov_user_id = f"ovu-x-{uuid.uuid4().hex[:6]}"

        async def _run() -> tuple[int, int | None]:
            async with synced_env.session_factory() as db, db.begin():
                tenant_id: int | None = None
                if with_tenant:
                    tenant_row = Tenant(
                        ov_account_id=(
                            tenant_account_id if tenant_account_id is not None else f"acme-x-{uuid.uuid4().hex[:10]}"
                        ),
                        admin_user_id="boss-x",
                        display_name="工厂团队",
                    )
                    db.add(tenant_row)
                    await db.flush()
                    tenant_id = tenant_row.id
                user = UserModel(
                    username=username,
                    password=await PwdUtil.ahash_password("Passw0rd!x"),
                    name=username,
                    is_superuser=False,
                    status=0 if active else 1,
                    is_deleted=deleted,
                )
                db.add(user)
                await db.flush()
                if profile:
                    if ov_key == "garbage":
                        # 不可解密形态：落一段非 Fernet 令牌的字符串（decrypt_secret 抛 ValueError）
                        stored_key: str | None = f"not-a-fernet-token-{uuid.uuid4().hex[:12]}"
                    else:
                        stored_key = encrypt_secret(ov_key) if ov_key else None
                    db.add(
                        OVUserProfile(
                            user_id=user.id,
                            tenant_id=tenant_id,
                            ov_user_id=ov_user_id,
                            ov_role=ov_role,
                            ov_user_key_encrypted=stored_key,
                            must_change_password=False,
                        )
                    )
                if role_code is not None:
                    role_map = dict((await db.execute(select(RoleModel.code, RoleModel.id))).all())
                    db.add(UserRolesModel(user_id=user.id, role_id=role_map[role_code]))
                return user.id, tenant_id

        user_id, tenant_id = asyncio.run(_run())
        headers: dict[str, str] = {}
        if active and not deleted:
            headers, _ = _login_raw(synced_env.client, username, "Passw0rd!x")
        return Account(
            id=user_id, username=username, password="Passw0rd!x", tenant_id=tenant_id,
            headers=headers, ov_role=ov_role,
        )

    return _make


# ---------------------------------------------------------------------------
# OV 传输层记录
# ---------------------------------------------------------------------------


@pytest.fixture
def ov_mock() -> dict:
    """OV transport 缝夹具：holder["handler"] 接管全部 OV 请求。"""
    holder: dict = {}
    set_test_transport(httpx.MockTransport(lambda req: holder["handler"](req)))
    yield holder


@pytest.fixture
def ov_calls(ov_mock) -> dict:
    """记录全部 OV 请求；responses 队列可预置 (status, json) 或 httpx.Response。

    每个 call 记录 method / path / query（解析成 dict）/ body（JSON）/ headers。
    """
    calls: list[dict] = []
    responses: list = []

    def _handler(req: httpx.Request) -> httpx.Response:
        from urllib.parse import parse_qsl

        body = None
        if req.content:
            try:
                body = json.loads(req.content)
            except Exception:  # noqa: BLE001 - 测试记录容错
                body = req.content.decode("utf-8", errors="replace")
        calls.append(
            {
                "method": req.method,
                "path": req.url.path,
                "query": dict(parse_qsl(req.url.query.decode())),
                "body": body,
                "authorization": req.headers.get("authorization", ""),
                "account": req.headers.get("x-openviking-account", ""),
                "user": req.headers.get("x-openviking-user", ""),
            }
        )
        if responses:
            item = responses.pop(0)
            return item if isinstance(item, httpx.Response) else httpx.Response(item[0], json=item[1])
        return httpx.Response(200, json={})

    ov_mock["handler"] = _handler
    return {"calls": calls, "responses": responses}


@pytest.fixture
def make_stream() -> type["TrackingAsyncStream"]:
    """返回记录分块拉取与关闭状态的测试字节流类（M4 同款）。"""
    return TrackingAsyncStream


class TrackingAsyncStream(httpx.AsyncByteStream):
    """记录分块拉取次数与关闭状态的测试字节流，用于断言零整包预缓冲（M4 同款）。"""

    def __init__(
        self,
        chunks: list[bytes],
        *,
        fail_after: int | None = None,
        error: Exception | None = None,
    ) -> None:
        self._chunks = chunks
        self._fail_after = fail_after
        self._error = error
        self.yielded = 0
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for idx, chunk in enumerate(self._chunks):
            if self._fail_after is not None and idx >= self._fail_after:
                assert self._error is not None
                raise self._error
            self.yielded += 1
            yield chunk

    async def aclose(self) -> None:
        self.closed = True


def make_request(path: str = "/ov_browse/content/download", ip: str = "10.9.8.7"):
    """构造服务层直测用的最小 ``Request``（audit 的 endpoint 与 ip 来源）。"""
    from starlette.requests import Request

    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": [(b"host", b"testserver")],
        "client": (ip, 12345),
        "server": ("testserver", 80),
    }
    return Request(scope)


def auth_of(account: Account, *, is_superuser: bool | None = None) -> AuthSchema:
    """按 :class:`Account` 构造服务层直测用的 ``AuthSchema``。"""
    return AuthSchema(
        user=CoreUserSchema(
            id=account.id,
            username=account.username,
            is_superuser=account.username == "admin" if is_superuser is None else is_superuser,
        ),
        ov_tenant_id=account.tenant_id,
        ov_role=account.ov_role,
        ov_user_id=None,
    )


def json_of(response: httpx.Response) -> dict:
    """解析响应 JSON（信封断言辅助）。"""
    assert response.headers.get("content-type", "").startswith("application/json"), response.text[:300]
    return response.json()
