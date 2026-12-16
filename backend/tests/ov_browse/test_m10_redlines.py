"""M10 红线：uri 前缀、search 白名单、content/read 1MB 上限、禁响应体落库、OV 错误信封。

- 红线 #3：所有 ``uri``（query 与 body 字段）必须 ``^viking://``，否则 422 且零 OV 调用；
- 红线 #3：search 请求体 ``extra="forbid"``，未知字段 422 且零 OV 调用；
- 红线 #3：``content/read`` 序列化后 > 1MiB 返回 413（规定文案），恰等于 1MiB 不触发；
- 红线 #7（C3）：search POST 响应体不落 ``sys_operation_log``（``response_json == "{}"``），
  请求体照常记录；
- OV 404/403/500/连接失败 → 错误信封，HTTP 状态与 ``data.ov_status`` 同为 OV 状态
  （连接失败 503）；OV 401 → HTTP 502（DEC-051，业务接口不得返回 401）。
"""

import asyncio

import httpx
import pytest
from sqlalchemy import select

from app.modules.system.log.model import OperationLogModel
from tests.ov_browse.conftest import json_of

URI = "viking://user/x/file.txt"

MSG_TOO_LARGE = "内容超出单次读取上限（1MB），请缩小 offset/limit 范围或改用下载"

#: uri 在 query 上的 6 个端点
QUERY_URI_ENDPOINTS = [
    "/ov_browse/fs/tree",
    "/ov_browse/fs/ls",
    "/ov_browse/fs/stat",
    "/ov_browse/fs/attrs",
    "/ov_browse/content/read",
    "/ov_browse/content/download",
]


@pytest.mark.parametrize("endpoint", QUERY_URI_ENDPOINTS)
def test_bad_uri_query_422_and_no_ov_call(synced_client, accounts, ov_calls, endpoint: str):
    resp = synced_client.get(f"{endpoint}?uri=http://evil/x", headers=accounts["member_a"].headers)
    assert resp.status_code == 422
    assert ov_calls["calls"] == [], "uri 校验失败不得产生任何 OV 调用"


@pytest.mark.parametrize(("endpoint", "body"), [
    ("/ov_browse/search/grep", {"pattern": "p", "uri": "http://evil/x"}),
    ("/ov_browse/search/glob", {"pattern": "p", "uri": "ftp://evil/x"}),
])
def test_bad_uri_body_422_and_no_ov_call(synced_client, accounts, ov_calls, endpoint: str, body: dict):
    resp = synced_client.post(endpoint, json=body, headers=accounts["member_a"].headers)
    assert resp.status_code == 422
    assert ov_calls["calls"] == []


@pytest.mark.parametrize(("endpoint", "body"), [
    ("/ov_browse/search/find", {"query": "q", "unknown_field": 1}),
    ("/ov_browse/search/grep", {"pattern": "p", "uri": URI, "extra": "x"}),
    ("/ov_browse/search/glob", {"pattern": "p", "uri": URI, "oops": []}),
])
def test_unknown_body_field_422_and_no_ov_call(synced_client, accounts, ov_calls, endpoint: str, body: dict):
    resp = synced_client.post(endpoint, json=body, headers=accounts["member_a"].headers)
    assert resp.status_code == 422
    assert ov_calls["calls"] == []


def test_missing_uri_422(synced_client, accounts, ov_calls):
    resp = synced_client.get("/ov_browse/fs/ls", headers=accounts["member_a"].headers)
    assert resp.status_code == 422
    assert ov_calls["calls"] == []


def _payload_of_size(size: int) -> str:
    """构造 json.dumps 后恰好 size 字节的裸字符串结果（ASCII：引号 2 字节 + N 个 x）。"""
    return "x" * (size - 2)


def test_content_read_at_limit_ok(synced_client, accounts, ov_calls):
    ov_calls["responses"].append((200, {"status": "ok", "result": _payload_of_size(1048576)}))
    resp = synced_client.get(f"/ov_browse/content/read?uri={URI}", headers=accounts["member_a"].headers)
    assert resp.status_code == 200


def test_content_read_over_limit_413(synced_client, accounts, ov_calls):
    ov_calls["responses"].append((200, {"status": "ok", "result": _payload_of_size(1048577)}))
    resp = synced_client.get(f"/ov_browse/content/read?uri={URI}", headers=accounts["member_a"].headers)
    assert resp.status_code == 413
    assert json_of(resp)["msg"] == MSG_TOO_LARGE


@pytest.mark.parametrize("endpoint", ["/ov_browse/search/find", "/ov_browse/search/grep", "/ov_browse/search/glob"])
def test_search_response_body_never_lands_in_operation_log(
    synced_client, accounts, ov_calls, db_session, endpoint: str
):
    """C3：search POST 响应体不落 sys_operation_log（response_json == "{}"），请求体照常记录。"""
    marker = f"M10-RESPONSE-SENTINEL-{endpoint.rsplit('/', 1)[-1]}"
    body = {"query": "M10-BODY-SENTINEL"} if endpoint.endswith("find") else {"pattern": "M10-BODY-SENTINEL", "uri": URI}
    ov_calls["responses"].append((200, {"status": "ok", "result": {"marker": marker}}))

    resp = synced_client.post(endpoint, json=body, headers=accounts["member_a"].headers)
    assert resp.status_code == 200

    async def _rows():
        async with db_session() as db:
            return (
                await db.scalars(
                    select(OperationLogModel).where(
                        OperationLogModel.request_path == endpoint,
                        OperationLogModel.request_method == "POST",
                    )
                )
            ).all()

    rows = asyncio.run(_rows())
    assert rows, "search POST 应照常产生操作日志行（请求体落库）"
    row = rows[-1]
    assert row.response_json == "{}"
    assert marker not in (row.response_json or "")
    assert row.request_payload is not None
    assert "M10-BODY-SENTINEL" in row.request_payload
    assert row.response_code == 200


@pytest.mark.parametrize(("ov_status", "endpoint"), [
    (404, "/ov_browse/skills"),
    (403, "/ov_browse/fs/ls?uri=" + URI),
    (500, "/ov_browse/sessions"),
])
def test_ov_error_passthrough_envelope(synced_client, accounts, ov_calls, ov_status: int, endpoint: str):
    ov_calls["responses"].append((ov_status, {"error": "upstream says no"}))
    resp = synced_client.get(endpoint, headers=accounts["member_a"].headers)
    assert resp.status_code == ov_status
    body = json_of(resp)
    assert body["success"] is False
    assert body["code"] == ov_status
    assert body["data"]["ov_status"] == ov_status


def test_ov_connect_failure_maps_503(synced_client, accounts, ov_mock):
    def _boom(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom")

    ov_mock["handler"] = _boom
    resp = synced_client.get("/ov_browse/sessions", headers=accounts["member_a"].headers)
    assert resp.status_code == 503
    body = json_of(resp)
    assert body["data"]["ov_status"] == 503


def test_ov_401_maps_to_502_not_401(synced_client, accounts, ov_calls):
    """DEC-051：OV 侧 401（key 被拒）对外是 HTTP 502，业务接口绝不返回 401。"""
    ov_calls["responses"].append((401, {"error": "key rejected"}))
    resp = synced_client.get("/ov_browse/sessions", headers=accounts["member_a"].headers)
    assert resp.status_code == 502
    body = json_of(resp)
    assert body["data"]["ov_status"] == 401


def test_search_unknown_extra_field_message(synced_client, accounts, ov_calls):
    """未知字段的 422 是 extra_forbidden 校验（FA 全局校验处理器口径）。"""
    resp = synced_client.post(
        "/ov_browse/search/find", json={"query": "q", "bogus": 1}, headers=accounts["member_a"].headers
    )
    assert resp.status_code == 422
    assert ov_calls["calls"] == []
