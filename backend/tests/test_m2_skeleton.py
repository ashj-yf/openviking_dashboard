"""M2 后端骨架落盘、上游缺陷修复与配置平移验收测试。"""

from __future__ import annotations

import json
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import bcrypt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from starlette.routing import Mount

import app.core.middlewares as M
from app import create_app, register_frontend
from app.common.enums import EnvironmentEnum, RedisInitKeyConfig, SysParamKey
from app.config import path_conf
from app.config.setting import Settings, settings
from app.config.validation import EXAMPLE_SECRETS, ConfigError, validate_settings
from app.core.database import async_db_session, create_async_engine_and_session, create_sync_engine
from app.modules.system.params.model import ParamsModel
from app.modules.system.params.service import ParamsService
from app.scripts.initialize import InitializeData

# 模板中出现、但由 uvicorn 等容器外组件消费的环境变量（不属于 Settings）
_NON_SETTINGS_KEYS = {"FORWARDED_ALLOW_IPS"}


def _collect_openapi_paths(app: FastAPI) -> set[str]:
    return set(app.openapi()["paths"].keys())


def test_create_app_routes_retained_and_pruned() -> None:
    """create_app() 仅挂载 /system、/monitor、/common，不含已裁剪的 /ai、/generator、/ops、/task。"""
    app = create_app()
    assert app.title == "OpenViking Dashboard"

    paths = _collect_openapi_paths(app)
    assert any(p.startswith("/system/") for p in paths)
    assert any(p.startswith("/monitor/") for p in paths)
    assert any(p.startswith("/common/") for p in paths)
    assert "/system/auth/login" in paths
    assert "/monitor/health/check" in paths
    assert "/common/file/upload" in paths

    for pruned_prefix in ("/ai/", "/generator/", "/ops/", "/task/", "/example/", "/demo/"):
        leaked = [p for p in paths if p.startswith(pruned_prefix)]
        assert not leaked, f"检测到已裁剪路由残留 ({pruned_prefix}): {leaked}"

    # DEC-059 挂载层收口（DEC-060 修订）：UserRouter 匿名端点（register/forget）摘除；
    # DeptRouter 恢复挂载（FA 自带成员管理页部门树的数据源，DEC-044a 部门菜单行仍无）
    for stripped_path in ("/system/user/register", "/system/user/password/forget"):
        assert stripped_path not in paths, f"匿名端点未摘除: {stripped_path}"
    assert "/system/dept/tree" in paths, "部门树接口应随 DEC-060 恢复挂载"
    # 有用的用户端点仍在挂载（契约快照引用 /system/user/current/info）
    assert "/system/user/current/info" in paths


def test_initialize_models_exclude_pruned_task_nodes() -> None:
    """InitializeData.prepare_init_models 不包含已裁剪的 NodeModel / StorageNodeModel。"""
    model_names = {m.__name__ for m in InitializeData.prepare_init_models}
    assert "NodeModel" not in model_names
    assert "StorageNodeModel" not in model_names
    assert {"MenuModel", "RoleModel", "UserModel", "DictTypeModel", "ParamsModel"} <= model_names


@pytest.mark.parametrize("db_type_input", ["postgres", "postgresql", "PostgreSQL", " POSTGRESQL "])
def test_settings_postgres_and_alias_uris(db_type_input: str) -> None:
    """Settings 支持 postgres 及 postgresql 别名并生成合法 asyncpg / psycopg URL。"""
    s = Settings(
        _env_file=None,
        DATABASE_TYPE=db_type_input,  # type: ignore[arg-type]
        DATABASE_USER="ov_user",
        DATABASE_PASSWORD="ov_password",
        DATABASE_HOST="pg.internal",
        DATABASE_PORT=5432,
        DATABASE_NAME="ov_dashboard",
    )
    assert s.DATABASE_TYPE == "postgres"
    assert s.ASYNC_DB_URI == "postgresql+asyncpg://ov_user:ov_password@pg.internal:5432/ov_dashboard"
    assert s.DB_URI == "postgresql+psycopg://ov_user:ov_password@pg.internal:5432/ov_dashboard"


def test_settings_postgres_password_special_chars_round_trip() -> None:
    """PostgreSQL 连接串中的特殊字符经百分号编码后可被 SQLAlchemy 正确还原。"""
    s = Settings(
        _env_file=None,
        DATABASE_TYPE="postgresql",
        DATABASE_USER="user@corp",
        DATABASE_PASSWORD="p@ss!word#1/中文",
        DATABASE_HOST="db.internal",
        DATABASE_PORT=5432,
        DATABASE_NAME="ov_dashboard",
    )
    for uri in (s.DB_URI, s.ASYNC_DB_URI):
        parsed = make_url(uri)
        assert parsed.username == "user@corp"
        assert parsed.password == "p@ss!word#1/中文"
        assert parsed.host == "db.internal"
        assert parsed.port == 5432
        assert parsed.database == "ov_dashboard"


def test_settings_sqlite_uris() -> None:
    """Settings 对 sqlite 正确生成 aiosqlite / 同步 sqlite URL（相对名自动补 .db，绝对路径原样保留）。"""
    s_default = Settings(_env_file=None, DATABASE_TYPE="sqlite", DATABASE_NAME="ov_dashboard")
    assert s_default.ASYNC_DB_URI == "sqlite+aiosqlite:///ov_dashboard.db"
    assert s_default.DB_URI == "sqlite:///ov_dashboard.db"

    s_absolute = Settings(_env_file=None, DATABASE_TYPE="sqlite", DATABASE_NAME="/app/data/dashboard.db")
    assert s_absolute.ASYNC_DB_URI == "sqlite+aiosqlite:////app/data/dashboard.db"
    assert s_absolute.DB_URI == "sqlite:////app/data/dashboard.db"


async def test_postgres_engines_can_be_constructed(monkeypatch: pytest.MonkeyPatch) -> None:
    """asyncpg 与 psycopg 驱动已纳入核心依赖，PostgreSQL 异步/同步引擎均可正常构建。"""
    monkeypatch.setattr(settings, "DATABASE_TYPE", "postgres")
    s = Settings(
        _env_file=None,
        DATABASE_TYPE="postgres",
        DATABASE_USER="ov_user",
        DATABASE_PASSWORD="ov_password",
        DATABASE_HOST="127.0.0.1",
        DATABASE_PORT=5432,
        DATABASE_NAME="ov_dashboard",
    )
    async_eng, _ = create_async_engine_and_session(s.ASYNC_DB_URI)
    sync_eng = create_sync_engine(s.DB_URI)
    try:
        assert async_eng.dialect.name == "postgresql"
        assert async_eng.sync_engine.pool.size() == settings.POOL_SIZE
        assert sync_eng.dialect.name == "postgresql"
    finally:
        await async_eng.dispose()
        sync_eng.dispose()


async def test_sqlite_engines_enable_foreign_keys() -> None:
    """SQLite 引擎必须开启 PRAGMA foreign_keys=ON，对齐 PostgreSQL 外键约束行为（A1）。"""
    async_eng, _ = create_async_engine_and_session("sqlite+aiosqlite:///:memory:")
    try:
        async with async_eng.begin() as conn:
            assert (await conn.execute(text("PRAGMA foreign_keys"))).scalar_one() == 1

            await conn.execute(text("CREATE TABLE parent_t (id INTEGER PRIMARY KEY)"))
            await conn.execute(
                text("CREATE TABLE child_t (id INTEGER PRIMARY KEY, parent_id INTEGER NOT NULL REFERENCES parent_t(id))")
            )
            with pytest.raises(IntegrityError):
                await conn.execute(text("INSERT INTO child_t (id, parent_id) VALUES (1, 999)"))
    finally:
        await async_eng.dispose()

    sync_eng = create_sync_engine("sqlite:///:memory:")
    try:
        with sync_eng.connect() as conn:
            assert conn.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
    finally:
        sync_eng.dispose()


async def test_sqlite_url_wins_over_postgres_global_config(monkeypatch: pytest.MonkeyPatch) -> None:
    """工厂按 URL 方言选分支：全局 DATABASE_TYPE=postgres 时传入 SQLite URL 仍得到开启外键 PRAGMA 的 SQLite 引擎。

    回归 M2g：此前工厂按全局 settings.DATABASE_TYPE 选分支，全局 postgres + 显式 SQLite URL 会把
    连接池参数交给 SQLite 引擎抛 TypeError（仅在 PostgreSQL 模式下暴露）。monkeypatch 用完自动恢复配置。
    """
    monkeypatch.setattr(settings, "DATABASE_TYPE", "postgres")
    async_eng, _ = create_async_engine_and_session("sqlite+aiosqlite:///:memory:")
    try:
        assert async_eng.dialect.name == "sqlite"
        async with async_eng.begin() as conn:
            assert (await conn.execute(text("PRAGMA foreign_keys"))).scalar_one() == 1
    finally:
        await async_eng.dispose()


def test_migrated_config_defaults() -> None:
    """配置平移后的默认值：沿用旧版变量名、共享 Redis DB 隔离、无私人域名、无上游演示域名。"""
    fields = Settings.model_fields
    assert fields["OPENVIKING_BASE_URL"].default == "http://localhost:1933"
    assert "19951112.xyz" not in fields["OPENVIKING_BASE_URL"].default
    assert fields["OPENVIKING_ROOT_KEY"].default == ""
    assert fields["HTTP_TIMEOUT_SECONDS"].default == 20.0
    assert fields["FIRST_ADMIN_USERNAME"].default == ""
    assert fields["FIRST_ADMIN_PASSWORD"].default == ""
    assert fields["OV_CRYPTO_SECRET"].default == ""
    assert fields["REDIS_DB_NAME"].default == 1
    assert fields["REDIS_KEY_PREFIX"].default == "ov_dash:"
    assert fields["DATABASE_TYPE"].default == "sqlite"
    assert fields["TITLE"].default == "OpenViking Dashboard"
    assert fields["ALLOWED_HOSTS"].default == ["localhost", "127.0.0.1", "[::1]"]
    assert fields["OAUTH_ALLOWED_HOSTS"].default == ["localhost", "127.0.0.1", "[::1]"]
    assert fields["SCHEDULER_ALLOW_CODE_EXEC"].default is False

    s = Settings(_env_file=None, REDIS_HOST="redis.internal", REDIS_PASSWORD="p@ss", REDIS_DB_NAME=1)
    assert s.REDIS_URI == "redis://:p%40ss@redis.internal:6379/1"
    # ALLOWED_HOSTS 支持环境变量/初始化参数覆写
    assert Settings(_env_file=None, ALLOWED_HOSTS=["dash.example.com"], ALLOW_LOCALHOST_HOSTS=False).ALLOWED_HOSTS == ["dash.example.com"]

    # 已裁决移除的配置项：演示模式不是 Settings 字段（由 sys_param.demo_enable 参数控制）；
    # AI 模块配置随模块裁剪；被更正的备选命名不得残留
    for removed in (
        "DEMO_ENABLE",
        "OPENAI_API_KEY",
        "OPENAI_MODEL",
        "OPENAI_BASE_URL",
        "ADMIN_USERNAME",
        "ADMIN_PASSWORD",
        "OPENVIKING_ROOT_API_KEY",
        "OPENVIKING_TIMEOUT_SECONDS",
    ):
        assert removed not in fields, f"不应存在的配置项: {removed}"


def test_ov_crypto_secret_is_isolated_from_fa_secrets() -> None:
    """C4：OV_CRYPTO_SECRET 独立承接旧版 SECRET_KEY，不与 FA 的 SECRET_KEY / DATA_ENCRYPTION_KEY 互相兜底。"""
    only_jwt = Settings(_env_file=None, SECRET_KEY="jwt-only", DATA_ENCRYPTION_KEY=None, OV_CRYPTO_SECRET="")
    assert only_jwt.OV_CRYPTO_SECRET == ""  # 不从 SECRET_KEY 派生

    only_ov = Settings(_env_file=None, SECRET_KEY="jwt-2", OV_CRYPTO_SECRET="ov-legacy-only")
    assert only_ov.SECRET_KEY == "jwt-2"  # 不反向写入 JWT 密钥
    assert only_ov.DATA_ENCRYPTION_KEY is None  # 不反向写入 FA 数据加密主密钥

    isolated = Settings(
        _env_file=None,
        SECRET_KEY="jwt-secret-only",
        DATA_ENCRYPTION_KEY="fa-hkdf-key-only",
        OV_CRYPTO_SECRET="ov-legacy-sha256-key-only",
    )
    assert len({isolated.SECRET_KEY, isolated.DATA_ENCRYPTION_KEY, isolated.OV_CRYPTO_SECRET}) == 3


def test_bcrypt_dependency_available_for_m3() -> None:
    """bcrypt 核心依赖已就绪，可验证现网 $2b$ 密码哈希。"""
    hashed = bcrypt.hashpw(b"secret-pass", bcrypt.gensalt(rounds=4))
    assert hashed.startswith(b"$2b$")
    assert bcrypt.checkpw(b"secret-pass", hashed) is True
    assert bcrypt.checkpw(b"wrong-pass", hashed) is False


def test_register_frontend_missing_and_existing_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """回归修复上游 app.frontend() AttributeError：目录存在或不存在均安全运行。"""
    missing_dir = tmp_path / "no-such-dist"
    monkeypatch.setattr(path_conf, "FRONTEND_DIST_DIR", missing_dir)
    app_missing = FastAPI()
    register_frontend(app_missing)
    assert not any(isinstance(r, Mount) and r.name == "frontend" for r in app_missing.routes)

    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    (dist_dir / "index.html").write_text("<html><body>OpenViking Dashboard</body></html>", encoding="utf-8")
    monkeypatch.setattr(path_conf, "FRONTEND_DIST_DIR", dist_dir)

    app_with_dist = FastAPI()
    register_frontend(app_with_dist)
    assert any(isinstance(r, Mount) and r.name == "frontend" for r in app_with_dist.routes)

    with TestClient(app_with_dist) as client:
        resp = client.get("/")
        assert resp.status_code == 200
        assert "OpenViking Dashboard" in resp.text


def _template_keys(path: Path) -> list[str]:
    keys = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip().lstrip("#").strip()
        key, sep, _ = stripped.partition("=")
        if sep and key.isidentifier() and key.isupper():
            keys.append(key)
    return keys


def _load_template(monkeypatch: pytest.MonkeyPatch, path: Path, **overrides) -> Settings:
    keys = _template_keys(path)
    for key in keys:  # 屏蔽进程环境变量，确保读到的是模板值 + 代码默认值
        monkeypatch.delenv(key, raising=False)
    return Settings(_env_file=path, **overrides)


def test_env_example_templates_match_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """两份 .env 模板的每个键都是有效的 Settings 字段，且取值可被正确解析。"""
    backend_template = path_conf.ENV_DIR / ".env.example"
    root_template = path_conf.BASE_DIR.parent / ".env.example"
    fields = set(Settings.model_fields)
    assert not (_NON_SETTINGS_KEYS & fields), "豁免清单中的键不应同时是 Settings 字段"
    for template in (backend_template, root_template):
        keys = _template_keys(template)
        assert {"SECRET_KEY", "OV_CRYPTO_SECRET", "OPENVIKING_BASE_URL", "REDIS_DB_NAME"} <= set(keys)
        unknown = sorted(set(keys) - fields - _NON_SETTINGS_KEYS)
        assert not unknown, f"{template.name} 含 Settings 不认识的键: {unknown}"

    # 后端开发模板：原样即可启动
    dev = _load_template(monkeypatch, backend_template)
    assert dev.ENVIRONMENT == EnvironmentEnum.DEV
    assert dev.DATABASE_TYPE == "sqlite"
    assert dev.REDIS_DB_NAME == 1
    assert dev.REDIS_KEY_PREFIX == "ov_dash:"
    assert dev.HTTP_TIMEOUT_SECONDS == 20.0
    assert dev.OPENVIKING_BASE_URL == "http://localhost:1933"
    assert dev.ALLOWED_HOSTS == ["localhost", "127.0.0.1", "[::1]"]
    validate_settings(dev)
    # 模板里的占位密钥必须登记为示例值：照抄模板上生产时才会被启动校验拒绝
    assert dev.SECRET_KEY in EXAMPLE_SECRETS
    assert dev.OV_CRYPTO_SECRET in EXAMPLE_SECRETS

    # 根部署模板：生产默认值正确，占位密钥未替换时拒绝启动，补齐必填项后通过
    prod = _load_template(monkeypatch, root_template)
    assert prod.ENVIRONMENT == EnvironmentEnum.PROD
    assert prod.DATABASE_TYPE == "postgres"
    assert prod.REDIS_DB_NAME == 1
    assert prod.HTTP_TIMEOUT_SECONDS == 20.0
    assert prod.DEBUG is False
    with pytest.raises(ConfigError):
        validate_settings(prod)
    validate_settings(
        _load_template(
            monkeypatch,
            root_template,
            SECRET_KEY="unit-test-jwt-secret-key-not-a-real-secret",
            OV_CRYPTO_SECRET="unit-test-ov-crypto-secret-not-a-real-secret",
            OPENVIKING_ROOT_KEY="unit-test-ov-root-key",
            FIRST_ADMIN_USERNAME="root-admin",
            FIRST_ADMIN_PASSWORD="S3cret-pass-word",
        )
    )


def test_demo_mode_is_off_on_freshly_initialized_db(test_client: TestClient, auth_headers: dict[str, str]) -> None:
    """演示模式由 sys_param 表的 demo_enable 参数控制（非环境变量）。

    全新初始化的库该参数种子为 off；按真实 lifespan 顺序装载进 Redis 后，中间件读到的演示模式为关闭，
    来自非白名单 IP 的已认证写请求不会被「演示环境，禁止操作」拦截。
    """
    redis = test_client.app.state.redis
    portal = test_client.portal
    assert portal is not None
    demo_key = f"{RedisInitKeyConfig.SYSTEM_CONFIG.key}:{SysParamKey.DEMO_ENABLE.value}"

    async def _read_seed_value() -> str | None:
        async with async_db_session() as session:
            stmt = select(ParamsModel.config_value).where(ParamsModel.config_key == SysParamKey.DEMO_ENABLE.value)
            return (await session.execute(stmt)).scalar_one()

    assert portal.call(_read_seed_value) == "off"

    # 与 lifespan 一致：把种子参数同步进 Redis，再走中间件同一读取路径（mget）解析
    portal.call(partial(ParamsService.init_cache, redis=redis))
    raw_demo = portal.call(redis.get, demo_key)
    assert raw_demo is not None
    assert json.loads(raw_demo)["config_value"] == "off"

    class _MgetRedis:
        async def mget(self, *keys: str) -> list:
            return [await redis.get(key) for key in keys]

    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(redis=_MgetRedis())))
    async def _load() -> dict:
        return await M.RequestLogMiddleware._load_config(request)  # type: ignore[arg-type]

    config = portal.call(_load)
    assert config[SysParamKey.DEMO_ENABLE] is False

    # 对照组：同一读取路径能识别 on，证明上面的 False 不是解析失效造成的假阴性
    portal.call(redis.set, demo_key, json.dumps({"status": 0, "config_value": "on"}))
    try:
        assert portal.call(_load)[SysParamKey.DEMO_ENABLE] is True
    finally:
        portal.call(redis.set, demo_key, raw_demo)
    assert portal.call(_load)[SysParamKey.DEMO_ENABLE] is False

    resp = test_client.post("/system/notice/read", json={}, headers=auth_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["success"] is True
    assert "演示环境" not in body["msg"]


def test_retained_endpoints_smoke_via_test_client(test_client: TestClient) -> None:
    """使用 TestClient 调通保留的基础接口（健康检查 + 登录），且已裁剪路径返回 404。"""
    health = test_client.get("/monitor/health/check/")
    assert health.status_code == 200, health.text
    health_body = health.json()
    assert health_body["success"] is True
    assert health_body["code"] == 0
    assert health_body["data"]["db_status"] == 1
    assert health_body["data"]["redis_status"] == 1
    assert health_body["data"]["name"] == "OpenViking Dashboard"

    login = test_client.post(
        "/system/auth/login",
        data={"username": "admin", "password": "admin123"},
    )
    assert login.status_code == 200, login.text
    login_body = login.json()
    assert login_body["success"] is True
    assert login_body["data"]["access_token"]

    for pruned_path in ("/ai/chat/sessions", "/generator/gencode/list", "/ops/ssh/list", "/task/cronjob/list"):
        assert test_client.get(pruned_path).status_code == 404
