"""OV 测试共享件——A 类（根应用叠加）夹具（M16 共享测试基建）。

收拢来源（对账基准见 BLUEPRINT.md §2.2）：ov_domain / ov_user / ov_credential 三包 conftest
的复制演化件。纪律：复用 FA 根 conftest 的 ``test_client`` / ``auth_headers``（session 级应用
与超管会话）；``db`` / ``make_tenant`` / ``make_user`` 直写库夹具会话与 API 请求会话不同，
SELECT 一律 ``populate_existing``；OV 调用经 M4 客户端的 ``set_test_transport`` 缝注入
MockTransport，绝不访问真实网络；一切唯一标识加 uuid 后缀（共享测试库跨用例存活）。

``ov_mock`` / ``ov_calls`` 统一取 ov_browse 富形态（多记录 query / account / user 键）：
已核实无任何用例对 call 记录做整 dict 相等断言、无 ``["body"] is None`` 断言，A 类用例只按
method / path / body / authorization 取键，多出的键对其不可见。
``make_user`` 统一取 ov_credential 超集形（``key_synced_at`` 无列默认值，显式 None 与省略
等价；ov_domain 全部调用点均带 tenant+ov_user_id，零行为差）。
"""

import json
import uuid
from collections.abc import AsyncGenerator

import httpx
import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from _ov_support.common import install_redis_scan_support
from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.database import async_db_session
from app.core.ov_crypto import encrypt_secret
from app.modules.system.user.model import UserModel
from app.plugin.module_ov_openviking.client import set_test_transport
from app.plugin.module_ov_tenant.model import Tenant
from app.plugin.module_ov_user.model import OVUserProfile
from app.utils.password_util import PwdUtil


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
    """记录全部 OV 请求；responses 队列可预置 (status, json) 或 httpx.Response。

    每个 call 记录 method / path / query（解析成 dict）/ body（JSON，解析失败落原文串）/
    authorization / account / user 头。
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
    """建一个 sys_user 行（可选带 ov_user_profile 行与密文 key）。

    - ``ov_role="admin"`` 表示团队管理员（看板角色派生为 ``team_admin``）；
    - ``ov_key`` 写入档案密文（``OV_CRYPTO_SECRET`` 加密），绝不落明文；
    - ``active=False`` 落停用（``sys_user.status=1``）；
    - OV 相关参数全缺省时不建档案行（``.env`` 超管形态）。
    """

    async def _factory(  # noqa: ANN001, ANN003
        username: str,
        password: str,
        *,
        is_superuser: bool = False,
        tenant: Tenant | None = None,
        ov_user_id: str | None = None,
        ov_role: str | None = None,
        must_change_password: bool = False,
        ov_key: str | None = None,
        active: bool = True,
        **user_kwargs,
    ) -> UserModel:
        user = UserModel(
            username=username,
            password=await PwdUtil.ahash_password(password),
            name=username,
            is_superuser=is_superuser,
            status=0 if active else 1,
            **user_kwargs,
        )
        db.add(user)
        await db.flush()
        if (
            tenant is not None
            or ov_user_id is not None
            or ov_key is not None
            or ov_role is not None
            or must_change_password
        ):
            db.add(
                OVUserProfile(
                    user_id=user.id,
                    tenant_id=tenant.id if tenant is not None else None,
                    ov_user_id=ov_user_id,
                    ov_role=ov_role,
                    ov_user_key_encrypted=encrypt_secret(ov_key) if ov_key else None,
                    key_synced_at=None,
                    must_change_password=must_change_password,
                )
            )
        await db.commit()
        await db.refresh(user)
        return user

    return _factory


@pytest.fixture
def login_headers(test_client):  # noqa: ANN001 - 夹具类型来自根 conftest
    """为直接建出的 sys_user 走真实登录接口换取认证头。"""

    def _login(username: str, password: str) -> dict[str, str]:
        resp = test_client.post("/system/auth/login", data={"username": username, "password": password})
        assert resp.status_code == 200, f"登录失败: {resp.text}"
        token = resp.json()["data"]["access_token"]
        return {"Authorization": f"Bearer {token}"}

    return _login


@pytest.fixture
def auth_factory():
    """服务层测试直接构造 ``AuthSchema``（覆盖三角色矩阵；权限点种子在 M9 才存在）。"""

    def _make(  # noqa: ANN001, ANN003
        user_id: int = 1,
        username: str = "chief",
        *,
        is_superuser: bool = False,
        ov_tenant_id: int | None = None,
        ov_role: str | None = None,
        ov_user_id: str | None = None,
        is_env_admin: bool = False,
        must_change_password: bool = False,
    ) -> AuthSchema:
        return AuthSchema(
            user=CoreUserSchema(id=user_id, username=username, is_superuser=is_superuser),
            ov_tenant_id=ov_tenant_id,
            ov_role=ov_role,
            ov_user_id=ov_user_id,
            is_env_admin=is_env_admin,
            must_change_password=must_change_password,
        )

    return _make


@pytest.fixture
def env_admin_username(monkeypatch: pytest.MonkeyPatch) -> str:
    """把 ``.env`` 超管用户名指向唯一值（超管判定按用户名，与库中行无关）。"""
    username = f"envboss-{uuid.uuid4().hex[:8]}"
    monkeypatch.setattr(settings, "FIRST_ADMIN_USERNAME", username)
    return username


@pytest.fixture(autouse=True)
def mock_redis_scan_support_root(test_client):  # noqa: ANN001 - 夹具类型来自根 conftest
    """给根 conftest 的 mock Redis 补 ``scan_iter`` 与 ``mget``（A 形：mock 取自 ``test_client.app.state.redis``）。

    会话吊销复用 FA 的 ``OnlineService.get_current_user_sessions``，其内部按 SCAN
    ``access_token:*`` + ``mget`` 枚举会话；补齐后 FA 服务函数在测试里按真实语义工作。
    包 conftest 绑定名 ``_mock_redis_scan_support``（与提炼前一致）。
    """
    install_redis_scan_support(test_client.app.state.redis)
    yield
