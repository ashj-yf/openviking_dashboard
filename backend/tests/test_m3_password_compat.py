"""M3a.1 PwdUtil 兼容现网 bcrypt 口令哈希（DEC-008）。

黄金样本由现网旧代码（tag ``pre-fa-migration`` 的 ``backend/app/core/security.py``：
``bcrypt.hashpw(plain.encode(), bcrypt.gensalt())``）现场生成，口令仅供测试。

语义：按哈希格式分派校验——``$2a$`` / ``$2b$`` / ``$2y$`` 走 bcrypt，其余走原有
pbkdf2-sha256；只校验、不自动重哈希（新口令仍用 pbkdf2，用户下次改密自然升级）。
"""

from collections.abc import Iterator
from contextlib import contextmanager

import bcrypt
import pytest

from app.core.logger import logger
from app.utils.password_util import PwdUtil

# ── 现网旧代码生成的黄金样本（cost=12） ──
GOLDEN_PASSWORD = "Golden-Pass-123"
GOLDEN_BCRYPT_HASH = "$2b$12$QkHvbkP.vqWPe.M6Pl92gOCQvdjCrbrTPHcaq5ocPHvYpKNJVbthC"
GOLDEN_UNICODE_PASSWORD = "  spaces & 符号 ok  "
GOLDEN_UNICODE_BCRYPT_HASH = "$2b$12$9Iawuw/52cy/mKT3oE5lHOYk1yVtnlqN9r3uUGI40zMVlIvbKZoQW"

# 超过 72 字节的口令：bcrypt 算法只取前 72 字节。下面的哈希是「前 72 字节」用同一算法生成的
_FIRST_72_BYTES = "A1!" + "x" * 69  # 恰好 72 字节（ASCII）
_LONG_PASSWORD = _FIRST_72_BYTES + "TAIL-beyond-72-bytes"
_LONG_PASSWORD_HASH = "$2b$04$6BE843/OkR6YCkwdnyUt4elYTdO0cbu3sxG.pzecQHfBWwwiBp9jK"  # 测试内用同一算法生成（cost=4，只为省时）

_MALFORMED_HASHES = [
    None,  # LDAP 等无本地口令的用户
    "",
    "   ",
    "$2b$12$",  # 只有版本与 cost，缺 salt 与校验段
    GOLDEN_BCRYPT_HASH[:30],  # 截断
    GOLDEN_BCRYPT_HASH[:-4] + "!!!!",  # 校验段乱码
    "$2b$12$" + "中" * 53,  # 非 ASCII 乱码
    "$pbkdf2-sha256$600000$abc$def",  # pbkdf2 形态，但 base64 非法
    "not-a-hash-at-all",
    "$2x$12$QkHvbkP.vqWPe.M6Pl92gOCQvdjCrbrTPHcaq5ocPHvYpKNJVbthC",  # 不在分派清单内的版本前缀
]
_MALFORMED_IDS = ["none", "empty", "blank", "prefix_only", "truncated", "garbled_tail", "non_ascii", "bad_pbkdf2", "garbage", "unknown_2x_prefix"]


@contextmanager
def _captured_logs() -> Iterator[list[str]]:
    """捕获 loguru 日志文本（FA 的 logger 是 loguru，pytest 的 caplog 捕获不到）。"""
    sink: list[str] = []

    def _write(message: str) -> None:
        sink.append(message.rstrip("\n"))  # loguru 的消息带结尾换行

    handler_id = logger.add(_write, level="DEBUG", format="{level} | {message}")
    try:
        yield sink
    finally:
        logger.remove(handler_id)


@pytest.mark.parametrize(
    ("password", "password_hash"),
    [(GOLDEN_PASSWORD, GOLDEN_BCRYPT_HASH), (GOLDEN_UNICODE_PASSWORD, GOLDEN_UNICODE_BCRYPT_HASH)],
    ids=["ascii", "unicode_with_spaces_and_symbols"],
)
def test_bcrypt_golden_samples_verify(password: str, password_hash: str) -> None:
    # 样本自证：黄金样本本身就是该口令的合法 bcrypt 哈希（样本抄错时在这里失败，而不是被误判成实现缺陷）
    assert bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii")) is True
    assert PwdUtil.is_bcrypt_hash(password_hash) is True
    assert PwdUtil.verify_password(password, password_hash) is True


@pytest.mark.parametrize("prefix", ["$2a$", "$2y$"])
def test_bcrypt_legacy_prefix_variants_verify(prefix: str) -> None:
    """同一黄金样本改成 $2a$ / $2y$ 前缀后的变体同样通过。"""
    variant = prefix + GOLDEN_BCRYPT_HASH[4:]
    assert PwdUtil.is_bcrypt_hash(variant) is True
    assert PwdUtil.verify_password(GOLDEN_PASSWORD, variant) is True


def test_bcrypt_wrong_password_is_rejected() -> None:
    assert PwdUtil.verify_password("Golden-Pass-124", GOLDEN_BCRYPT_HASH) is False
    assert PwdUtil.verify_password("", GOLDEN_BCRYPT_HASH) is False


@pytest.mark.parametrize("password_hash", _MALFORMED_HASHES, ids=_MALFORMED_IDS)
def test_malformed_or_empty_hashes_return_false(password_hash: str | None) -> None:
    """格式非法、截断、乱码、空串、None：一律 False，不向上抛异常。"""
    assert PwdUtil.verify_password(GOLDEN_PASSWORD, password_hash) is False


def test_pbkdf2_round_trip_is_unchanged() -> None:
    """hash_password 仍产出 pbkdf2-sha256（不做自动重哈希），原有校验逻辑逐字不变。"""
    password_hash = PwdUtil.hash_password("Round-Trip-Pass-9")
    assert password_hash.startswith("$pbkdf2-sha256$600000$")
    assert PwdUtil.is_bcrypt_hash(password_hash) is False
    assert PwdUtil.verify_password("Round-Trip-Pass-9", password_hash) is True
    assert PwdUtil.verify_password("Round-Trip-Pass-8", password_hash) is False


def test_password_longer_than_72_bytes_uses_first_72_bytes() -> None:
    """超过 72 字节的口令：前 72 字节与哈希对应则通过，否则拒绝（bcrypt 只取前 72 字节）。"""
    assert len(_LONG_PASSWORD.encode("utf-8")) > 72
    assert PwdUtil.verify_password(_LONG_PASSWORD, _LONG_PASSWORD_HASH) is True
    assert PwdUtil.verify_password(_FIRST_72_BYTES, _LONG_PASSWORD_HASH) is True
    # 仅第 72 字节之后不同：bcrypt 视为同一口令
    assert PwdUtil.verify_password(_FIRST_72_BYTES + "OTHER-TAIL", _LONG_PASSWORD_HASH) is True
    # 前 72 字节内不同：拒绝
    assert PwdUtil.verify_password("B1!" + _FIRST_72_BYTES[3:] + "TAIL-beyond-72-bytes", _LONG_PASSWORD_HASH) is False


def test_logs_never_contain_plaintext_password() -> None:
    """格式非法要记日志（不能静默 False），但日志里不得出现明文口令。"""
    marker_password = "PlainTextMarker-Never-Log-Me-7Qf"
    with _captured_logs() as logs:
        for bad_hash in _MALFORMED_HASHES:
            assert PwdUtil.verify_password(marker_password, bad_hash) is False
        assert PwdUtil.verify_password(marker_password, GOLDEN_BCRYPT_HASH) is False  # 口令错误：不抛异常、不记口令
    joined = "\n".join(logs)
    assert any("| bcrypt 口令哈希格式非法，无法校验" in line for line in logs), joined  # bcrypt 分支的格式错误已记录
    assert any("| 口令格式非法，无法校验" in line for line in logs), joined  # pbkdf2 分支的格式错误已记录
    assert marker_password not in joined


@pytest.mark.parametrize("password_hash", [GOLDEN_BCRYPT_HASH, "$2a$" + GOLDEN_BCRYPT_HASH[4:], "$2y$" + GOLDEN_BCRYPT_HASH[4:]], ids=["2b", "2a", "2y"])
def test_is_bcrypt_hash_accepts_legacy_prefixes(password_hash: str) -> None:
    assert PwdUtil.is_bcrypt_hash(password_hash) is True


@pytest.mark.parametrize(
    "password_hash",
    [None, "", "$pbkdf2-sha256$600000$abc$def", "$2x$12$abcdef", "$2b", "2b$12$abcdef", " $2b$12$abcdef"],
    ids=["none", "empty", "pbkdf2", "unknown_2x", "no_dollar_tail", "no_leading_dollar", "leading_space"],
)
def test_is_bcrypt_hash_rejects_everything_else(password_hash: str | None) -> None:
    assert PwdUtil.is_bcrypt_hash(password_hash) is False


async def test_averify_password_supports_bcrypt_hash() -> None:
    """FA 登录链路调用的是异步版本：bcrypt 黄金样本同样校验通过。"""
    assert await PwdUtil.averify_password(GOLDEN_PASSWORD, GOLDEN_BCRYPT_HASH) is True
    assert await PwdUtil.averify_password("wrong-golden-password", GOLDEN_BCRYPT_HASH) is False
