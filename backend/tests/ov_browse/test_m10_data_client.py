"""M10.2 数据面客户端与明文 key 纪律。

- 无留存密文 → 409「该账号尚未托管 OpenViking key，请联系管理员重签」；
- 密文不可解 → 409「该账号的 OpenViking key 无法解密，请联系管理员重签」（两种 409 文案不同）；
- 构造成功时请求头带正确的账户与用户断言头（X-OpenViking-Account / X-OpenViking-User / Bearer）；
- 明文纪律：明文 key、密文及其若干子串在捕获的日志、``audit_logs`` 表、响应体与异常链文本中
  全部零命中。
"""

import asyncio
import json
import logging
import traceback

import pytest
from sqlalchemy import select

from app.plugin.module_ov_audit.model import AuditLog
from app.plugin.module_ov_browse import service
from app.plugin.module_ov_user.model import OVUserProfile
from tests.ov_browse.conftest import auth_of, json_of

MSG_KEY_MISSING = "该账号尚未托管 OpenViking key，请联系管理员重签"
MSG_KEY_BROKEN = "该账号的 OpenViking key 无法解密，请联系管理员重签"

KEY_CASES = ["missing", "garbage", "ok"]


def _make_key_case(make_account, case: str):
    if case == "missing":
        return make_account(ov_key=None)
    if case == "garbage":
        return make_account(ov_key="garbage")
    return make_account()


@pytest.mark.parametrize("case", KEY_CASES)
def test_key_case_status_and_message(synced_client, make_account, ov_calls, case: str):
    """缺 key 与坏 key 走不同文案的 409；正常 key 构造成功。"""
    account = _make_key_case(make_account, case)
    if case == "ok":
        ov_calls["responses"].append((200, {"status": "ok", "result": {}}))
    resp = synced_client.get("/ov_browse/sessions", headers=account.headers)
    if case == "ok":
        assert resp.status_code == 200
    else:
        assert resp.status_code == 409
        assert json_of(resp)["msg"] == (MSG_KEY_MISSING if case == "missing" else MSG_KEY_BROKEN)


def test_client_headers_carry_account_and_user_assertion(synced_client, make_account, ov_calls):
    """构造成功：OV 请求头带团队的 ov_account_id 与目标的 ov_user_id（Bearer 为目标留存 key）。"""
    plain_key = "impersonated-user-plain-key-123"
    account = make_account(ov_key=plain_key)
    ov_calls["responses"].append((200, {"status": "ok", "result": {}}))
    resp = synced_client.get("/ov_browse/sessions", headers=account.headers)
    assert resp.status_code == 200

    call = ov_calls["calls"][0]
    assert call["authorization"] == f"Bearer {plain_key}"
    assert call["account"].startswith("acme-x-")
    assert call["user"].startswith("ovu-x-")


def test_plaintext_key_never_leaks(synced_client, make_account, ov_calls, db_session, caplog):
    """明文 key / 密文及若干子串：日志、审计表、响应体零命中。"""
    plain_key = "super-secret-plain-ov-key-9f2c"
    actor = make_account(ov_key=plain_key)

    async def _fetch_cipher() -> str:
        async with db_session() as db:
            row = (await db.scalars(select(OVUserProfile).where(OVUserProfile.user_id == actor.id))).first()
            return row.ov_user_key_encrypted

    ciphertext = asyncio.run(_fetch_cipher())
    assert ciphertext
    # 密文若干子串（头部 / 尾部 / 中段）
    fragments = [
        plain_key,
        ciphertext,
        ciphertext[:20],
        ciphertext[-20:],
        ciphertext[len(ciphertext) // 3 : len(ciphertext) // 3 + 20],
    ]

    caplog.set_level(logging.DEBUG)
    ov_calls["responses"].append((200, {"status": "ok", "result": {"ok": True}}))
    resp = synced_client.get("/ov_browse/sessions", headers=actor.headers)
    assert resp.status_code == 200

    # 只扫插件与应用日志，排除 DB 驱动记录：夹具写入 ov_user_profile 的密文会出现在
    # aiosqlite 的 DEBUG 参数里（测试自身落库行为，不是插件的泄漏路径）
    app_log_text = "\n".join(
        record.getMessage() for record in caplog.records if not record.name.startswith(("aiosqlite", "sqlalchemy"))
    )

    async def _audit_row_texts() -> list[str]:
        async with db_session() as db:
            rows = (await db.scalars(select(AuditLog).where(AuditLog.action == "browse.impersonate"))).all()
        return [
            json.dumps(
                {
                    "tenant_id": r.tenant_id,
                    "actor_user_id": r.actor_user_id,
                    "actor_name": r.actor_name,
                    "target_type": r.target_type,
                    "target_id": r.target_id,
                    "detail_json": r.detail_json,
                },
                ensure_ascii=False,
                default=str,
            )
            for r in rows
        ]

    audit_texts = asyncio.run(_audit_row_texts())
    for fragment in fragments:
        assert fragment not in app_log_text, f"明文/密文片段泄漏进日志: {fragment[:20]}"
        assert fragment not in resp.text, f"明文/密文片段泄漏进响应: {fragment[:20]}"
        for row_text in audit_texts:
            assert fragment not in row_text, f"明文/密文片段泄漏进审计: {fragment[:20]}"


def test_exception_chain_carries_no_key_material(synced_env, make_account, db_session):
    """密文不可解路径：异常链（含 ``__cause__``）文本零密钥材料。"""
    account = make_account(ov_key="garbage")

    async def _stored() -> str:
        async with db_session() as db:
            row = (await db.scalars(select(OVUserProfile).where(OVUserProfile.user_id == account.id))).first()
            return row.ov_user_key_encrypted

    stored = asyncio.run(_stored())
    assert stored

    async def _trigger():
        async with synced_env.session_factory() as db:
            target = await service.resolve_view(db, auth_of(account), None)
            try:
                await service.data_client_for(db, target)
            except service.BrowseViewError as exc:
                return exc
        raise AssertionError("应抛 BrowseViewError")

    exc = asyncio.run(_trigger())
    assert exc.status_code == 409
    chain_text = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    # 密文本体与若干子串不得进入异常链（traceback 源行只含测试代码字面量，不含库内密文）
    for fragment in (stored, stored[:20], stored[-20:]):
        assert fragment not in chain_text, f"密文片段泄漏进异常链: {fragment[:20]}"
    assert MSG_KEY_BROKEN in str(exc)
