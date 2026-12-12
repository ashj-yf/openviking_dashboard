"""M10.1 视角解析：resolve_view 规则矩阵（HTTP 级正反用例）。

M10.1 表格逐行覆盖：
- ``as_user_id`` 为空或等于本人 id → 本人；
- 超管指向他人 → 任意用户；
- 非超管且没有所属团队指向他人 → 403「普通用户仅可查看本人数据」；
- 非超管有团队、目标不在本团队 → 403「账户管理员仅可代看本团队成员」；
- 普通用户（有团队）指向他人 → 403「普通用户仅可查看本人数据」（user 仅本人，红线 #4）；
- 目标不存在 → 404；目标停用 / 软删 → 409「目标账号已停用…」；
- 目标无团队 / 无 ov_user_id / 团队无 ov_account_id → 409「该账号未绑定 OpenViking 身份」；
- 显式自指等同本人；非数字 / 小于 1 的 ``as_user_id`` → 422（FastAPI 层拦截）。
"""

import pytest

from tests.ov_browse.conftest import json_of

OK_MSG_FORBIDDEN_USER = "普通用户仅可查看本人数据"
MSG_FORBIDDEN_TEAM = "账户管理员仅可代看本团队成员"
MSG_NOT_FOUND = "目标用户不存在"
MSG_DISABLED = "目标账号已停用，无可用 OV 身份"
MSG_NO_IDENTITY = "该账号未绑定 OpenViking 身份"


def get_sessions(client, headers: dict, query: str = ""):
    return client.get(f"/ov_browse/sessions{query}", headers=headers)


def test_self_view_without_param_ok(synced_client, accounts, ov_calls):
    ov_calls["responses"].append((200, {"status": "ok", "result": {"items": []}}))
    resp = get_sessions(synced_client, accounts["member_a"].headers)
    assert resp.status_code == 200
    body = json_of(resp)
    assert body["code"] == 0 and body["success"] is True
    assert body["data"] == {"items": []}


def test_explicit_self_id_equals_self(synced_client, accounts, ov_calls):
    ov_calls["responses"].append((200, {"status": "ok", "result": {"self": True}}))
    resp = get_sessions(synced_client, accounts["member_a"].headers, f"?as_user_id={accounts['member_a'].id}")
    assert resp.status_code == 200
    assert json_of(resp)["data"] == {"self": True}


def test_superuser_sees_any_user(synced_client, accounts, ov_calls):
    ov_calls["responses"].append((200, {"status": "ok", "result": {"any": "user"}}))
    resp = get_sessions(synced_client, accounts["admin"].headers, f"?as_user_id={accounts['member_b'].id}")
    assert resp.status_code == 200
    assert json_of(resp)["data"] == {"any": "user"}


def test_team_admin_views_own_team_member(synced_client, accounts, ov_calls):
    ov_calls["responses"].append((200, {"status": "ok", "result": {}}))
    resp = get_sessions(synced_client, accounts["team_admin_a"].headers, f"?as_user_id={accounts['member_a'].id}")
    assert resp.status_code == 200


def test_no_team_user_impersonating_forbidden(synced_client, accounts, make_account, ov_calls):
    target = make_account()  # 与发起者无瓜葛的普通团队用户
    resp = get_sessions(synced_client, accounts["no_team_user"].headers, f"?as_user_id={target.id}")
    assert resp.status_code == 403
    assert json_of(resp)["msg"] == OK_MSG_FORBIDDEN_USER


def test_team_admin_cross_team_forbidden(synced_client, accounts):
    resp = get_sessions(synced_client, accounts["team_admin_a"].headers, f"?as_user_id={accounts['member_b'].id}")
    assert resp.status_code == 403
    assert json_of(resp)["msg"] == MSG_FORBIDDEN_TEAM


def test_user_impersonating_other_forbidden(synced_client, accounts):
    resp = get_sessions(synced_client, accounts["member_a"].headers, f"?as_user_id={accounts['member_b'].id}")
    assert resp.status_code == 403
    assert json_of(resp)["msg"] == OK_MSG_FORBIDDEN_USER


def test_user_impersonating_same_team_member_forbidden(synced_client, accounts):
    """红线 #4：user 仅本人——同团队成员也不行。"""
    resp = get_sessions(synced_client, accounts["member_a"].headers, f"?as_user_id={accounts['team_admin_a'].id}")
    assert resp.status_code == 403
    assert json_of(resp)["msg"] == OK_MSG_FORBIDDEN_USER


def test_missing_target_404(synced_client, accounts):
    resp = get_sessions(synced_client, accounts["admin"].headers, "?as_user_id=99999999")
    assert resp.status_code == 404
    assert json_of(resp)["msg"] == MSG_NOT_FOUND


def test_disabled_target_409(synced_client, accounts, make_account, ov_calls):
    target = make_account(active=False)
    resp = get_sessions(synced_client, accounts["admin"].headers, f"?as_user_id={target.id}")
    assert resp.status_code == 409
    assert json_of(resp)["msg"] == MSG_DISABLED


def test_soft_deleted_target_409(synced_client, accounts, make_account, ov_calls):
    target = make_account(deleted=True)
    resp = get_sessions(synced_client, accounts["admin"].headers, f"?as_user_id={target.id}")
    assert resp.status_code == 409
    assert json_of(resp)["msg"] == MSG_DISABLED


def test_target_without_ov_user_id_409(synced_client, accounts, make_account):
    target = make_account(ov_user_id=None)
    resp = get_sessions(synced_client, accounts["admin"].headers, f"?as_user_id={target.id}")
    assert resp.status_code == 409
    assert json_of(resp)["msg"] == MSG_NO_IDENTITY


def test_target_without_tenant_409(synced_client, accounts, make_account):
    target = make_account(with_tenant=False)
    resp = get_sessions(synced_client, accounts["admin"].headers, f"?as_user_id={target.id}")
    assert resp.status_code == 409
    assert json_of(resp)["msg"] == MSG_NO_IDENTITY


def test_target_tenant_without_ov_account_id_409(synced_client, accounts, make_account):
    target = make_account(tenant_account_id="")
    resp = get_sessions(synced_client, accounts["admin"].headers, f"?as_user_id={target.id}")
    assert resp.status_code == 409
    assert json_of(resp)["msg"] == MSG_NO_IDENTITY


def test_env_admin_self_view_409_no_identity(synced_client, accounts):
    """平台管理员本人无 OV 身份：不带 as_user_id 时 409「该账号未绑定 OpenViking 身份」。"""
    resp = get_sessions(synced_client, accounts["admin"].headers)
    assert resp.status_code == 409
    assert json_of(resp)["msg"] == MSG_NO_IDENTITY


def test_non_numeric_as_user_id_422(synced_client, accounts):
    resp = get_sessions(synced_client, accounts["admin"].headers, "?as_user_id=abc")
    assert resp.status_code == 422


def test_zero_as_user_id_422(synced_client, accounts):
    """Query(ge=1)：0 与负数在 FastAPI 层 422，不进入服务层。"""
    resp = get_sessions(synced_client, accounts["admin"].headers, "?as_user_id=0")
    assert resp.status_code == 422
    resp = get_sessions(synced_client, accounts["admin"].headers, "?as_user_id=-3")
    assert resp.status_code == 422


@pytest.mark.parametrize(
    ("actor", "target_key", "expected"),
    [
        ("admin", "member_a", 200),
        ("admin", "team_admin_a", 200),
        ("team_admin_a", "member_a", 200),
        ("team_admin_a", "member_b", 403),
        ("member_a", "member_a", 200),
        ("member_a", "member_b", 403),
    ],
)
def test_view_resolution_matrix(synced_client, accounts, ov_calls, actor: str, target_key: str, expected: int):
    """放行/拒绝矩阵速览（详细文案断言在上方专项用例）。"""
    ov_calls["responses"].append((200, {"status": "ok", "result": {}}))
    resp = get_sessions(synced_client, accounts[actor].headers, f"?as_user_id={accounts[target_key].id}")
    assert resp.status_code == expected
