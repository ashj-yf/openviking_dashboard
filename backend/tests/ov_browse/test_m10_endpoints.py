"""M10.5 端点契约：15 个操作的路径、方法、query 与请求体字段逐项对账。

断言测试传输层收到的 OV 请求与 M10.5 表格一致；成功响应是 ``ResponseSchema`` 信封
（``code == 0``、``success`` 为真、``data`` 等于 OV 返回的内层结果）；
``content/read`` 兼容裸字符串与对象两种返回。
"""

import httpx
import pytest

from tests.ov_browse.conftest import json_of

URI = "viking://user/x/file.txt"


def test_skills_list(synced_client, accounts, ov_calls):
    ov_calls["responses"].append((200, {"status": "ok", "result": [{"name": "demo"}]}))
    resp = synced_client.get("/ov_browse/skills?node_limit=5", headers=accounts["member_a"].headers)
    assert resp.status_code == 200
    call = ov_calls["calls"][0]
    assert (call["method"], call["path"], call["query"]) == ("GET", "/api/v1/skills", {"node_limit": "5"})
    assert json_of(resp)["data"] == [{"name": "demo"}]


def test_skills_list_without_node_limit(synced_client, accounts, ov_calls):
    resp = synced_client.get("/ov_browse/skills", headers=accounts["member_a"].headers)
    assert resp.status_code == 200
    assert ov_calls["calls"][0]["query"] == {}


def test_skill_detail_all_flags(synced_client, accounts, ov_calls):
    resp = synced_client.get(
        "/ov_browse/skills/demo?include_content=true&include_files=true&include_source=true&level=3",
        headers=accounts["member_a"].headers,
    )
    assert resp.status_code == 200
    call = ov_calls["calls"][0]
    assert call["method"] == "GET" and call["path"] == "/api/v1/skills/demo"
    assert call["query"] == {
        "include_content": "true",
        "include_files": "true",
        "include_source": "true",
        "level": "3",
    }


def test_skill_detail_defaults_send_no_flags(synced_client, accounts, ov_calls):
    resp = synced_client.get("/ov_browse/skills/demo", headers=accounts["member_a"].headers)
    assert resp.status_code == 200
    assert ov_calls["calls"][0]["query"] == {}


def test_fs_tree(synced_client, accounts, ov_calls):
    resp = synced_client.get(
        f"/ov_browse/fs/tree?uri={URI}&level_limit=3", headers=accounts["member_a"].headers
    )
    assert resp.status_code == 200
    call = ov_calls["calls"][0]
    assert (call["method"], call["path"]) == ("GET", "/api/v1/fs/tree")
    assert call["query"] == {"uri": URI, "level_limit": "3"}


def test_fs_tree_default_level_limit(synced_client, accounts, ov_calls):
    resp = synced_client.get(f"/ov_browse/fs/tree?uri={URI}", headers=accounts["member_a"].headers)
    assert resp.status_code == 200
    assert ov_calls["calls"][0]["query"] == {"uri": URI, "level_limit": "2"}


@pytest.mark.parametrize("endpoint", ["fs/ls", "fs/stat", "fs/attrs"])
def test_fs_simple_reads(synced_client, accounts, ov_calls, endpoint: str):
    resp = synced_client.get(f"/ov_browse/{endpoint}?uri={URI}", headers=accounts["member_a"].headers)
    assert resp.status_code == 200
    call = ov_calls["calls"][0]
    assert (call["method"], call["path"]) == ("GET", f"/api/v1/{endpoint}")
    assert call["query"] == {"uri": URI}


def test_content_read_all_params(synced_client, accounts, ov_calls):
    ov_calls["responses"].append((200, {"status": "ok", "result": {"content": "abc"}}))
    resp = synced_client.get(
        f"/ov_browse/content/read?uri={URI}&offset=10&limit=20&raw=true",
        headers=accounts["member_a"].headers,
    )
    assert resp.status_code == 200
    call = ov_calls["calls"][0]
    assert (call["method"], call["path"]) == ("GET", "/api/v1/content/read")
    assert call["query"] == {"uri": URI, "offset": "10", "limit": "20", "raw": "true"}
    assert json_of(resp)["data"] == {"content": "abc"}


def test_content_read_bare_string_result(synced_client, accounts, ov_calls):
    """0042093：content/read 兼容裸字符串返回（信封 data 原样携带）。"""
    ov_calls["responses"].append((200, {"status": "ok", "result": "plain text body"}))
    resp = synced_client.get(f"/ov_browse/content/read?uri={URI}", headers=accounts["member_a"].headers)
    assert resp.status_code == 200
    assert json_of(resp)["data"] == "plain text body"


def test_content_download_uses_stream_path(synced_client, accounts, ov_calls, make_stream):
    """下载走 ``client.stream()`` 真流式；OV 请求与 query 一致。"""
    ov_calls["responses"].append(
        httpx.Response(200, headers={"content-type": "text/plain"}, stream=make_stream([b"data"]))
    )
    resp = synced_client.get(f"/ov_browse/content/download?uri={URI}", headers=accounts["member_a"].headers)
    assert resp.status_code == 200
    call = ov_calls["calls"][0]
    assert (call["method"], call["path"]) == ("GET", "/api/v1/content/download")
    assert call["query"] == {"uri": URI}


def test_sessions_list(synced_client, accounts, ov_calls):
    ov_calls["responses"].append((200, {"status": "ok", "result": [{"session_id": "s1"}]}))
    resp = synced_client.get("/ov_browse/sessions", headers=accounts["member_a"].headers)
    assert resp.status_code == 200
    call = ov_calls["calls"][0]
    assert (call["method"], call["path"]) == ("GET", "/api/v1/sessions")
    assert call["query"] == {}
    assert json_of(resp)["data"] == [{"session_id": "s1"}]


def test_session_detail(synced_client, accounts, ov_calls):
    resp = synced_client.get("/ov_browse/sessions/sess-1", headers=accounts["member_a"].headers)
    assert resp.status_code == 200
    assert (ov_calls["calls"][0]["method"], ov_calls["calls"][0]["path"]) == ("GET", "/api/v1/sessions/sess-1")


def test_session_context(synced_client, accounts, ov_calls):
    resp = synced_client.get("/ov_browse/sessions/sess-1/context", headers=accounts["member_a"].headers)
    assert resp.status_code == 200
    assert (ov_calls["calls"][0]["method"], ov_calls["calls"][0]["path"]) == (
        "GET",
        "/api/v1/sessions/sess-1/context",
    )


def test_session_tool_results(synced_client, accounts, ov_calls):
    resp = synced_client.get("/ov_browse/sessions/sess-1/tool-results", headers=accounts["member_a"].headers)
    assert resp.status_code == 200
    assert (ov_calls["calls"][0]["method"], ov_calls["calls"][0]["path"]) == (
        "GET",
        "/api/v1/sessions/sess-1/tool-results",
    )


def test_search_find_full_whitelist(synced_client, accounts, ov_calls):
    body = {
        "query": "语义检索",
        "limit": 5,
        "score_threshold": 0.5,
        "filter": {"k": "v"},
        "tags": ["t1", "t2"],
        "level": 2,
        "read_content": True,
    }
    resp = synced_client.post("/ov_browse/search/find", json=body, headers=accounts["member_a"].headers)
    assert resp.status_code == 200
    call = ov_calls["calls"][0]
    assert (call["method"], call["path"]) == ("POST", "/api/v1/search/find")
    assert call["body"] == body


def test_search_grep_full_whitelist(synced_client, accounts, ov_calls):
    body = {
        "pattern": "needle",
        "uri": URI,
        "exclude_uri": "viking://user/x/exclude",
        "case_insensitive": True,
        "node_limit": 7,
        "level_limit": 4,
        "tags": ["tag"],
        "include_tags": False,
        "before_context": 3,
        "after_context": 9,
    }
    resp = synced_client.post("/ov_browse/search/grep", json=body, headers=accounts["member_a"].headers)
    assert resp.status_code == 200
    call = ov_calls["calls"][0]
    assert (call["method"], call["path"]) == ("POST", "/api/v1/search/grep")
    assert call["body"] == body


def test_search_glob_full_whitelist(synced_client, accounts, ov_calls):
    body = {
        "pattern": "*.md",
        "uri": URI,
        "node_limit": 9,
        "extra_fields": ["size"],
        "tags": [],
        "include_tags": True,
    }
    resp = synced_client.post("/ov_browse/search/glob", json=body, headers=accounts["member_a"].headers)
    assert resp.status_code == 200
    call = ov_calls["calls"][0]
    assert (call["method"], call["path"]) == ("POST", "/api/v1/search/glob")
    assert call["body"] == body


def test_search_find_minimal_body_only_sends_required(synced_client, accounts, ov_calls):
    """未显式传的可选字段不出现在发给 OV 的请求体里。"""
    resp = synced_client.post(
        "/ov_browse/search/find", json={"query": "q"}, headers=accounts["member_a"].headers
    )
    assert resp.status_code == 200
    assert ov_calls["calls"][0]["body"] == {"query": "q"}


def test_search_as_user_id_is_query_param(synced_client, accounts, ov_calls):
    """search 端点的代看参数走 query（契约 #47–#49），不进请求体。"""
    resp = synced_client.post(
        "/ov_browse/search/find",
        json={"query": "q"},
        params={"as_user_id": accounts["member_a"].id},
        headers=accounts["member_a"].headers,
    )
    assert resp.status_code == 200
    call = ov_calls["calls"][0]
    assert call["body"] == {"query": "q"}
    # 代看本人：视角等同本人（不产生审计差异），只验证请求体未混入 as_user_id
    assert "as_user_id" not in (call["body"] or {})
