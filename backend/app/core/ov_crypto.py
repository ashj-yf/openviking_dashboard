"""OV 用户密钥留存加密（C4）。

看板留存的 OpenViking 用户密钥对称加密后落库，供数据面代理使用。Fernet 主密钥由
``OV_CRYPTO_SECRET`` 经 SHA-256 确定性派生，与现网旧后端的 ``SECRET_KEY`` 派生逐字节一致：
把现网原 ``SECRET_KEY`` 的值原样填入 ``OV_CRYPTO_SECRET`` 即可零重加密解出存量密文。

隔离约束：只读 ``OV_CRYPTO_SECRET``。不读 FA 的 ``SECRET_KEY``（JWT）与
``DATA_ENCRYPTION_KEY``（HKDF 派生，见 ``app/utils/crypto_util.py``），也不向它们回落——
两套密文的派生方式不同，混用会让存量密文不可解。
"""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.config.setting import settings

# 单例按密钥值缓存：OV_CRYPTO_SECRET 变化（如轮换、测试注入）后重建，不残留旧密钥的实例
_fernet: Fernet | None = None
_fernet_secret: str | None = None


def _get_fernet() -> Fernet:
    """取当前 ``OV_CRYPTO_SECRET`` 对应的 Fernet 实例。

    返回:
    - Fernet: 由 ``sha256(OV_CRYPTO_SECRET)`` 派生主密钥的 Fernet。

    异常:
    - RuntimeError: ``OV_CRYPTO_SECRET`` 为空（含纯空白）。
    """
    global _fernet, _fernet_secret
    secret = settings.OV_CRYPTO_SECRET
    if not secret.strip():
        raise RuntimeError("OV_CRYPTO_SECRET 未配置，无法加解密 OV 用户密钥（请填入旧版 .env 的 SECRET_KEY 原值）")
    if _fernet is None or _fernet_secret != secret:
        # 与现网旧实现逐字节一致：密钥值原样参与派生，不做 strip 或任何归一化
        digest = hashlib.sha256(secret.encode()).digest()
        _fernet = Fernet(base64.urlsafe_b64encode(digest))
        _fernet_secret = secret
    return _fernet


def encrypt_secret(plaintext: str) -> str:
    """加密明文密钥。

    参数:
    - plaintext (str): 明文（如 OV 用户 api key）。

    返回:
    - str: Fernet 令牌（urlsafe base64 文本，可直接落库）。
    """
    return _get_fernet().encrypt(plaintext.encode()).decode()


def decrypt_secret(ciphertext: str) -> str:
    """解密 Fernet 令牌。

    参数:
    - ciphertext (str): 库中留存的 Fernet 令牌。

    返回:
    - str: 明文。

    异常:
    - ValueError: 密文无法解密（主密钥已变更，或密文被篡改/损坏）。消息为固定文案，不含密钥材料。
    """
    try:
        return _get_fernet().decrypt(ciphertext.encode()).decode()
    except InvalidToken as exc:
        raise ValueError("无法解密租户密钥：主密钥可能已变更") from exc
