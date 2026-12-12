"""启动期配置校验。

在任何 DB / Redis 初始化之前执行，一次性收集全部问题后统一抛出 ``ConfigError``，
避免"修一个报一个"的反复试错；规则沿用旧版 Dashboard 的 ``validate_settings``：
- FIRST_ADMIN_USERNAME / FIRST_ADMIN_PASSWORD 必须成对配置，生产环境必须配置；
- OV_CRYPTO_SECRET 必须非空；
- 生产环境下 SECRET_KEY / OV_CRYPTO_SECRET 不得为空或示例值，OPENVIKING_ROOT_KEY 必须非空；
- 生产环境下 PASSWORD_IMPORT_DEFAULT（批量导入用户的默认口令）不得是公开口令。
"""

from app.common.enums import EnvironmentEnum
from app.config.setting import Settings, settings

# 公开可知的示例/占位密钥：上游开发默认值与各 .env 模板中的占位值。生产环境一律拒绝，
# 防止运维照抄模板上线；新增模板占位值时必须同步加入此集合
EXAMPLE_SECRETS: frozenset[str] = frozenset({
    "fastapiadmin-dev-secret-key-do-not-use-in-production",  # 上游 Settings.SECRET_KEY 的开发默认值
    "change_me_generate_with_openssl_rand_hex_32",  # backend/env/.env.example 的 SECRET_KEY 占位值
    "change_me_ov_crypto_secret_for_dev_only",  # backend/env/.env.example 的 OV_CRYPTO_SECRET 占位值
    "change-me",  # 旧版模板占位值
    "change-me-to-a-long-random-string",  # 旧版模板占位值
})

# 公开可知的口令：上游 PASSWORD_IMPORT_DEFAULT 的默认值与常见公开口令。批量导入的每个用户都会拿到该默认口令，
# 生产环境一律拒绝；未显式配置时 Settings 会在启动时随机生成，不会命中
PUBLIC_IMPORT_PASSWORDS: frozenset[str] = frozenset({"123456", "admin123", "password"})

_GENERATE_HINT = "生成：openssl rand -hex 32"


class ConfigError(RuntimeError):
    """启动配置校验失败。"""


def validate_settings(s: Settings | None = None) -> None:
    """校验启动配置；发现问题时抛出 ConfigError，消息逐条列出全部问题。

    参数:
    - s (Settings | None): 待校验配置，默认取全局 settings（主要供单测注入）。
    """
    cfg = s if s is not None else settings
    is_prod = cfg.ENVIRONMENT == EnvironmentEnum.PROD
    problems: list[str] = []

    admin_username = cfg.FIRST_ADMIN_USERNAME.strip()
    admin_password = cfg.FIRST_ADMIN_PASSWORD.strip()
    if bool(admin_username) != bool(admin_password):
        problems.append("- FIRST_ADMIN_USERNAME / FIRST_ADMIN_PASSWORD 必须成对配置")
    if is_prod and not (admin_username and admin_password):
        problems.append("- 生产环境必须配置 FIRST_ADMIN_USERNAME 与 FIRST_ADMIN_PASSWORD（内置种子账号使用公开默认口令，须由 .env 权威超管接管）")

    if not cfg.OV_CRYPTO_SECRET.strip():
        problems.append("- OV_CRYPTO_SECRET 不能为空（填入旧版 .env 的 SECRET_KEY 原值，用于解密存量 OV 用户密钥；注意不是 JWT 用的 SECRET_KEY）")

    if is_prod:
        if not cfg.SECRET_KEY.strip() or cfg.SECRET_KEY in EXAMPLE_SECRETS:
            problems.append(f"- 生产环境 SECRET_KEY 不能为空或示例值，请改为足够长的随机字符串（{_GENERATE_HINT}）")
        if cfg.OV_CRYPTO_SECRET.strip() and cfg.OV_CRYPTO_SECRET in EXAMPLE_SECRETS:
            problems.append("- 生产环境 OV_CRYPTO_SECRET 不能使用示例值，请填入旧版 .env 的 SECRET_KEY 原值")
        if not cfg.OPENVIKING_ROOT_KEY.strip():
            problems.append("- 生产环境 OPENVIKING_ROOT_KEY 不能为空（OpenViking 管理面 ROOT api_key，仅服务端使用）")
        if cfg.PASSWORD_IMPORT_DEFAULT.strip().casefold() in PUBLIC_IMPORT_PASSWORDS:
            problems.append("- 生产环境 PASSWORD_IMPORT_DEFAULT 不能是公开口令（123456 / admin123 / password）；不配置则每次启动自动生成随机值")

    if problems:
        raise ConfigError("启动配置校验失败：\n" + "\n".join(problems))
