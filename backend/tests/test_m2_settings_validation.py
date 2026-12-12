"""M2 启动配置校验（app/config/validation.py）：逐条规则 + 多问题合并报告 + 先于 DB/Redis 执行。"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app import lifespan
from app.common.enums import EnvironmentEnum
from app.config.setting import Settings
from app.config.validation import EXAMPLE_SECRETS, ConfigError, validate_settings

PROD = {"ENVIRONMENT": EnvironmentEnum.PROD}
ADMIN_PAIR = {"FIRST_ADMIN_USERNAME": "root-admin", "FIRST_ADMIN_PASSWORD": "S3cret-pass-word"}


def _settings(**overrides) -> Settings:
    base: dict = {
        "_env_file": None,
        "ENVIRONMENT": EnvironmentEnum.DEV,
        "SECRET_KEY": "unit-test-jwt-secret-key-not-a-real-secret",
        "OV_CRYPTO_SECRET": "unit-test-ov-crypto-secret-not-a-real-secret",
        "OPENVIKING_ROOT_KEY": "unit-test-ov-root-key",
        "FIRST_ADMIN_USERNAME": "",
        "FIRST_ADMIN_PASSWORD": "",
    }
    base.update(overrides)
    return Settings(**base)


def _problems(excinfo: pytest.ExceptionInfo[ConfigError]) -> list[str]:
    lines = str(excinfo.value).splitlines()
    assert lines[0] == "启动配置校验失败："
    return [line for line in lines[1:] if line.startswith("- ")]


def test_dev_config_passes() -> None:
    validate_settings(_settings())


def test_prod_config_passes_with_admin_pair_and_real_secrets() -> None:
    validate_settings(_settings(**PROD, **ADMIN_PAIR))


@pytest.mark.parametrize(
    "overrides",
    [{"FIRST_ADMIN_USERNAME": "admin"}, {"FIRST_ADMIN_PASSWORD": "secret"}],
    ids=["only_username", "only_password"],
)
def test_admin_pair_must_be_configured_together(overrides: dict) -> None:
    with pytest.raises(ConfigError) as excinfo:
        validate_settings(_settings(**overrides))
    assert _problems(excinfo) == ["- FIRST_ADMIN_USERNAME / FIRST_ADMIN_PASSWORD 必须成对配置"]


def test_ov_crypto_secret_required_in_every_environment() -> None:
    for environment in (EnvironmentEnum.DEV, EnvironmentEnum.PROD):
        with pytest.raises(ConfigError) as excinfo:
            validate_settings(_settings(ENVIRONMENT=environment, OV_CRYPTO_SECRET="   ", **ADMIN_PAIR))
        assert any("OV_CRYPTO_SECRET 不能为空" in p for p in _problems(excinfo))


@pytest.mark.parametrize("bad_secret", ["", "   ", *sorted(EXAMPLE_SECRETS)])
def test_prod_rejects_empty_or_example_secret_key(bad_secret: str) -> None:
    with pytest.raises(ConfigError) as excinfo:
        validate_settings(_settings(**PROD, **ADMIN_PAIR, SECRET_KEY=bad_secret))
    assert any("SECRET_KEY 不能为空或示例值" in p for p in _problems(excinfo))


@pytest.mark.parametrize("bad_secret", sorted(EXAMPLE_SECRETS))
def test_prod_rejects_example_ov_crypto_secret(bad_secret: str) -> None:
    with pytest.raises(ConfigError) as excinfo:
        validate_settings(_settings(**PROD, **ADMIN_PAIR, OV_CRYPTO_SECRET=bad_secret))
    assert any("OV_CRYPTO_SECRET 不能使用示例值" in p for p in _problems(excinfo))


def test_prod_requires_openviking_root_key() -> None:
    with pytest.raises(ConfigError) as excinfo:
        validate_settings(_settings(**PROD, **ADMIN_PAIR, OPENVIKING_ROOT_KEY=""))
    assert any("OPENVIKING_ROOT_KEY 不能为空" in p for p in _problems(excinfo))


@pytest.mark.parametrize(
    "overrides",
    [{}, {"FIRST_ADMIN_USERNAME": "admin"}, {"FIRST_ADMIN_PASSWORD": "secret"}],
    ids=["both_empty", "only_username", "only_password"],
)
def test_prod_requires_admin_pair(overrides: dict) -> None:
    with pytest.raises(ConfigError) as excinfo:
        validate_settings(_settings(**PROD, **overrides))
    problems = _problems(excinfo)
    assert any("生产环境必须配置 FIRST_ADMIN_USERNAME 与 FIRST_ADMIN_PASSWORD" in p for p in problems)


def test_dev_does_not_enforce_prod_only_rules() -> None:
    # 开发环境：示例 JWT 密钥、空 ROOT KEY、不配置超管均允许启动
    validate_settings(_settings(SECRET_KEY=sorted(EXAMPLE_SECRETS)[0], OPENVIKING_ROOT_KEY=""))


def test_example_secret_values_are_rejected_in_prod() -> None:
    for example in EXAMPLE_SECRETS:
        with pytest.raises(ConfigError):
            validate_settings(_settings(**PROD, **ADMIN_PAIR, SECRET_KEY=example, OV_CRYPTO_SECRET=example))


def test_all_problems_are_reported_together() -> None:
    with pytest.raises(ConfigError) as excinfo:
        validate_settings(
            _settings(
                **PROD,
                SECRET_KEY="fastapiadmin-dev-secret-key-do-not-use-in-production",
                OV_CRYPTO_SECRET="",
                OPENVIKING_ROOT_KEY="",
                FIRST_ADMIN_USERNAME="admin",
                FIRST_ADMIN_PASSWORD="",
            )
        )
    problems = _problems(excinfo)
    assert len(problems) == 5
    assert any("必须成对配置" in p for p in problems)
    assert any("生产环境必须配置 FIRST_ADMIN_USERNAME" in p for p in problems)
    assert any("OV_CRYPTO_SECRET 不能为空" in p for p in problems)
    assert any("SECRET_KEY 不能为空或示例值" in p for p in problems)
    assert any("OPENVIKING_ROOT_KEY 不能为空" in p for p in problems)


async def test_lifespan_validates_config_before_db_and_redis() -> None:
    """lifespan 第一步执行配置校验：失败时 DB / Redis 初始化均不得被触发。"""
    app = SimpleNamespace(state=SimpleNamespace(redis=object()))
    init_db = AsyncMock()
    redis_connect = AsyncMock()
    with (
        patch("app.validate_settings", side_effect=ConfigError("启动配置校验失败：\n- boom")) as check,
        patch("app.scripts.initialize.InitializeData.init_db", new=init_db),
        patch("app.core.redis_crud.redis_connect", new=redis_connect),
    ):
        with pytest.raises(ConfigError, match="boom"):
            async with lifespan(app):
                pass
    check.assert_called_once_with()
    init_db.assert_not_awaited()
    redis_connect.assert_not_awaited()
