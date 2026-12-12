"""M3a.4 OV_CRYPTO_SECRET 解密环（C4）。

密钥派生与现网旧代码（tag ``pre-fa-migration`` 的 ``backend/app/core/crypto.py``）逐字节一致：
``Fernet(urlsafe_b64encode(sha256(secret.encode()).digest()))``。因此把现网原 ``SECRET_KEY``
的值原样填入 ``OV_CRYPTO_SECRET`` 即可零重加密解出存量密文。
"""

import ast
import base64
import hashlib
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

import app.core.ov_crypto as ov_crypto
from app.config.setting import settings
from app.core.logger import logger
from app.core.ov_crypto import decrypt_secret, encrypt_secret

# 现网旧代码用该密钥生成的黄金样本（仅供测试）
GOLDEN_SECRET = "ov-m3-golden-secret-Do-Not-Use-0123456789"
GOLDEN_VECTOR_1 = "gAAAAABrHOmA_3fmknWHf42WzP8Lqu1qjqXsGpjXvZLUvPpCLj8KbOvmdb1taHVRGdNJ6RDsH8H6pKxCzrZEl5wM3R00EuF3v71qig_sF7Lp3h49X4oN6Rehw03nzh_YSKos-cfiEglR"
GOLDEN_PLAINTEXT_1 = "sk-golden-ov-user-key-ABCDEF0123456789"
GOLDEN_VECTOR_2 = "gAAAAABrHOmAhvjv9oe9RzCe9RRuja6d0oXSpTHV81fYeHUEe77ox03cYPG0V7bHU_N2Pd6Cr1XSn9nQNJ_oxIYQboktuEYgkVDJjnBZS3seLEWUQHmdErpQU1IQP__3iWs7IT5g8JM4"
GOLDEN_PLAINTEXT_2 = "vk_golden_vector_2-with-unicode-密钥-€"
DECRYPT_FAILURE_MSG = "无法解密租户密钥：主密钥可能已变更"


def _legacy_fernet(secret: str) -> Fernet:
    """现网旧代码的密钥派生，测试内独立实现（不引用被测模块）。"""
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


@contextmanager
def _captured_logs() -> Iterator[list[str]]:
    """捕获 loguru 日志文本（FA 的 logger 是 loguru，pytest 的 caplog 捕获不到）。"""
    sink: list[str] = []

    def _write(message: str) -> None:
        sink.append(message.rstrip("\n"))

    handler_id = logger.add(_write, level="DEBUG", format="{level} | {message}")
    try:
        yield sink
    finally:
        logger.remove(handler_id)


@pytest.fixture
def golden_secret(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setattr(settings, "OV_CRYPTO_SECRET", GOLDEN_SECRET)
    return GOLDEN_SECRET


@pytest.mark.parametrize(
    ("ciphertext", "plaintext"),
    [(GOLDEN_VECTOR_1, GOLDEN_PLAINTEXT_1), (GOLDEN_VECTOR_2, GOLDEN_PLAINTEXT_2)],
    ids=["ascii_key", "unicode_with_euro_sign"],
)
def test_legacy_golden_vectors_decrypt(golden_secret: str, ciphertext: str, plaintext: str) -> None:
    # 样本自证：黄金样本确实由现网派生方式 + 该密钥生成（样本抄错时在这里失败）
    assert _legacy_fernet(golden_secret).decrypt(ciphertext.encode()).decode() == plaintext
    assert decrypt_secret(ciphertext) == plaintext


def test_encrypt_output_is_readable_by_legacy_derivation(golden_secret: str) -> None:
    """新密文与旧算法互通：encrypt_secret 的输出可被现网派生方式解开。"""
    token = encrypt_secret("sk-new-ciphertext-for-legacy-reader")
    assert token.startswith("gAAAAA")  # Fernet v0x80 令牌，与现网密文同形
    assert _legacy_fernet(golden_secret).decrypt(token.encode()).decode() == "sk-new-ciphertext-for-legacy-reader"
    assert decrypt_secret(token) == "sk-new-ciphertext-for-legacy-reader"


@pytest.mark.parametrize("plaintext", ["", "vk_plain-ASCII-key-0001", "密钥-含-unicode-€-与空格  "], ids=["empty", "ascii", "unicode"])
def test_round_trip(golden_secret: str, plaintext: str) -> None:
    assert decrypt_secret(encrypt_secret(plaintext)) == plaintext
    assert encrypt_secret(plaintext) != encrypt_secret(plaintext)  # Fernet 带随机 IV 与时间戳，同一明文两次密文不同


def test_derivation_uses_secret_bytes_verbatim(monkeypatch: pytest.MonkeyPatch) -> None:
    """密钥值逐字节参与派生（不做 strip / 归一化），否则现网原值无法零重加密。"""
    padded = "  padded-secret-with-significant-spaces  "
    monkeypatch.setattr(settings, "OV_CRYPTO_SECRET", padded)
    token = encrypt_secret("payload-under-padded-secret")
    assert _legacy_fernet(padded).decrypt(token.encode()).decode() == "payload-under-padded-secret"
    assert decrypt_secret(token) == "payload-under-padded-secret"


def test_wrong_key_cannot_decrypt_old_ciphertext(golden_secret: str, monkeypatch: pytest.MonkeyPatch) -> None:
    assert decrypt_secret(GOLDEN_VECTOR_1) == GOLDEN_PLAINTEXT_1
    monkeypatch.setattr(settings, "OV_CRYPTO_SECRET", "another-master-secret-entirely-different")
    with pytest.raises(ValueError, match=DECRYPT_FAILURE_MSG):
        decrypt_secret(GOLDEN_VECTOR_1)


def _tamper(token: str) -> str:
    # 翻转令牌中段一个字符（不在版本前缀内），模拟密文被篡改
    index = len(token) // 2
    return token[:index] + ("A" if token[index] != "A" else "B") + token[index + 1 :]


@pytest.mark.parametrize("factory", [lambda: "", lambda: "not-a-fernet-token", lambda: GOLDEN_VECTOR_1[:20], lambda: _tamper(GOLDEN_VECTOR_1)], ids=["empty", "garbage", "truncated", "tampered"])
def test_forged_or_damaged_ciphertext_is_rejected(golden_secret: str, factory) -> None:
    with pytest.raises(ValueError) as excinfo:
        decrypt_secret(factory())
    assert str(excinfo.value) == DECRYPT_FAILURE_MSG


@pytest.mark.parametrize("blank", ["", "   ", "\t\n"], ids=["empty", "spaces", "tabs_newlines"])
def test_blank_secret_raises_runtime_error_naming_the_setting(monkeypatch: pytest.MonkeyPatch, blank: str) -> None:
    monkeypatch.setattr(settings, "OV_CRYPTO_SECRET", blank)
    with pytest.raises(RuntimeError, match="OV_CRYPTO_SECRET"):
        encrypt_secret("any-key")
    with pytest.raises(RuntimeError, match="OV_CRYPTO_SECRET"):
        decrypt_secret(GOLDEN_VECTOR_1)


def test_no_fallback_to_fa_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    """OV_CRYPTO_SECRET 为空时不得回落到 FA 的 SECRET_KEY / DATA_ENCRYPTION_KEY。"""
    monkeypatch.setattr(settings, "OV_CRYPTO_SECRET", "")
    monkeypatch.setattr(settings, "SECRET_KEY", "fa-jwt-secret-not-for-ov")
    monkeypatch.setattr(settings, "DATA_ENCRYPTION_KEY", "fa-data-encryption-key-not-for-ov")
    with pytest.raises(RuntimeError, match="OV_CRYPTO_SECRET"):
        encrypt_secret("any-key")
    with pytest.raises(RuntimeError, match="OV_CRYPTO_SECRET"):
        decrypt_secret(GOLDEN_VECTOR_1)


def test_fa_secrets_do_not_affect_derivation(golden_secret: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """只读 OV_CRYPTO_SECRET：FA 的 JWT 密钥与数据加密主密钥怎么变都不影响 OV 密文。"""
    monkeypatch.setattr(settings, "SECRET_KEY", "another-fa-jwt-secret")
    monkeypatch.setattr(settings, "DATA_ENCRYPTION_KEY", "another-fa-data-encryption-key")
    assert decrypt_secret(GOLDEN_VECTOR_1) == GOLDEN_PLAINTEXT_1
    assert decrypt_secret(encrypt_secret("x")) == "x"


def test_module_reads_only_ov_crypto_secret() -> None:
    """结构守卫：模块只访问 settings.OV_CRYPTO_SECRET。"""
    tree = ast.parse(Path(ov_crypto.__file__).read_text(encoding="utf-8"))
    accessed = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "settings"}
    assert accessed == {"OV_CRYPTO_SECRET"}


def test_singleton_is_cached_per_secret_value_and_rebuilt_on_change(monkeypatch: pytest.MonkeyPatch) -> None:
    first_secret, second_secret = "singleton-secret-one", "singleton-secret-two"
    monkeypatch.setattr(settings, "OV_CRYPTO_SECRET", first_secret)
    first = ov_crypto._get_fernet()
    assert ov_crypto._get_fernet() is first  # 同一密钥值：复用缓存
    under_first = encrypt_secret("payload")

    monkeypatch.setattr(settings, "OV_CRYPTO_SECRET", second_secret)
    second = ov_crypto._get_fernet()
    assert second is not first  # 密钥值变化：重建
    assert ov_crypto._get_fernet() is second
    with pytest.raises(ValueError, match=DECRYPT_FAILURE_MSG):
        decrypt_secret(under_first)
    under_second = encrypt_secret("payload")
    assert _legacy_fernet(second_secret).decrypt(under_second.encode()).decode() == "payload"

    monkeypatch.setattr(settings, "OV_CRYPTO_SECRET", first_secret)
    assert ov_crypto._get_fernet() is not second
    assert decrypt_secret(under_first) == "payload"


def test_no_key_material_in_exception_or_logs(golden_secret: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """异常与日志中不出现明文 key、主密钥与密文。"""
    plaintext = "sk-plaintext-must-not-leak-7f3a9c"
    with _captured_logs() as logs:
        token = encrypt_secret(plaintext)
        assert decrypt_secret(token) == plaintext
        monkeypatch.setattr(settings, "OV_CRYPTO_SECRET", "rotated-master-secret-for-log-check")
        with pytest.raises(ValueError) as excinfo:
            decrypt_secret(token)
    assert str(excinfo.value) == DECRYPT_FAILURE_MSG
    logged = "\n".join(logs)
    for secret_value in (plaintext, token, GOLDEN_SECRET, "rotated-master-secret-for-log-check"):
        assert secret_value not in logged
        assert secret_value not in str(excinfo.value)
