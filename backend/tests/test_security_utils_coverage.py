"""crypto（Fernet 加解密）分支覆盖。"""

from __future__ import annotations

import pytest

from app.utils.crypto_util import CryptoUtil


def test_crypto_roundtrip_and_invalid() -> None:
    assert CryptoUtil.encrypt("") == ""
    assert CryptoUtil.decrypt("") == ""
    token = CryptoUtil.encrypt("secret")
    assert CryptoUtil.decrypt(token) == "secret"
    assert CryptoUtil.is_token(token) is True
    assert CryptoUtil.is_token("plain") is False
    assert CryptoUtil.is_token("gAAAAA" + "!" * 60) is False
    assert CryptoUtil.decrypt_or_keep("plain") == "plain"
    assert CryptoUtil.decrypt_or_keep(token) == "secret"
    with pytest.raises(RuntimeError):
        CryptoUtil.decrypt("gAAAAA" + "x" * 60)
