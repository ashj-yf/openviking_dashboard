"""敏感键名常量：操作日志脱敏与校验异常脱敏共用的唯一键集合（纯常量，不依赖配置或数据库）。

键名按小写精确匹配（比较时把键转小写），新增敏感字段时在这里登记一处即可同时覆盖两条脱敏路径。
"""

SENSITIVE_KEYS: frozenset[str] = frozenset(
    {
        # 上游 15 个
        "password",
        "passwd",
        "old_password",
        "new_password",
        "confirm_password",
        "captcha_key",
        "token",
        "access_token",
        "refresh_token",
        "api_key",
        "apikey",
        "secret",
        "client_secret",
        "secret_key",
        "authorization",
        # OpenViking / LDAP 域新增 6 个（C3）：OV 用户 key 及其密文、LDAP 绑定口令与令牌、管理员口令
        "key",
        "ov_user_key",
        "ov_user_key_encrypted",
        "bind_password",
        "admin_password",
        "bind_token",
        # OV key 派生 seed（FA 用户创建/开通/编辑请求体，D-02）
        "seed",
    }
)
