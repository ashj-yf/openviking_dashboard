"""browse_service 单元测试：resolve_view 视角解析与 data_client_for key 纪律。"""
import pytest

from app.core.crypto import encrypt_secret
from app.services import browse_service
from app.services.openviking.client import OVClient, OpenVikingError
from app.services.openviking.data import OVDataAPI


async def test_resolve_view_defaults_to_self(db, make_tenant, make_user):
    t = await make_tenant("acct-a")
    alice = await make_user(
        "alice", "Passw0rd!", "user", tenant=t, ov_user_id="ov-alice"
    )
    target = await browse_service.resolve_view(db, alice, None)
    assert target.id == alice.id


async def test_resolve_view_user_self_reference_explicit_id_allowed(
    db, make_tenant, make_user
):
    """F1：user 角色显式传自己的数字 id（int 形式）应放行，等同本人视角。"""
    t = await make_tenant("acct-a")
    alice = await make_user(
        "alice", "Passw0rd!", "user", tenant=t, ov_user_id="ov-alice"
    )
    target = await browse_service.resolve_view(db, alice, alice.id)
    assert target.id == alice.id


async def test_resolve_view_user_self_reference_string_id_allowed(
    db, make_tenant, make_user
):
    """F1：user 角色显式传自己的 id（str 形式，模拟 query 参数原样）同样放行。"""
    t = await make_tenant("acct-a")
    alice = await make_user(
        "alice", "Passw0rd!", "user", tenant=t, ov_user_id="ov-alice"
    )
    target = await browse_service.resolve_view(db, alice, str(alice.id))
    assert target.id == alice.id


async def test_resolve_view_user_impersonate_403(db, make_tenant, make_user):
    t = await make_tenant("acct-a")
    alice = await make_user("alice", "Passw0rd!", "user", tenant=t)
    bob = await make_user("bob", "Passw0rd!", "user", tenant=t)
    with pytest.raises(Exception) as ei:
        await browse_service.resolve_view(db, alice, bob.id)
    assert getattr(ei.value, "status_code", None) == 403


async def test_resolve_view_team_admin_same_tenant(db, make_tenant, make_user):
    t = await make_tenant("acct-a")
    ta = await make_user(
        "ta", "Passw0rd!", "team_admin", tenant=t, ov_user_id="ov-ta"
    )
    bob = await make_user("bob", "Passw0rd!", "user", tenant=t, ov_user_id="ov-bob")
    target = await browse_service.resolve_view(db, ta, bob.id)
    assert target.id == bob.id


async def test_resolve_view_team_admin_cross_tenant_403(db, make_tenant, make_user):
    t1 = await make_tenant("acct-a")
    t2 = await make_tenant("acct-b")
    ta = await make_user("ta", "Passw0rd!", "team_admin", tenant=t1)
    carol = await make_user("carol", "Passw0rd!", "user", tenant=t2)
    with pytest.raises(Exception) as ei:
        await browse_service.resolve_view(db, ta, carol.id)
    assert getattr(ei.value, "status_code", None) == 403


async def test_resolve_view_admin_any_tenant(db, make_tenant, make_user):
    t2 = await make_tenant("acct-b")
    admin = await make_user(
        "rootadmin", "Admin#12345", "admin", tenant=t2, ov_user_id="ov-root"
    )
    carol = await make_user("carol", "Passw0rd!", "user", tenant=t2, ov_user_id="ov-carol")
    target = await browse_service.resolve_view(db, admin, carol.id)
    assert target.id == carol.id


async def test_resolve_view_unknown_target_404(db, make_user):
    admin = await make_user("rootadmin", "Admin#12345", "admin")
    with pytest.raises(Exception) as ei:
        await browse_service.resolve_view(db, admin, 424242)
    assert getattr(ei.value, "status_code", None) == 404


async def test_resolve_view_inactive_target_409(db, make_tenant, make_user):
    t = await make_tenant("acct-a")
    admin = await make_user("rootadmin", "Admin#12345", "admin")
    frank = await make_user(
        "frank", "Passw0rd!", "user", tenant=t, ov_user_id="ov-f", is_active=False
    )
    with pytest.raises(Exception) as ei:
        await browse_service.resolve_view(db, admin, frank.id)
    assert getattr(ei.value, "status_code", None) == 409


async def test_resolve_view_target_without_ov_identity_409(db, make_tenant, make_user):
    t = await make_tenant("acct-a")
    admin = await make_user("rootadmin", "Admin#12345", "admin")
    erin = await make_user("erin", "Passw0rd!", "user", tenant=t)
    with pytest.raises(Exception) as ei:
        await browse_service.resolve_view(db, admin, erin.id)
    assert getattr(ei.value, "status_code", None) == 409


async def test_data_client_for_builds_user_scoped_client(db, make_tenant, make_user):
    t = await make_tenant("acct-a")
    alice = await make_user(
        "alice", "Passw0rd!", "user", tenant=t,
        ov_user_id="ov-alice", ov_key="ALICE-KEY-SECRET-0001",
    )
    data_api, _ = await browse_service.data_client_for(db, alice)
    assert isinstance(data_api, OVDataAPI)
    assert isinstance(data_api.c, OVClient)
    assert data_api.c.api_key == "ALICE-KEY-SECRET-0001"
    assert data_api.c.account == "acct-a"
    assert data_api.c.user == "ov-alice"


async def test_data_client_for_missing_key_409_no_key_in_message(db, make_tenant, make_user):
    t = await make_tenant("acct-a")
    dave = await make_user("dave", "Passw0rd!", "user", tenant=t, ov_user_id="ov-dave")
    with pytest.raises(Exception) as ei:
        await browse_service.data_client_for(db, dave)
    assert getattr(ei.value, "status_code", None) == 409
    assert "OV_KEY_MISSING" in str(ei.value.detail)
    assert getattr(dave, "ov_user_key_encrypted", None) is None


async def test_resolve_view_non_numeric_ref_404_no_username_fallback(
    db, make_tenant, make_user
):
    """F2：username 兜底已删除——非数字引用不再解析为用户，仅数字 id 语义。"""
    await make_tenant("acct-a")
    admin = await make_user("rootadmin", "Admin#12345", "admin")
    await make_user("bob", "Passw0rd!", "user", ov_user_id="ov-bob")
    with pytest.raises(Exception) as ei:
        await browse_service.resolve_view(db, admin, "bob")  # type: ignore[arg-type]
    assert getattr(ei.value, "status_code", None) == 404


async def test_decrypt_failure_raises_409_without_ciphertext(db, make_tenant, make_user):
    """密文损坏（主密钥轮换）→ 409，异常消息不得含密文或明文 key。"""
    t = await make_tenant("acct-a")
    alice = await make_user(
        "alice", "Passw0rd!", "user", tenant=t,
        ov_user_id="ov-alice", ov_key="ALICE-KEY-SECRET-0001",
    )
    # 模拟主密钥轮换后旧密文不可解
    alice.ov_user_key_encrypted = "not-a-fernet-token"
    with pytest.raises(Exception) as ei:
        await browse_service.data_client_for(db, alice)
    assert getattr(ei.value, "status_code", None) == 409
    assert "not-a-fernet-token" not in str(ei.value.detail)
    assert "ALICE" not in str(ei.value.detail)


def test_openviking_error_unchanged_bubble_semantics():
    """既有 OVClient 剥壳/错误语义未被 B1 改动（冒泡由全局 handler 映射）。"""
    exc = OpenVikingError(403, "denied", "/api/v1/skills")
    assert exc.status_code == 403
    assert exc.message == "denied"
