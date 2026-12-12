"""M3b.2 参数与响应校验异常不得带出提交值（DEC-039）。

FastAPI 交给异常处理器的每条校验错误都带 ``input``（用户提交的原始值）：新口令不满足长度时是口令明文，
请求体出现多余字段时是该字段的值，请求体整体类型不符时是整段请求体。上游处理器把 ``exc.errors()``
原样写进应用日志并在非 PROD 环境放进响应 ``data``。
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, Field

from app.common.enums import EnvironmentEnum
from app.config.setting import settings
from app.core.exceptions import sanitize_validation_errors
from app.core.logger import logger

SHORT_PASSWORD = "S3!rt"  # 不满足 8–128 位的新口令
OLD_PASSWORD = "Old-Pass-123"
EXTRA_FIELD_VALUE = "LEAK-EXTRA-FIELD-7f3a"
WHOLE_BODY_PASSWORD = "LEAK-WHOLE-BODY-PASS-91be"
NAME_TOO_LONG = "VISIBLE-NAME-TOO-LONG"
RESPONSE_SECRET = "ov-live-key-LEAK-RESPONSE-5c2d"
DOC_URL = "https://errors.pydantic.dev/2.12/v/string_too_long"


class ProbeChangePassword(BaseModel):
    """与 M6 的 ``POST /ov_user/change-password`` 同形的请求模型：禁止多余字段，新口令 8–128 位。"""

    model_config = ConfigDict(extra="forbid")

    old_password: str
    new_password: str = Field(min_length=8, max_length=128)


class ProbeName(BaseModel):
    """普通字段（非敏感）：用于区分 DEV 与非 DEV 环境对 ``input`` 的处理。"""

    name: str = Field(max_length=5)


class ProbeOut(BaseModel):
    count: int


# ---------------------------------------------------------------------------
# 探针路由
# ---------------------------------------------------------------------------


def _install_probes(app: FastAPI) -> None:
    if getattr(app.state, "m3b2_probes_installed", False):
        return
    router = APIRouter()

    @router.post("/m3probe/change-password")
    async def change_password(body: ProbeChangePassword) -> dict[str, bool]:
        return {"ok": True}

    @router.post("/m3probe/name")
    async def name(body: ProbeName) -> dict[str, str]:
        return {"name": body.name}

    @router.get("/m3probe/bad-response", response_model=ProbeOut)
    async def bad_response() -> dict[str, str]:
        # 服务端产出的响应不符合 response_model：字段里是一个像密钥的值（凭证揭露接口的明文 key）
        return {"count": RESPONSE_SECRET}

    app.router.routes[0:0] = list(router.routes)
    app.state.m3b2_probes_installed = True


@pytest.fixture
def probe_client(test_client: TestClient) -> TestClient:
    _install_probes(test_client.app)
    return test_client


@contextmanager
def _captured_logs(level: str = "ERROR") -> Iterator[list[str]]:
    """捕获应用日志，连堆栈一起断言（显式带出 {exception}，并开启 diagnose / backtrace）。"""
    lines: list[str] = []
    sink_id = logger.add(lambda message: lines.append(str(message)), level=level, format="{level} {name}: {message}\n{exception}", diagnose=True, backtrace=True)
    try:
        yield lines
    finally:
        logger.remove(sink_id)


@pytest.fixture
def _dev_environment() -> Iterator[None]:
    """锁定为 DEV 环境，不依赖运行测试时的实际配置。"""
    previous = settings.ENVIRONMENT
    settings.ENVIRONMENT = EnvironmentEnum.DEV
    try:
        yield
    finally:
        settings.ENVIRONMENT = previous


# ---------------------------------------------------------------------------
# sanitize_validation_errors（纯函数）
# ---------------------------------------------------------------------------


def _error(**overrides: Any) -> dict[str, Any]:
    error: dict[str, Any] = {"type": "string_too_short", "loc": ("body", "name"), "msg": "String should have at least 8 characters", "input": "visible", "url": DOC_URL}
    error.update(overrides)
    return error


def test_sanitize_drops_input_of_sensitive_field_in_any_environment() -> None:
    previous = settings.ENVIRONMENT
    try:
        for environment in (EnvironmentEnum.DEV, EnvironmentEnum.PROD):
            settings.ENVIRONMENT = environment
            for loc in (("body", "new_password"), ("body", 4, "password"), ("body", "nested", "OV_USER_KEY")):
                out = sanitize_validation_errors([_error(loc=loc, input="plain-secret")])
                assert "input" not in out[0], (environment, loc)
    finally:
        settings.ENVIRONMENT = previous


def test_sanitize_drops_input_when_error_sits_on_whole_body() -> None:
    """loc 里没有字段名（错误落在整个请求体上）时删除 input：它可能是整段请求体。"""
    previous = settings.ENVIRONMENT
    settings.ENVIRONMENT = EnvironmentEnum.DEV
    try:
        out = sanitize_validation_errors([_error(type="model_attributes_type", loc=("body",), input={"new_password": "plain-secret"})])
    finally:
        settings.ENVIRONMENT = previous
    assert out[0]["loc"] == ("body",)
    assert "input" not in out[0]


def test_sanitize_drops_container_input_in_dev() -> None:
    """容器型 input（dict / list / set / tuple）里可能嵌着别的敏感字段，DEV 下也删除。"""
    previous = settings.ENVIRONMENT
    settings.ENVIRONMENT = EnvironmentEnum.DEV
    try:
        for container in ({"password": "x"}, ["x"], {"x"}, ("x",)):
            out = sanitize_validation_errors([_error(loc=("body", "tags"), input=container)])
            assert "input" not in out[0]
    finally:
        settings.ENVIRONMENT = previous


def test_sanitize_drops_extra_field_input_in_dev() -> None:
    """多余字段（extra_forbidden）的键名由客户端自定，按键名判断不了它的值是否敏感：DEV 下也删除。"""
    previous = settings.ENVIRONMENT
    settings.ENVIRONMENT = EnvironmentEnum.DEV
    try:
        out = sanitize_validation_errors([_error(type="extra_forbidden", loc=("body", "unexpected_field"), input="plain-secret")])
    finally:
        settings.ENVIRONMENT = previous
    assert "input" not in out[0]
    assert out[0]["type"] == "extra_forbidden" and out[0]["loc"] == ("body", "unexpected_field")


def test_sanitize_keeps_plain_input_in_dev_and_drops_it_outside_dev() -> None:
    previous = settings.ENVIRONMENT
    try:
        settings.ENVIRONMENT = EnvironmentEnum.DEV
        assert sanitize_validation_errors([_error()])[0]["input"] == "visible"
        settings.ENVIRONMENT = EnvironmentEnum.PROD
        assert "input" not in sanitize_validation_errors([_error()])[0]
    finally:
        settings.ENVIRONMENT = previous


def test_sanitize_always_drops_url_and_keeps_the_rest() -> None:
    previous = settings.ENVIRONMENT
    settings.ENVIRONMENT = EnvironmentEnum.DEV
    try:
        out = sanitize_validation_errors(
            [
                _error(
                    type="string_too_short",
                    loc=("body", "name"),
                    msg="String should have at least 8 characters",
                    input="visible",
                    ctx={"field_type": "String", "min_length": 8},
                )
            ]
        )
    finally:
        settings.ENVIRONMENT = previous
    assert out == [
        {
            "type": "string_too_short",
            "loc": ("body", "name"),
            "msg": "String should have at least 8 characters",
            "input": "visible",
            "ctx": {"field_type": "String", "min_length": 8},
        }
    ]


def test_sanitize_returns_new_dicts_and_leaves_input_untouched() -> None:
    errors = [_error(loc=("body", "password"), input="plain-secret")]
    out = sanitize_validation_errors(errors)
    assert out is not errors and out[0] is not errors[0]
    assert errors[0]["input"] == "plain-secret" and "url" in errors[0]
    assert sanitize_validation_errors([]) == []


# ---------------------------------------------------------------------------
# 参数校验异常：HTTP 层
# ---------------------------------------------------------------------------


def _assert_validation_log(lines: list[str]) -> None:
    assert any("[参数验证异常]" in line for line in lines), "未捕获到参数验证异常日志"


def test_short_new_password_never_reaches_response_or_log(probe_client: TestClient, _dev_environment: None) -> None:
    with _captured_logs() as lines:
        resp = probe_client.post(
            "/m3probe/change-password",
            json={"old_password": OLD_PASSWORD, "new_password": SHORT_PASSWORD},
        )
    assert resp.status_code == 422
    _assert_validation_log(lines)

    body = resp.text
    assert SHORT_PASSWORD not in body
    assert SHORT_PASSWORD not in "\n".join(lines)
    # 排错所需的字段仍然可读
    error = resp.json()["data"][0]
    assert error["loc"] == ["body", "new_password"]
    assert error["type"] == "string_too_short"
    assert "8" in error["msg"]
    assert "url" not in error


def test_extra_field_value_never_reaches_response_or_log(probe_client: TestClient, _dev_environment: None) -> None:
    with _captured_logs() as lines:
        resp = probe_client.post(
            "/m3probe/change-password",
            json={"old_password": OLD_PASSWORD, "new_password": "New-Pass-456", "unexpected_field": EXTRA_FIELD_VALUE},
        )
    assert resp.status_code == 422
    _assert_validation_log(lines)

    assert EXTRA_FIELD_VALUE not in resp.text
    assert EXTRA_FIELD_VALUE not in "\n".join(lines)
    error = resp.json()["data"][0]
    assert error["loc"] == ["body", "unexpected_field"]
    assert error["type"] == "extra_forbidden"


def test_whole_body_never_reaches_response_or_log(probe_client: TestClient, _dev_environment: None) -> None:
    """请求体整体类型不符（发了一个数组）：input 是整段请求体，里面可能带口令或令牌。"""
    with _captured_logs() as lines:
        resp = probe_client.post("/m3probe/change-password", json=[{"new_password": WHOLE_BODY_PASSWORD}])
    assert resp.status_code == 422
    _assert_validation_log(lines)

    assert WHOLE_BODY_PASSWORD not in resp.text
    assert WHOLE_BODY_PASSWORD not in "\n".join(lines)
    error = resp.json()["data"][0]
    assert error["loc"] == ["body"]


def test_plain_field_input_kept_in_dev(probe_client: TestClient, _dev_environment: None) -> None:
    resp = probe_client.post("/m3probe/name", json={"name": NAME_TOO_LONG})
    assert resp.status_code == 422
    error = resp.json()["data"][0]
    assert error["loc"] == ["body", "name"]
    assert error["input"] == NAME_TOO_LONG


def test_plain_field_input_dropped_outside_dev(probe_client: TestClient) -> None:
    previous = settings.ENVIRONMENT
    settings.ENVIRONMENT = EnvironmentEnum.PROD
    try:
        with _captured_logs() as lines:
            resp = probe_client.post("/m3probe/name", json={"name": NAME_TOO_LONG})
    finally:
        settings.ENVIRONMENT = previous
    assert resp.status_code == 422
    error = resp.json()["data"][0]
    assert error["loc"] == ["body", "name"]
    assert error["type"] == "string_too_long"
    assert "input" not in error
    assert NAME_TOO_LONG not in resp.text
    _assert_validation_log(lines)
    assert NAME_TOO_LONG not in "\n".join(lines)


def test_builtin_login_missing_fields_still_422_with_readable_msg(test_client: TestClient, _dev_environment: None) -> None:
    """FA 内置接口不回归：缺少字段仍是 422，msg 可读。"""
    with _captured_logs():
        resp = test_client.post("/system/auth/login", data={})
    assert resp.status_code == 422
    msg = resp.json()["msg"]
    assert isinstance(msg, str) and msg
    assert "Field required" in msg or "field required" in msg.lower()


# ---------------------------------------------------------------------------
# 响应校验异常
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("environment", [EnvironmentEnum.DEV, EnvironmentEnum.PROD])
def test_response_validation_error_never_logs_response_data(probe_client: TestClient, environment: EnvironmentEnum) -> None:
    """响应数据由服务端产生（可能是凭证揭露接口的明文 key）：任何环境都不进日志。"""
    previous = settings.ENVIRONMENT
    settings.ENVIRONMENT = environment
    try:
        with _captured_logs() as lines:
            resp = probe_client.get("/m3probe/bad-response")
    finally:
        settings.ENVIRONMENT = previous
    assert resp.status_code == 500
    assert resp.json()["msg"] == "服务器响应格式错误"

    logged = [line for line in lines if "[响应验证异常]" in line]
    assert logged, "未捕获到响应验证异常日志"
    assert RESPONSE_SECRET not in "\n".join(lines)
    # 出错位置仍然可读
    assert '"count"' in "\n".join(logged) or "'count'" in "\n".join(logged)


def test_response_validation_error_log_is_json_inspectable(probe_client: TestClient, _dev_environment: None) -> None:
    """日志里的 errors 仍是结构化信息：去掉 input 与 url 后，type / loc / msg 保留。"""
    with _captured_logs() as lines:
        probe_client.get("/m3probe/bad-response")
    line = next(line for line in lines if "[响应验证异常]" in line)
    assert "int_parsing" in line
    assert "errors.pydantic.dev" not in line


def test_probe_response_secret_is_a_real_secret_shape() -> None:
    """守卫：探针里的「像密钥的值」不含探针名本身，避免断言因前缀巧合而恒真。"""
    payload = json.dumps({"count": RESPONSE_SECRET})
    assert RESPONSE_SECRET in payload and "m3probe" not in payload
