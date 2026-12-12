"""OV 凭证域测试包（M7）共享夹具。

与 ``tests/ov_user`` 同一套纪律（M6 报告 §8-8）：复用根 conftest 的 ``test_client`` /
``auth_headers``（session 级应用与超管会话）；``db`` / ``make_tenant`` / ``make_user`` 直写库
夹具会话与 API 请求会话不同，SELECT 一律 ``populate_existing``；OV 调用经 M4 客户端的
``set_test_transport`` 缝注入 MockTransport，绝不访问真实网络；一切唯一标识加 uuid 后缀
（共享测试库跨用例存活）。

本包取舍：

- 生命周期用例含改密 / 停用（会话吊销），复制 ``tests/ov_user/conftest.py::
  _mock_redis_scan_support``（根 mock Redis 缺 ``scan_iter`` / ``mget`` 时吊销会空转）；
- 三角色矩阵经 ``auth_factory`` 直接构造 ``AuthSchema``（M9 播种前非超管过不了 FA 权限点门禁）；
- 服务层重签用 ``admin_fake``（只记录 ``regenerate_key`` 的假件）；
- ``.env`` 超管守卫用例需要 ``env_admin_username`` 用户名缝，一并复制。
"""

import json
import uuid
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.database import async_db_session
from app.core.ov_crypto import encrypt_secret
from app.modules.system.user.model import UserModel
from app.plugin.module_ov_openviking.client import reset_test_transport, set_test_transport
from app.plugin.module_ov_tenant.model import Tenant
from app.plugin.module_ov_user.model import OVUserProfile
from app.utils.password_util import PwdUtil

#: 包内统一使用的 root key（经 settings 缝钉死，测试不读真实配置）
TEST_ROOT_KEY = "ov-user-test-root-key"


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

    PostgreSQL 下夹具私有 NullPool 引擎（连接绑定事件循环，见 ov_domain/conftest.py 注释）；
    SQLite 复用共享引擎以保留 PRAGMA 行为。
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
    """建一个 sys_user 行（可选带 ov_user_profile 行与密文 key）。

    - ``ov_role="admin"`` 表示团队管理员（看板角色派生为 ``team_admin``）；
    - ``ov_key`` 写入档案密文（``OV_CRYPTO_SECRET`` 加密），绝不落明文；
    - ``active=False`` 落停用（``sys_user.status=1``）；
    - 四项 OV 相关参数全缺省时不建档案行（``.env`` 超管形态）。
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
def _mock_redis_scan_support(test_client):  # noqa: ANN001 - 夹具类型来自根 conftest
    """给根 conftest 的 mock Redis 补 ``scan_iter`` 与 ``mget``（复制 ``tests/ov_user/conftest.py``）。

    生命周期用例的改密 / 停用会吊销在线会话（``OnlineService`` 按 SCAN ``access_token:*`` +
    ``mget`` 枚举）；mock 缺这两个命令时扫描静默返回空列表、吊销空转，用例里的「旧令牌 401」
    断言就会落空。补齐后 FA 服务函数在测试里按真实语义工作。
    """
    redis_mock = test_client.app.state.redis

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


class _AdminAPI:
    """OVAdminAPI 假件（凭证域只需要 ``regenerate_key``）：按队列回放响应，记录全部调用。"""

    def __init__(self, responses=None) -> None:  # noqa: ANN001
        self.responses = list(responses or [])
        self.calls: list[tuple] = []

    async def regenerate_key(self, account_id, user_id, *, seed=None):  # noqa: ANN001, ANN201
        self.calls.append(("key", account_id, user_id, seed))
        value = self.responses.pop(0)
        if isinstance(value, Exception):
            raise value
        return value


@pytest.fixture
def admin_fake() -> _AdminAPI:
    return _AdminAPI()
