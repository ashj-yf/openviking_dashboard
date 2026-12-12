"""OV 领域测试包（M5）共享夹具。

- 复用 FA 根 conftest 的 ``test_client`` / ``auth_headers``（session 级应用与超管会话）；
- ``db`` / ``make_tenant`` / ``make_user``：直接写库的夹具会话；与 API 请求会话不是同一个
  session，SELECT 一律 ``populate_existing``，避免夹具旧副本掩盖请求侧已提交的变更；
- ``ov_mock`` / ``ov_calls``：经 M4 客户端的 ``set_test_transport`` 缝注入 MockTransport，
  不访问真实网络；请求记录与响应队列用法与现网旧 conftest 一致；
- 包内默认注入一个固定的 ``OPENVIKING_ROOT_KEY``，并在每个测试前后清掉
  ``app.state`` 上的 OV root client 单例（单例的创建时机由各测试自行控制）。
"""

import json
import uuid
from collections.abc import AsyncGenerator

import httpx
import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config.setting import settings
from app.core.database import async_db_session
from app.modules.system.user.model import UserModel
from app.plugin.module_ov_openviking.client import reset_test_transport, set_test_transport
from app.plugin.module_ov_tenant.model import Tenant
from app.plugin.module_ov_user.model import OVUserProfile
from app.utils.password_util import PwdUtil

#: 包内统一使用的 root key（经 settings 缝钉死，测试不读真实配置）
TEST_ROOT_KEY = "ov-domain-test-root-key"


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
def _ov_root_client_sandbox(test_client):  # noqa: ANN001 - 夹具类型来自根 conftest
    """每个测试前后清掉 app.state 上的 OV root client 单例。"""
    from app.plugin.module_ov_openviking.dep import pop_root_client_singleton

    pop_root_client_singleton(test_client.app)
    yield
    pop_root_client_singleton(test_client.app)


@pytest.fixture
async def db() -> AsyncGenerator[AsyncSession, None]:
    """直接写库的夹具会话（与 API 请求会话不同；SELECT 一律 populate_existing）。

    PostgreSQL 下不能复用应用共享引擎：asyncpg 连接绑定创建它的事件循环，而
    pytest-asyncio 每个测试一个新循环，共享池里 TestClient Portal 循环建的连接
    会报 "Future attached to a different loop"。与仓库既有 PG 集成测试同款处理：
    夹具私有 NullPool 引擎（每会话新连接、随当前循环创建），用完即弃。
    SQLite 的 aiosqlite 连接经工作线程中转、与事件循环解耦，直接复用共享引擎
    （保留外键/WAL/busy_timeout 的连接级 PRAGMA 行为）。
    """
    if settings.DATABASE_TYPE == "postgres":
        from sqlalchemy.pool import NullPool

        engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
        session_factory = async_sessionmaker(
            engine,
            autocommit=settings.AUTOCOMMIT,
            autoflush=settings.AUTOFLUSH if settings.AUTOFETCH is None else settings.AUTOFETCH,
            expire_on_commit=settings.EXPIRE_ON_COMMIT,
            class_=AsyncSession,
        )
    else:
        engine = None
        session_factory = async_db_session
    async with session_factory() as session:

        @event.listens_for(session.sync_session, "do_orm_execute")
        def _populate_existing(orm_execute_state) -> None:  # noqa: ANN001 - SQLAlchemy 事件签名
            if (
                orm_execute_state.is_select
                and not orm_execute_state.is_column_load
                and not orm_execute_state.is_relationship_load
            ):
                orm_execute_state.statement = orm_execute_state.statement.execution_options(populate_existing=True)

        yield session
    if engine is not None:
        await engine.dispose()


@pytest.fixture
def ov_mock(_ov_transport_sandbox) -> dict:
    """OV transport 缝夹具：holder["handler"] 接管全部 OV 请求。"""
    holder: dict = {}
    set_test_transport(httpx.MockTransport(lambda req: holder["handler"](req)))
    yield holder


@pytest.fixture
def ov_calls(ov_mock) -> dict:
    """记录全部 OV 请求；responses 队列可预置 (status, json) 或 httpx.Response。"""
    calls: list[dict] = []
    responses: list = []

    def _handler(req: httpx.Request) -> httpx.Response:
        try:
            body = json.loads(req.content) if req.content else None
        except Exception:
            body = None
        calls.append(
            {
                "method": req.method,
                "path": req.url.path,
                "body": body,
                "authorization": req.headers.get("authorization", ""),
            }
        )
        if responses:
            item = responses.pop(0)
            return item if isinstance(item, httpx.Response) else httpx.Response(item[0], json=item[1])
        return httpx.Response(200, json={})

    ov_mock["handler"] = _handler
    return {"calls": calls, "responses": responses}


@pytest.fixture
async def make_tenant(db: AsyncSession):
    """建一个本地 tenant 行；account_id 缺省时生成唯一值，避免共享库跨测试冲突。"""

    async def _factory(ov_account_id: str | None = None, **kwargs) -> Tenant:  # noqa: ANN001, ANN003
        tenant = Tenant(
            ov_account_id=ov_account_id or f"acme-{uuid.uuid4().hex[:10]}",
            admin_user_id=kwargs.pop("admin_user_id", "boss"),
            **kwargs,
        )
        db.add(tenant)
        await db.commit()
        await db.refresh(tenant)
        return tenant

    return _factory


@pytest.fixture
async def make_user(db: AsyncSession):
    """建一个 sys_user 行（可选带 ov_user_profile 行）。"""

    async def _factory(
        username: str,
        password: str,
        *,
        is_superuser: bool = False,
        tenant: Tenant | None = None,
        ov_user_id: str | None = None,
        ov_role: str | None = None,
        must_change_password: bool = False,
        **user_kwargs,
    ) -> UserModel:
        user = UserModel(
            username=username,
            password=await PwdUtil.ahash_password(password),
            name=username,
            is_superuser=is_superuser,
            status=0,
            **user_kwargs,
        )
        db.add(user)
        await db.flush()
        if tenant is not None or ov_user_id is not None:
            db.add(
                OVUserProfile(
                    user_id=user.id,
                    tenant_id=tenant.id if tenant is not None else None,
                    ov_user_id=ov_user_id,
                    ov_role=ov_role,
                    must_change_password=must_change_password,
                )
            )
        await db.commit()
        await db.refresh(user)
        return user

    return _factory


@pytest.fixture
def login_headers(test_client):  # noqa: ANN001 - 夹具类型来自根 conftest
    """为直接建出的 sys_user 走真实登录接口换取认证头（无角色的普通用户）。"""

    def _login(username: str, password: str) -> dict[str, str]:
        resp = test_client.post("/system/auth/login", data={"username": username, "password": password})
        assert resp.status_code == 200, f"登录失败: {resp.text}"
        token = resp.json()["data"]["access_token"]
        return {"Authorization": f"Bearer {token}"}

    return _login
