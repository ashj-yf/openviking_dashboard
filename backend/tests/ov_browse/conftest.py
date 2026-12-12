"""OV 数据看板（M10）测试包共享夹具。

搭建方式与 ``tests/ov_rbac/conftest.py`` 同款（M9 已验证），M16 换装后由
``tests/_ov_support/b_support`` / ``a_support`` / ``common`` 提供（对账基准见 BLUEPRINT.md
§2.3 / §2.4）：每个测试模块一份独立的真实应用 + 独立临时 SQLite 库（PG 专项跑
``TEST_DB_NAME`` 指定的共享库，逐模块 drop_all + create_all 重置），建表 → ``stamp head``
→ FA 种子导入 → 启动对账 ``sync_ov_rbac``；请求经 ``dependency_overrides`` 指向本包会话
工厂，认证走真实登录路径；OV 调用一律命中 ``set_test_transport`` 测试传输层，绝不访问
真实网络。

与 M9 夹具的两处差异（本包扩展件，保留本地）：

- 看板账号带留存的 ``ov_user_key_encrypted``（数据面代理要解密构造客户端），
  另有按需造账号的工厂夹具（停用 / 软删 / 无 key / 不可解密 / 无权限等）；
- 操作日志落库（``app.core.router_class._write_operation_log_async``）直连全局
  ``async_db_session``，本包在 ``synced_env`` 里把它指向模块会话工厂，
  ``sys_operation_log`` 断言才与请求会话落在同一个库（SQLite 模式下两者不是同一个库）。

每个用例结束后断言进程内没有残留未关闭的 ``OVClient``（M4 ``_active_clients`` 全部关闭）。
"""

import asyncio
import gc
import uuid
from collections.abc import AsyncIterator, Callable, Generator
from dataclasses import dataclass
from typing import Any

import httpx
import pytest
from _ov_support.a_support import ov_calls, ov_mock
from _ov_support.b_support import (
    ModuleEnv,
    make_module_db_uri,
    open_isolated_env,
)
from _ov_support.b_support import (
    login_raw as _login_raw,
)
from _ov_support.b_support import (
    mock_redis_scan_support_isolated as _mock_redis_scan_support,
)
from _ov_support.common import TrackingAsyncStream, _ov_transport_sandbox, make_pin_ov_root_key
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.ov_crypto import encrypt_secret
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.plugin.module_ov_openviking import client as ov_client
from app.plugin.module_ov_tenant.model import Tenant
from app.plugin.module_ov_user.model import OVUserProfile
from app.utils.password_util import PwdUtil

__all__ = [
    "TEST_ROOT_KEY",
    "Account",
    "TrackingAsyncStream",
    "_assert_no_leaked_ov_clients",
    "_login_raw",
    "_make_accounts",
    "_mock_redis_scan_support",
    "_ov_transport_sandbox",
    "_pin_ov_root_key",
    "accounts",
    "auth_of",
    "db_session",
    "json_of",
    "make_account",
    "make_request",
    "make_stream",
    "ov_calls",
    "ov_mock",
    "synced_client",
    "synced_env",
]

TEST_ROOT_KEY = "ov-browse-test-root-key"

_module_db_uri = make_module_db_uri("ov_browse_test_")

_pin_ov_root_key = make_pin_ov_root_key(TEST_ROOT_KEY)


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


@pytest.fixture(scope="module")
def synced_env(request) -> Generator[ModuleEnv, None, None]:
    """种子自举 + 启动对账一次：本包全部用例的基线环境（每模块独立）。"""
    yield from open_isolated_env(request, module_db_uri=_module_db_uri, sync=True, redirect_oplog=True)


@pytest.fixture(scope="module")
def synced_client(synced_env: ModuleEnv) -> TestClient:
    return synced_env.client


@dataclass
class Account:
    """一个已建好的看板账号（库内行 + 登录态）。"""

    id: int
    username: str
    password: str
    tenant_id: int | None
    headers: dict[str, str]
    ov_role: str | None = None


async def _make_accounts(session_factory) -> dict:  # noqa: ANN001, ANN201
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
        # 本地未开通形态：无档案行（_user 的档案行条件不满足）、无团队（tenant_id 为空）——代看他人应 403
        # （M10 评审 Minor-2 修正：原注释称「有档案行」，实际 _user 参数全缺省不建 profile 行）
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
def db_session(synced_env: ModuleEnv) -> Callable[[], AsyncIterator]:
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


@pytest.fixture
def make_stream() -> type[TrackingAsyncStream]:
    """返回记录分块拉取与关闭状态的测试字节流类（M4 同款；M16 起共享件 ``_ov_support.common`` 提供）。"""
    return TrackingAsyncStream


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
