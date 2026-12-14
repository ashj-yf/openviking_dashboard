import json
import re
import time
from collections.abc import Callable, Coroutine
from typing import Any, TypedDict

from fastapi import Request, Response
from fastapi.routing import APIRoute

from app.config.setting import settings
from app.core.database import async_db_session
from app.core.logger import logger
from app.core.request_path import get_endpoint_path
from app.core.sensitive_keys import SENSITIVE_KEYS
from app.utils.ip_local_util import get_client_ip

_SENSITIVE_KEYS = SENSITIVE_KEYS
_REDACTED = "******"
# 操作日志记录在请求作用域中的暂存键：路由处组装并脱敏后挂上，冲刷中间件在请求事务结束后取走落库
OPERATION_LOG_SCOPE_KEY = "openviking_dashboard_operation_log"
# 请求体是裸 JSON 字符串（令牌本身）的端点，按接口路径匹配：带与不带 /api/v1 前缀的请求是同一个路径
_TOKEN_BODY_ROUTES: frozenset[str] = frozenset({"/system/auth/logout", "/system/auth/token/refresh"})
# JWT 形态：header.payload.signature 三段，段内只有字母、数字、下划线与连字符
_JWT_PATTERN = re.compile(r"^eyJ[\w-]+\.[\w-]+\.[\w-]+$")


def _redact_sensitive(obj: Any) -> Any:
    """递归脱敏 dict/list 中的敏感字段（键名匹配不区分大小写）。"""
    if isinstance(obj, dict):
        return {k: (_REDACTED if str(k).lower() in _SENSITIVE_KEYS else _redact_sensitive(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_redact_sensitive(item) for item in obj]
    return obj


def _mask_bare_string_body(endpoint_path: str, value: str) -> str:
    """顶层裸字符串请求体的屏蔽规则（DEC-019）。

    - 令牌端点（登出、刷新令牌）的请求体就是令牌本身，一律屏蔽；
    - 其余路径上，形如 JWT 的字符串同样屏蔽。
    ``endpoint_path`` 见 :func:`app.core.request_path.get_endpoint_path`。
    """
    if endpoint_path in _TOKEN_BODY_ROUTES or _JWT_PATTERN.match(value):
        return _REDACTED
    return value


def _redact_body(body: Any, endpoint_path: str) -> Any:
    """请求体脱敏：对象与数组按键名递归脱敏，顶层裸字符串按 :func:`_mask_bare_string_body` 处理。"""
    if isinstance(body, str):
        return _mask_bare_string_body(endpoint_path, body)
    return _redact_sensitive(body)


class OperationLogRecord(TypedDict):
    """操作日志落库记录（字段与 OperationLogModel 对应，定义与消费同处）。"""

    username: str
    request_path: str
    request_method: str
    request_payload: str
    response_code: int
    response_json: str
    process_time: str
    description: str
    request_ip: str


async def _write_operation_log_async(log_data: OperationLogRecord) -> None:
    """落库操作日志（由冲刷中间件在请求事务结束后调用；失败仅告警，不影响已发出的响应）。"""
    from app.modules.system.log.model import OperationLogModel  # 延迟导入：core 导入期不依赖业务层（守卫不变式 3）

    try:
        async with async_db_session() as session, session.begin():
            session.add(OperationLogModel(**log_data))
    except Exception:
        logger.exception("操作日志写入失败: path={}", log_data.get("request_path"))


class OperationLogRoute(APIRoute):
    """操作日志路由 — 按配置的 HTTP 方法自动记录请求/响应，请求事务结束后异步写入。

    记录在路由处组装并脱敏，挂到请求作用域；落库由 ``OperationLogFlushMiddleware`` 完成
    （须随应用注册，见 ``app.register_middlewares``）。
    """

    #: 是否把响应体（脱敏后）写入操作日志；响应体本身含明文凭证的端点应改用
    #: :class:`NoResponseBodyOperationLogRoute`
    record_response_body: bool = True

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        original_route_handler = super().get_route_handler()

        async def custom_route_handler(request: Request) -> Response:
            start = time.perf_counter()
            response: Response = await original_route_handler(request)

            if request.method not in settings.OPERATION_RECORD_METHOD:
                return response
            route: APIRoute = request.scope.get("route", None)

            try:
                oper_param: dict[str, Any] = {}
                content_type = request.headers.get("Content-Type", "")
                if content_type.startswith(("multipart/form-data", "application/x-www-form-urlencoded")):
                    try:
                        form_data = await request.form()
                        # 过滤 UploadFile 对象并脱敏凭据字段
                        oper_param["form"] = {k: (_REDACTED if k.lower() in _SENSITIVE_KEYS else v) for k, v in form_data.items() if not hasattr(v, "read")}
                    except Exception:
                        oper_param["form"] = {}
                else:
                    payload = await request.body()
                    if payload:
                        endpoint_path = get_endpoint_path(request)
                        try:
                            oper_param["body"] = _redact_body(json.loads(payload.decode()), endpoint_path)
                        except (json.JSONDecodeError, UnicodeDecodeError):
                            # 非 JSON 请求体（例如以 text/plain 发送的令牌）按原文记录，同样要过裸字符串屏蔽
                            oper_param["body"] = _mask_bare_string_body(endpoint_path, payload.decode("utf-8", errors="ignore"))

                if request.path_params:
                    oper_param["path_params"] = dict(request.path_params)

                log_payload = json.dumps(oper_param, ensure_ascii=False)
                if len(log_payload) > 2000:
                    log_payload = "请求参数过长"

                is_json = self.record_response_body and "application/json" in response.headers.get("Content-Type", "")
                if is_json:
                    # 响应体同样脱敏：登录/刷新响应含 access_token，明文入库等于 token 泄露
                    try:
                        response_data = json.dumps(_redact_sensitive(json.loads(bytes(response.body).decode())), ensure_ascii=False).encode()
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        response_data = b"{}"
                else:
                    response_data = b"{}"

                log_data: OperationLogRecord = {
                    "username": str(getattr(getattr(request.state, "ctx", None), "user_username", None) or "unknown"),
                    "request_path": request.url.path,
                    "request_method": request.method,
                    "request_payload": log_payload,
                    "response_code": response.status_code,
                    "response_json": bytes(response_data).decode(),
                    "process_time": f"{(time.perf_counter() - start):.2f}s",
                    "description": (route.summary or "") if route else "",
                    "request_ip": get_client_ip(request),
                }
                # 不在响应的后台任务里落库：带 yield 的依赖（请求事务）要到后台任务执行完才退出，
                # SQLite 下这次写入会撞上本请求未提交的写锁。挂到作用域，交给最外层的冲刷中间件（DEC-041）
                request.scope[OPERATION_LOG_SCOPE_KEY] = log_data
            except Exception:
                logger.warning("操作日志采集异常: {}", request.url.path, exc_info=True)
            return response

        return custom_route_handler


class NoResponseBodyOperationLogRoute(OperationLogRoute):
    """禁响应体落库的操作日志路由：与父类的唯一区别是 ``response_json`` 固定写 ``"{}"``。

    供响应体本身含明文凭证的端点绑定（凭据揭露 / 复制 / 重置、browse 检索等，DEC-009）；
    请求体照常记录并脱敏，返回给客户端的响应不受影响。

    用法（二选一）::

        router = APIRouter(route_class=NoResponseBodyOperationLogRoute)          # 整个路由器
        @router.post("/reveal", route_class_override=NoResponseBodyOperationLogRoute)  # 单个端点
    """

    record_response_body = False
