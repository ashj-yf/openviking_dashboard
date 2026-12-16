"""M10.7 权限门禁：没有 ``ov:browse:view`` 的账号访问 15 个端点一律 403「无权限操作」。"""

import pytest

ENDPOINTS = [
    ("GET", "/ov_browse/skills", None),
    ("GET", "/ov_browse/skills/demo", None),
    ("GET", "/ov_browse/fs/tree?uri=viking://user/x", None),
    ("GET", "/ov_browse/fs/ls?uri=viking://user/x", None),
    ("GET", "/ov_browse/fs/stat?uri=viking://user/x", None),
    ("GET", "/ov_browse/fs/attrs?uri=viking://user/x", None),
    ("GET", "/ov_browse/content/read?uri=viking://user/x", None),
    ("GET", "/ov_browse/content/download?uri=viking://user/x", None),
    ("GET", "/ov_browse/sessions", None),
    ("GET", "/ov_browse/sessions/sess-1", None),
    ("GET", "/ov_browse/sessions/sess-1/context", None),
    ("GET", "/ov_browse/sessions/sess-1/tool-results", None),
    ("POST", "/ov_browse/search/find", {"query": "q"}),
    ("POST", "/ov_browse/search/grep", {"pattern": "p", "uri": "viking://user/x"}),
    ("POST", "/ov_browse/search/glob", {"pattern": "p", "uri": "viking://user/x"}),
]


@pytest.mark.parametrize(("method", "path", "body"), ENDPOINTS)
def test_endpoints_require_browse_view(synced_client, make_account, ov_calls, method: str, path: str, body):
    """role_code=None：不挂任何角色 → permissions 为空 → 权限点门禁 403「无权限操作」。"""
    no_permission = make_account(role_code=None)
    resp = synced_client.request(method, path, headers=no_permission.headers, json=body)
    assert resp.status_code == 403, f"{method} {path}: {resp.status_code} {resp.text[:200]}"
    assert resp.json()["msg"] == "无权限操作"
    assert ov_calls["calls"] == [], "权限点拒绝不得产生任何 OV 调用"
