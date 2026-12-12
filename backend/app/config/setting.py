import os
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.common.enums import EnvironmentEnum
from app.config.db_url import build_redis_url, build_sqlalchemy_url
from app.config.path_conf import ENV_DIR


class Settings(BaseSettings):
    """系统配置类"""

    model_config = SettingsConfigDict(
        env_file=ENV_DIR / f".env.{os.getenv('ENVIRONMENT')}",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,  # 区分大小写
    )

    # ================================================= #
    # ******************* 项目环境 ****************** #
    # ================================================= #
    ENVIRONMENT: EnvironmentEnum = EnvironmentEnum.DEV

    # ================================================= #
    # ******************* 服务器配置 ****************** #
    # ================================================= #
    SERVER_HOST: str = "0.0.0.0"  # 允许访问的IP地址
    SERVER_PORT: int = 8001  # 服务端口
    WORKERS: int = 1  # uvicorn worker 进程数（prod 环境可调大）
    TRUSTED_PROXY_HOPS: int = 1  # 前置可信反向代理跳数（docker 部署默认单层 nginx；直连公网部署填 0）

    # ================================================= #
    # ******************* API文档配置 ****************** #
    # ================================================= #
    DEBUG: bool = True  # 调试模式
    TITLE: str = "OpenViking Dashboard"  # 文档标题
    VERSION: str = "0.1.0"  # 版本号
    DESCRIPTION: str = "OpenViking 多租户管理控制台与数据看板（基于 FastapiAdmin v3.4.1）"  # 文档描述
    SUMMARY: str = "接口汇总"  # 文档概述
    DOCS_URL: str = "/docs"  # Swagger UI路径
    REDOC_URL: str = "/redoc"  # ReDoc路径
    WEB_URL: str = "/web"  # 前端路径
    ROOT_PATH: str = "/api/v1"  # API路由前缀

    # ================================================= #
    # ******************** 日志配置 ******************** #
    # ================================================= #
    LOGGER_LEVEL: str = "DEBUG"  # 日志级别

    # ================================================= #
    # ******************** 跨域配置 ******************** #
    # ================================================= #
    PROD_CORS_ORIGINS: str = ""  # 生产环境允许的域名列表，逗号分隔，如 "https://admin.example.com,https://www.example.com"；生产留空=拒绝全部跨域请求
    CORS_STRICT_STARTUP: bool = False  # True 时「生产未配置 PROD_CORS_ORIGINS」直接启动失败（默认只告警，保持向后兼容）
    ALLOW_METHODS: list[str] = ["*"]  # 允许的HTTP方法
    ALLOW_HEADERS: list[str] = ["*"]  # 允许的请求头
    ALLOW_CREDENTIALS: bool = True  # 是否允许携带cookie
    CORS_EXPOSE_HEADERS: list[str] = ["X-Request-ID"]

    # ================================================= #
    # ******************* 登录认证配置 ****************** #
    # ================================================= #
    SECRET_KEY: str = "fastapiadmin-dev-secret-key-do-not-use-in-production"  # JWT密钥（必须通过环境变量 SECRET_KEY 设置，无默认值）
    ALGORITHM: str = "HS256"  # JWT算法
    ACCESS_TOKEN_EXPIRE_SECONDS: int = 60 * 60 * 12  # access_token过期时间(秒)12 小时
    REFRESH_TOKEN_EXPIRE_SECONDS: int = 60 * 60 * 12  # refresh_token过期时间(秒)12 小时
    TOKEN_TYPE: str = "Bearer"  # token类型（RFC 6750 标准大小写）
    TOKEN_SLIDING_EXPIRE: bool = True  # 是否启用滑动过期(用户操作时自动续期)
    SESSION_MAX_LIFETIME_SECONDS: int = 60 * 60 * 24 * 7  # 会话绝对存活上限(秒)，滑动续期不得超过该上限
    LOGIN_RATE_LIMIT_WINDOW_SECONDS: int = 60  # 登录限流窗口(秒)
    LOGIN_RATE_LIMIT_MAX_ATTEMPTS: int = 10  # 限流窗口内单 IP 最大登录尝试次数

    # .env 权威超管（供启动同步与 UI 禁改守卫使用）：必须成对配置；生产环境必须配置（启动校验，见 config/validation.py）
    FIRST_ADMIN_USERNAME: str = ""
    FIRST_ADMIN_PASSWORD: str = ""

    # ================================================= #
    #  ****************** 数据加密配置 ***************** #
    # ================================================= #
    DATA_ENCRYPTION_KEY: str | None = None  # 数据加密主密钥(建议 openssl rand -hex 32)；未配置时由 SECRET_KEY 经 HKDF 派生
    DATA_ENCRYPTION_OLD_KEYS: str = ""  # 轮换后的旧主密钥列表(逗号分隔)，仅用于解密历史数据

    # ================================================= #
    # ************** OpenViking 对接与存量密文 *********** #
    # ================================================= #
    OPENVIKING_BASE_URL: str = "http://localhost:1933"  # OpenViking 服务端地址（禁止硬编码私人域名）
    OPENVIKING_ROOT_KEY: str = ""  # OpenViking 管理面 ROOT api_key（仅服务端使用，不下发浏览器）
    HTTP_TIMEOUT_SECONDS: float = 20.0  # OpenViking HTTP 请求超时(秒)
    # 旧版 .env 的 SECRET_KEY 在此改名承接：它才是存量 ov_user_key_encrypted 的 Fernet 主密钥（SHA-256 派生）。
    # 与上方 JWT 签名用的 SECRET_KEY 同名异义；本项不从 SECRET_KEY 兜底派生（C4 裁决：与 FA 的 SECRET_KEY、
    # HKDF 派生的 DATA_ENCRYPTION_KEY 彻底隔离），非空性与示例值拦截见 config/validation.py
    OV_CRYPTO_SECRET: str = ""

    # ================================================= #
    # ******************** 数据库配置 ******************* #
    # ================================================= #
    DATABASE_ECHO: bool | Literal["debug"] = False  # 是否显示SQL日志
    ECHO_POOL: bool | Literal["debug"] = False  # 是否显示连接池日志
    POOL_SIZE: int = 10  # 连接池大小
    MAX_OVERFLOW: int = 20  # 最大溢出连接数
    POOL_TIMEOUT: int = 30  # 连接超时时间(秒)
    POOL_RECYCLE: int = 1800  # 连接回收时间(秒)
    POOL_USE_LIFO: bool = True  # 是否使用LIFO连接池
    POOL_PRE_PING: bool = True  # 是否开启连接预检
    AUTOCOMMIT: bool = False  # 是否自动提交（映射 SQLAlchemy sessionmaker(autocommit=...)）
    AUTOFLUSH: bool = False  # 是否自动刷新（映射 SQLAlchemy sessionmaker(autoflush=...)）
    AUTOFETCH: bool | None = None  # AUTOFLUSH 别名（优先级高于 AUTOFLUSH，兼容旧环境变量名）
    EXPIRE_ON_COMMIT: bool = False  # 是否在提交时过期

    # 数据库连接（D2 + A1）：生产 PostgreSQL（DATABASE_TYPE=postgres，别名 postgresql 自动归一为 postgres），
    # 开发/单测 SQLite（DATABASE_TYPE=sqlite，DATABASE_NAME 为库文件名，无扩展名时自动补 .db）
    DATABASE_TYPE: Literal["mysql", "postgres", "sqlite"] = "sqlite"
    DATABASE_HOST: str = "localhost"
    DATABASE_PORT: int = 5432
    DATABASE_USER: str = "postgres"
    DATABASE_PASSWORD: str = ""
    DATABASE_NAME: str = "openviking_dashboard"
    # SQLite 单写者锁等待上限(毫秒)。上游固定 30000：请求事务内的嵌套写（登录审计日志）与响应后的操作日志
    # 后台写会撞上本请求尚未提交的写锁，必然等满该时长后才失败，故调小默认值并支持环境变量覆写
    SQLITE_BUSY_TIMEOUT_MS: int = Field(default=500, ge=0)  # 0 = 不等待；负值没有合法语义

    # ================================================= #
    # ******************** Redis配置 ******************* #
    # ================================================= #
    # D4 + A2：与 OpenViking 共用 Redis 实例时逻辑隔离——OpenViking 默认用 DB 0，本服务默认用 DB 1（REDIS_DB_NAME），
    # 插件与桥接层自有键统一加 REDIS_KEY_PREFIX 前缀；HOST/PORT/USER/PASSWORD 保留，便于未来拆分为独立实例
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB_NAME: int = 1
    REDIS_USER: str = ""
    REDIS_PASSWORD: str = ""
    REDIS_KEY_PREFIX: str = "ov_dash:"  # 本服务自有键的统一前缀（预留给 M3+ 插件与桥接层）
    REDIS_HEALTH_CHECK_INTERVAL: int = 20  # Redis 健康检查间隔（秒，对应 async_pool 的 health_check_interval）
    REDIS_DEFAULT_CACHE_TTL: int = 86400  # RedisCURD.set() 默认 TTL（秒，24 小时）

    # ================================================= #
    # ******************** 验证码配置 ******************* #
    # ================================================= #
    CAPTCHA_ENABLE: bool = True  # 是否启用验证码
    CAPTCHA_EXPIRE_SECONDS: int = 60 * 1  # 验证码过期时间(秒) 1分钟
    CAPTCHA_MIN_VERIFY_SECONDS: float = 0.2

    # ================================================= #
    # ******************** 时区配置 ******************** #
    # ================================================= #
    TIMEZONE: str = "Asia/Shanghai"  # 对外展示时区；数据库内部统一存 UTC

    # ================================================= #
    # ******************* 任务调度配置 ****************** #
    # ================================================= #
    # 定时任务模块（task）与 core/ap_scheduler.py 已裁剪，调度器不再启动；
    # 保留该项仅为兼容 monitor/health 健康检查的 code_exec_enabled 输出，必须恒为 False
    SCHEDULER_ALLOW_CODE_EXEC: bool = False

    # ================================================= #
    # ******************* 口令策略配置 ****************** #
    # ================================================= #
    PASSWORD_MIN_LENGTH: int = 6
    PASSWORD_MAX_LENGTH: int = 128
    # 「用户管理」批量导入用户的默认口令。上游默认是公开口令 123456；本项目不保留固定默认值：
    # 未显式配置时每次启动随机生成（见 _randomize_import_default_password），导入后由管理员用「重置密码」逐个下发
    PASSWORD_IMPORT_DEFAULT: str = ""

    # ================================================= #
    # ***************** 第三方 OAuth 登录（可选）********* #
    # ================================================= #
    # 第三方登录自动注册用户的默认角色。上游默认 [2]（FA 的「管理员」角色）；本项目不使用第三方登录，
    # 默认改为空列表：即使将来配置了 provider，自动注册的用户也不应默认获得管理员角色（DEC-045）
    OAUTH_DEFAULT_ROLE_IDS: list[int] = []
    OAUTH_FRONTEND_FALLBACK: str = "http://127.0.0.1:5173/login"
    OAUTH_GITHUB_CLIENT_ID: str = ""
    OAUTH_GITHUB_CLIENT_SECRET: str = ""
    OAUTH_GITEE_CLIENT_ID: str = ""
    OAUTH_GITEE_CLIENT_SECRET: str = ""
    OAUTH_WECHAT_OPEN_APP_ID: str = ""
    OAUTH_WECHAT_OPEN_APP_SECRET: str = ""
    OAUTH_QQ_APP_ID: str = ""
    OAUTH_QQ_APP_SECRET: str = ""
    OAUTH_STATE_TTL: int = 600  # OAuth state 参数过期时间（秒）
    # 生产回跳域名白名单（**不再是通配符 "*"**）：OAuth 回调域名必须命中其中之一。
    # 非生产环境通常用 localhost/容器域名登录，故默认放行本机与回环地址；生产按实际域名覆写。
    OAUTH_ALLOWED_HOSTS: list[str] = ["localhost", "127.0.0.1", "[::1]"]

    # ================================================= #
    # *************** 微信小程序配置（可选）************** #
    # ================================================= #
    WX_MINI_APP_ID: str = ""  # 小程序 AppID
    WX_MINI_APP_SECRET: str = ""  # 小程序 AppSecret
    WX_MINI_ACCESS_TOKEN_CACHE_TTL: int = 7000  # access_token Redis 缓存秒数（微信上限 7200，留 200s 余量）

    # ================================================= #
    # ******************* 外部 HTTP（httpx）******************* #
    # ================================================= #
    HTTPX_DEFAULT_TIMEOUT: float = 10.0  # 对外 HTTP 请求默认超时（秒）

    # ================================================= #
    # ********************* 日志配置 ******************* #
    # ================================================= #
    OPERATION_RECORD_METHOD: list[str] = [
        "POST",
        "PUT",
        "PATCH",
        "DELETE",
        "HEAD",
        "OPTIONS",
    ]  # 需要记录的请求方法

    # ================================================= #
    # ******************* Gzip压缩配置 ******************* #
    # ================================================= #
    GZIP_MIN_SIZE: int = 1000  # 最小压缩大小(字节)
    GZIP_COMPRESS_LEVEL: int = 9  # 压缩级别(1-9)

    # ================================================= #
    # ******************* 安全中间件配置 ****************** #
    # ================================================= #
    ALLOWED_HOSTS: list[str] = ["localhost", "127.0.0.1", "[::1]"]  # 允许访问的主机名列表（JSON 数组，支持环境变量覆写；生产追加真实域名）
    # 容器内健康检查走 http://localhost:8001、本地直连调试都需要 Host: localhost/127.0.0.1/[::1]；
    # 该放行范围由下面的开关控制——生产若不需要（例如健康检查改走 127.0.0.1 之外的内部域名）可置 False。
    ALLOW_LOCALHOST_HOSTS: bool = True
    LOCALHOST_HOSTS: list[str] = ["localhost", "127.0.0.1", "[::1]"]  # ALLOW_LOCALHOST_HOSTS=True 时自动并入 ALLOWED_HOSTS

    # 接口白名单（无需认证即可访问的接口路径，支持 * 开头表示前缀匹配）
    WHITE_API_LIST_PATH: list[str] = [
        "/healthz",
        "/api/v1/system/auth/login",
        "/api/v1/system/auth/token/refresh",
        "/api/v1/system/auth/captcha/get",
        "/api/v1/system/auth/captcha/slider/complete",
        "/api/v1/system/auth/logout",
        "/api/v1/system/param/info",
        "/api/v1/system/dict/info",
        "/api/v1/system/user/current/info",
        "/api/v1/system/notice/available",
        "/api/v1/monitor/health",
        "/metrics",
    ]

    # ================================================= #
    # ***************** 静态文件配置 ***************** #
    # ================================================= #
    STATIC_URL: str = "/static"  # 访问路由

    # ================================================= #
    # ***************** 动态文件配置 ***************** #
    # ================================================= #
    UPLOAD_FILE_PATH: Path = Path("static/upload")  # 上传目录
    UPLOAD_MACHINE: str = "A"  # 上传机器标识
    ALLOWED_EXTENSIONS: list[str] = [  # 允许的文件类型
        ".gif",
        ".jpg",
        ".jpeg",
        ".png",
        ".ico",
        ".svg",
        ".xls",
        ".xlsx",
    ]
    MAX_FILE_SIZE: int = 10 * 1024 * 1024  # 最大文件大小(10MB)

    # ================================================= #
    # ***************** Swagger配置 ***************** #
    # ================================================= #
    SWAGGER_CSS_URL: str = "static/swagger/swagger-ui/swagger-ui.css"
    SWAGGER_JS_URL: str = "static/swagger/swagger-ui/swagger-ui-bundle.js"
    REDOC_JS_URL: str = "static/swagger/redoc/bundles/redoc.standalone.js"
    FAVICON_URL: str = "static/image/favicon.ico"

    @field_validator("DATABASE_TYPE", mode="before")
    @classmethod
    def _normalize_database_type(cls, value: Any) -> Any:
        """容错别名：DATABASE_TYPE=postgresql 归一为 postgres。"""
        if isinstance(value, str) and value.strip().lower() == "postgresql":
            return "postgres"
        return value

    @model_validator(mode="after")
    def _merge_localhost_hosts(self) -> "Settings":
        """按开关把 localhost/回环地址并入 ALLOWED_HOSTS。

        健康检查与本地联调需要 ``Host: localhost``；把它们做成可配置项（而不是无条件写死），
        生产可以用 ``ALLOW_LOCALHOST_HOSTS=False`` 收敛 Host 头校验范围。

        返回:
        - Settings: 自身（pydantic after-validator 约定）。
        """
        if self.ALLOW_LOCALHOST_HOSTS:
            for host in self.LOCALHOST_HOSTS:
                if host not in self.ALLOWED_HOSTS:
                    self.ALLOWED_HOSTS.append(host)
        return self

    @model_validator(mode="after")
    def _randomize_import_default_password(self) -> "Settings":
        """批量导入用户的默认口令未显式配置时，每次构造随机生成（DEC-048）。

        上游默认值是公开口令：批量导入的每个用户都会拿到它。导入逻辑位于零改动区（读的仍是本配置项），
        这里只让「未显式配置」时的值不可知。pydantic-settings 会把来自配置源（初始化参数、环境变量、
        .env 文件）的字段记入 ``model_fields_set``，据此区分「显式配置」与「取默认值」；显式配置成空白
        同样视为未配置——批量导入的用户不能拿到空口令。已知副作用：这里的赋值会让该字段在构造之后
        出现在 ``model_fields_set`` 中（判断在校验期完成，不受影响；应用代码不依赖该集合）。

        返回:
        - Settings: 自身（pydantic after-validator 约定）。
        """
        if "PASSWORD_IMPORT_DEFAULT" not in self.model_fields_set or not self.PASSWORD_IMPORT_DEFAULT.strip():
            self.PASSWORD_IMPORT_DEFAULT = secrets.token_urlsafe(16)  # 16 字节随机熵，urlsafe 编码后 22 个字符
        return self

    # ================================================= #
    # ******************* 动态配置 ******************* #
    # ================================================= #
    @property
    def ALLOW_ORIGINS(self) -> list[str]:
        """根据环境动态返回 CORS 允许的域名列表。

        安全默认（见 backend/audit-security.md S9）：
        - 非生产环境：返回 ``["*"]``，保留本地联调便利；
        - 生产环境：只接受**显式配置**的域名清单。未配置、或清单里只有通配符 ``"*"`` 时返回空列表
          （空列表 = 不下发任何跨域许可响应头；同源部署的 Web 端不受影响），并打 warning 提示运维配置。
          历史行为是"未配置就回落 ``["*"]``"，叠加 ``ALLOW_CREDENTIALS=True`` 等价于允许任意站点
          带凭据跨域访问。
        """
        if self.ENVIRONMENT != EnvironmentEnum.PROD:
            return ["*"]

        origins = [origin.strip() for origin in (self.PROD_CORS_ORIGINS or "").split(",") if origin.strip()]
        if "*" in origins:
            origins = [origin for origin in origins if origin != "*"]
            self._warn_insecure_cors(
                "生产环境 CORS 不允许通配符 '*'（与 ALLOW_CREDENTIALS=True 组合会放行任意站点带凭据跨域），已忽略该值；请显式配置 PROD_CORS_ORIGINS",
            )
        if not origins:
            message = "生产环境未显式配置 PROD_CORS_ORIGINS，已按安全默认拒绝全部跨域请求（同源部署不受影响）；如需跨域请在 .env.prod 中配置 PROD_CORS_ORIGINS"
            if self.CORS_STRICT_STARTUP:
                # 严格模式：宁可启动失败，也不要带着"跨域被全量拒绝"的隐性配置上线
                raise RuntimeError(f"CORS_STRICT_STARTUP=True 且 {message}")
            self._warn_insecure_cors(message)
        return origins

    @staticmethod
    def _warn_insecure_cors(message: str) -> None:
        """输出安全告警（日志不可用时静默，绝不影响配置读取）。

        参数:
        - message (str): 告警内容。

        返回:
        - None
        """
        # 延迟导入：app.core.logger 会反向 import 本模块，模块级导入会形成循环依赖
        try:
            from app.core.logger import logger

            logger.warning(message)
        except Exception:  # noqa: BLE001 - 告警失败不得影响配置读取
            pass

    # ================================================= #
    @property
    def REDIS_URI(self) -> str:
        """构建 Redis 连接 URI（供 slowapi / 其他模块复用）。"""
        return build_redis_url(
            username=self.REDIS_USER,
            password=self.REDIS_PASSWORD,
            host=self.REDIS_HOST,
            port=self.REDIS_PORT,
            db=self.REDIS_DB_NAME,
        )

    @property
    def MIDDLEWARE_LIST(self) -> list[str | None]:
        MIDDLEWARES: list[str | None] = [
            "app.core.middlewares.CustomHTTPSRedirectMiddleware" if self.ENVIRONMENT == EnvironmentEnum.PROD else None,
            "app.core.middlewares.CustomTrustedHostMiddleware" if self.ENVIRONMENT == EnvironmentEnum.PROD else None,
            "app.core.middlewares.CustomCORSMiddleware",
            "app.core.middlewares.RequestLogMiddleware",
            "app.core.middlewares.CustomGZipMiddleware",
            "app.core.middlewares.CorrelationIdMiddleware",  # 请求上下文
        ]
        return MIDDLEWARES

    @property
    def _db_type(self) -> str:
        """归一后的方言标识（别名已在字段校验期处理，此处兜底运行期被直接赋值为 postgresql 的场景）。"""
        db_type = str(self.DATABASE_TYPE).strip().lower()
        return "postgres" if db_type == "postgresql" else db_type

    @property
    def ASYNC_DB_URI(self) -> str:
        if self._db_type not in ("mysql", "postgres", "sqlite"):
            raise ValueError(f"数据库驱动不支持: {self.DATABASE_TYPE}, 异步数据库请选择 mysql、postgres、sqlite")
        db_connect: str = ""
        if self._db_type == "mysql":
            db_connect = build_sqlalchemy_url(
                "mysql+aiomysql",
                username=self.DATABASE_USER,
                password=self.DATABASE_PASSWORD,
                host=self.DATABASE_HOST,
                port=self.DATABASE_PORT,
                database=self.DATABASE_NAME,
                query={"charset": "utf8mb4"},
            )
        elif self._db_type == "postgres":
            db_connect = build_sqlalchemy_url(
                "postgresql+asyncpg",
                username=self.DATABASE_USER,
                password=self.DATABASE_PASSWORD,
                host=self.DATABASE_HOST,
                port=self.DATABASE_PORT,
                database=self.DATABASE_NAME,
            )
        else:
            name = self.DATABASE_NAME if self.DATABASE_NAME.endswith(".db") else f"{self.DATABASE_NAME}.db"
            db_connect = f"sqlite+aiosqlite:///{name}"
        return db_connect

    @property
    def DB_URI(self) -> str:
        if self._db_type not in ("mysql", "postgres", "sqlite"):
            raise ValueError(f"数据库驱动不支持: {self.DATABASE_TYPE}, 同步数据库请选择 mysql、postgres、sqlite")
        db_connect: str = ""
        if self._db_type == "mysql":
            db_connect = build_sqlalchemy_url(
                "mysql+pymysql",
                username=self.DATABASE_USER,
                password=self.DATABASE_PASSWORD,
                host=self.DATABASE_HOST,
                port=self.DATABASE_PORT,
                database=self.DATABASE_NAME,
                query={"charset": "utf8mb4"},
            )
        elif self._db_type == "postgres":
            db_connect = build_sqlalchemy_url(
                "postgresql+psycopg",
                username=self.DATABASE_USER,
                password=self.DATABASE_PASSWORD,
                host=self.DATABASE_HOST,
                port=self.DATABASE_PORT,
                database=self.DATABASE_NAME,
            )
        else:
            name = self.DATABASE_NAME if self.DATABASE_NAME.endswith(".db") else f"{self.DATABASE_NAME}.db"
            db_connect = f"sqlite:///{name}"
        return db_connect

    @property
    def FASTAPI_CONFIG(self) -> dict[str, Any]:
        return {
            "debug": self.DEBUG,
            "title": self.TITLE,
            "version": self.VERSION,
            "description": self.DESCRIPTION,
            "summary": self.SUMMARY,
            "docs_url": None,
            "redoc_url": None,
            "root_path": self.ROOT_PATH,
            "responses": {
                200: {"description": "成功"},
                400: {"description": "请求参数错误"},
                401: {"description": "未认证"},
                403: {"description": "未授权"},
                404: {"description": "资源不存在"},
                422: {"description": "请求参数验证错误"},
                500: {"description": "服务器内部错误"},
            },
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(_env_file=ENV_DIR / f".env.{os.getenv('ENVIRONMENT', 'dev')}")  # pyright: ignore[reportCallIssue]


settings = get_settings()
