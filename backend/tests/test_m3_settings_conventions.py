"""M3a.5 配置默认值与迁移约定（DEC-042a / DEC-045 / DEC-048）。

- ``OAUTH_DEFAULT_ROLE_IDS`` 默认由 ``[2]``（FA「管理员」角色）改为 ``[]``；
- ``SQLITE_BUSY_TIMEOUT_MS`` 加下界约束（``ge=0``）；
- ``PASSWORD_IMPORT_DEFAULT`` 不再保留固定默认值：未显式配置时每次构造随机生成，
  PROD 环境的启动校验拒绝公开口令。
"""

from types import SimpleNamespace

import pytest
from pydantic import ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

import app.modules.system.auth.service as auth_service
from app.common.enums import EnvironmentEnum
from app.config.path_conf import BASE_DIR
from app.config.setting import Settings, settings
from app.config.validation import ConfigError, validate_settings

PROD = {"ENVIRONMENT": EnvironmentEnum.PROD}
ADMIN_PAIR = {"FIRST_ADMIN_USERNAME": "root-admin", "FIRST_ADMIN_PASSWORD": "S3cret-pass-word"}
# 公开可知的口令：上游默认值与常见公开口令（规格写在这里，不引用实现里的常量）
PUBLIC_IMPORT_PASSWORDS = ["123456", "admin123", "password"]
RANDOM_PASSWORD_MIN_BYTES = 16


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
    return [line for line in str(excinfo.value).splitlines() if line.startswith("- ")]


# ── OAUTH_DEFAULT_ROLE_IDS（DEC-045） ──


def test_oauth_default_role_ids_is_empty() -> None:
    assert Settings.model_fields["OAUTH_DEFAULT_ROLE_IDS"].default == []
    assert _settings().OAUTH_DEFAULT_ROLE_IDS == []


def test_oauth_default_role_ids_is_still_configurable() -> None:
    assert _settings(OAUTH_DEFAULT_ROLE_IDS=[3]).OAUTH_DEFAULT_ROLE_IDS == [3]


async def _capture_auto_registered_role_ids(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    captured: dict[str, list[int]] = {}

    class _Service:
        def __init__(self, *args: object) -> None: pass

        async def create(self, data: object) -> None:
            captured["role_ids"] = list(getattr(data, "role_ids"))

        async def get(self, **kwargs: object) -> object:
            return SimpleNamespace(id=1)

    monkeypatch.setattr(auth_service, "UserService", _Service)
    monkeypatch.setattr(auth_service, "UserCRUD", _Service)
    await auth_service.auto_register_login_user(db=object(), username="oauth_user", display_name="N", fail_msg="注册失败")
    return captured["role_ids"]


async def test_oauth_auto_registered_user_gets_no_role_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """行为变化：第三方登录自动注册的用户不再默认拿到 FA「管理员」角色（role_id=2）。"""
    monkeypatch.delenv("OAUTH_DEFAULT_ROLE_IDS", raising=False)
    monkeypatch.setattr(settings, "OAUTH_DEFAULT_ROLE_IDS", list(Settings.model_fields["OAUTH_DEFAULT_ROLE_IDS"].default))  # 声明的默认值
    assert await _capture_auto_registered_role_ids(monkeypatch) == []


async def test_oauth_auto_registered_user_honors_explicit_role_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "OAUTH_DEFAULT_ROLE_IDS", [3])
    assert await _capture_auto_registered_role_ids(monkeypatch) == [3]


# ── SQLITE_BUSY_TIMEOUT_MS 下界 ──


def test_sqlite_busy_timeout_has_default_and_lower_bound() -> None:
    assert Settings.model_fields["SQLITE_BUSY_TIMEOUT_MS"].default == 500
    assert _settings(SQLITE_BUSY_TIMEOUT_MS=0).SQLITE_BUSY_TIMEOUT_MS == 0
    with pytest.raises(ValidationError, match="SQLITE_BUSY_TIMEOUT_MS"):
        _settings(SQLITE_BUSY_TIMEOUT_MS=-1)


# ── PASSWORD_IMPORT_DEFAULT（DEC-048） ──


def test_pydantic_settings_reports_configured_fields_to_validators(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """机制确认（DEC-048 的判断依据）：校验器执行时，来自任一配置源的字段在 model_fields_set 里，未配置的不在。

    在本项目锁定的 pydantic-settings 版本上实测成立；观测点取校验器内部（判断真正发生的位置），
    因为校验器内对字段赋值会让该字段在构造之后进入 model_fields_set。
    """
    observed: dict[str, bool] = {}

    class _Probe(BaseSettings):
        model_config = SettingsConfigDict(env_file=None, extra="ignore", case_sensitive=True)
        PROBE: str = ""

        @model_validator(mode="after")
        def _record(self) -> "_Probe":
            observed["configured"] = "PROBE" in self.model_fields_set
            return self

    monkeypatch.delenv("PROBE", raising=False)
    assert _Probe().PROBE == ""
    assert observed["configured"] is False  # 未配置：走默认值
    monkeypatch.setenv("PROBE", "from-env")
    assert _Probe().PROBE == "from-env"
    assert observed["configured"] is True  # 环境变量来源
    monkeypatch.delenv("PROBE")  # 环境变量优先级高于 .env 文件，先清掉再测文件来源
    env_file = tmp_path / ".env.probe"
    env_file.write_text("PROBE=from-dotenv\n", encoding="utf-8")
    assert _Probe(_env_file=env_file).PROBE == "from-dotenv"
    assert observed["configured"] is True  # .env 文件来源（部署环境主要用它）
    assert _Probe(PROBE="from-init").PROBE == "from-init"
    assert observed["configured"] is True  # 初始化参数来源


def test_explicitly_configured_import_password_via_env_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PASSWORD_IMPORT_DEFAULT", "configured-via-env-var")
    assert Settings(_env_file=None).PASSWORD_IMPORT_DEFAULT == "configured-via-env-var"


def test_explicitly_configured_import_password_via_dotenv_file_is_kept(tmp_path) -> None:
    env_file = tmp_path / ".env.m3"
    env_file.write_text("PASSWORD_IMPORT_DEFAULT=configured-via-dotenv\n", encoding="utf-8")
    assert Settings(_env_file=env_file).PASSWORD_IMPORT_DEFAULT == "configured-via-dotenv"


def test_import_password_default_is_random_per_construction(monkeypatch: pytest.MonkeyPatch) -> None:
    """未显式配置：两次构造得到的默认值不同，且足够长、不是公开口令。"""
    monkeypatch.delenv("PASSWORD_IMPORT_DEFAULT", raising=False)
    first = _settings().PASSWORD_IMPORT_DEFAULT
    second = _settings().PASSWORD_IMPORT_DEFAULT
    for value in (first, second):
        assert len(value.encode("utf-8")) >= RANDOM_PASSWORD_MIN_BYTES
        assert value.strip().casefold() not in {p.casefold() for p in PUBLIC_IMPORT_PASSWORDS}
    assert first != second


def test_no_fixed_import_password_default_is_kept() -> None:
    assert Settings.model_fields["PASSWORD_IMPORT_DEFAULT"].default in ("", None)


@pytest.mark.parametrize("explicit", ["Import-Default-S3cret-Pass", "123456"], ids=["strong", "public_in_dev"])
def test_explicitly_configured_import_password_is_kept(explicit: str) -> None:
    """显式配置（任何环境）原样保留，不被随机值覆盖；公开口令只在 PROD 被启动校验拒绝。"""
    assert _settings(PASSWORD_IMPORT_DEFAULT=explicit).PASSWORD_IMPORT_DEFAULT == explicit


def test_explicitly_blank_import_password_is_randomized(monkeypatch: pytest.MonkeyPatch) -> None:
    """显式配置成空白等同于没配置：批量导入用户不能拿到空口令。"""
    monkeypatch.setenv("PASSWORD_IMPORT_DEFAULT", "   ")
    value = Settings(_env_file=None).PASSWORD_IMPORT_DEFAULT
    assert len(value.encode("utf-8")) >= RANDOM_PASSWORD_MIN_BYTES


@pytest.mark.parametrize("public", [*PUBLIC_IMPORT_PASSWORDS, " Admin123 ", "PASSWORD"], ids=["123456", "admin123", "password", "padded_mixed_case", "upper"])
def test_prod_rejects_public_import_password(public: str) -> None:
    with pytest.raises(ConfigError) as excinfo:
        validate_settings(_settings(**PROD, **ADMIN_PAIR, PASSWORD_IMPORT_DEFAULT=public))
    assert len(_problems(excinfo)) == 1
    assert "PASSWORD_IMPORT_DEFAULT" in _problems(excinfo)[0]


def test_prod_accepts_random_or_strong_import_password() -> None:
    validate_settings(_settings(**PROD, **ADMIN_PAIR))  # 未显式配置 → 随机值
    validate_settings(_settings(**PROD, **ADMIN_PAIR, PASSWORD_IMPORT_DEFAULT="Import-Default-S3cret-Pass"))


def test_dev_does_not_enforce_public_import_password_rule() -> None:
    validate_settings(_settings(PASSWORD_IMPORT_DEFAULT="123456"))


def test_runtime_settings_have_no_public_import_password() -> None:
    """进程内全局配置（测试环境未显式配置该字段）：默认值不再是公开口令 123456。"""
    assert len(settings.PASSWORD_IMPORT_DEFAULT.encode("utf-8")) >= RANDOM_PASSWORD_MIN_BYTES
    assert settings.PASSWORD_IMPORT_DEFAULT not in PUBLIC_IMPORT_PASSWORDS


def test_readme_documents_import_password_convention() -> None:
    """DEC-048 的代价须写进使用说明：随机默认口令没有人知道，导入后由管理员逐个重置。"""
    text = (BASE_DIR / "README.md").read_text(encoding="utf-8")
    sections = text.split("## 用户导入的默认口令", 1)
    assert len(sections) == 2, "backend/README.md 应有「用户导入的默认口令」小节"
    body = sections[1].split("\n## ", 1)[0]
    for phrase in ("PASSWORD_IMPORT_DEFAULT", "随机", "重置密码", "公开口令"):
        assert phrase in body, f"「用户导入的默认口令」缺少要点: {phrase}"
