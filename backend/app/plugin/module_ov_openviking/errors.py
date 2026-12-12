"""OpenVikingError → FA 错误信封的统一映射（C2 / DEC-028 / DEC-051）。

处理器与异常类同住插件包：core 层不反向依赖插件，由应用工厂在 ``handle_exception(app)``
之后调用 :func:`register_openviking_errors` 完成注册。OV 错误不能降级为
``CustomException``——FA 的 ``custom_exception_handler`` 在 PROD 环境会把 ``data`` 置空。
"""

from fastapi import FastAPI, Request, status

from app.common.response import ErrorResponse
from app.core.logger import logger
from app.plugin.module_ov_openviking.client import OpenVikingError

# OV 鉴权失败（401）对外的 HTTP 状态码，见 openviking_error_handler
_OV_401_EXTERNAL_STATUS = status.HTTP_502_BAD_GATEWAY


async def openviking_error_handler(request: Request, exc: OpenVikingError) -> ErrorResponse:
    """把 OpenVikingError 映射为 FA 错误信封。

    - HTTP 状态码与 ``code`` 均取 ``exc.status_code``（透传 OV 的 4xx / 5xx），
      ``data.ov_status`` 在任何环境（含 PROD）下都保留，``msg`` 为 OV 的脱敏消息；
    - 唯一例外（DEC-051）：``exc.status_code == 401`` 时对外返回 HTTP 502（``code`` 同为 502，
      ``data.ov_status`` 仍为 401，``msg`` 不变）。FA 前端的 HTTP 拦截器把任何 HTTP 401 当作
      看板会话失效，执行「刷新令牌 + 重放原请求」且没有重试上限，透传 OV 的 401 会让浏览器
      无限循环；在 FA 基座里 HTTP 401 只应由 FA 自己的 ``get_current_user`` 产生。

    参数:
    - request (Request): 当前请求（日志只取方法与路径）。
    - exc (OpenVikingError): OV 上游调用异常。

    返回:
    - ErrorResponse: FA 错误信封。
    """
    log = logger.error if exc.status_code >= status.HTTP_500_INTERNAL_SERVER_ERROR else logger.warning
    # 只记方法、路径与 OV 状态码：不记 OV 消息与请求细节，避免凭据进入日志
    log("[OV异常] {} {} | ov_status={}", request.method, request.url.path, exc.status_code)
    if exc.status_code == status.HTTP_401_UNAUTHORIZED:
        return ErrorResponse(msg=exc.message, code=_OV_401_EXTERNAL_STATUS, status_code=_OV_401_EXTERNAL_STATUS, data={"ov_status": exc.status_code})
    return ErrorResponse(msg=exc.message, code=exc.status_code, status_code=exc.status_code, data={"ov_status": exc.status_code})


def register_openviking_errors(app: FastAPI) -> None:
    """在应用上注册 OpenVikingError 处理器。

    参数:
    - app (FastAPI): 待注册的应用（由 ``app.register_exceptions`` 在 ``handle_exception`` 之后调用）。
    """
    app.add_exception_handler(OpenVikingError, openviking_error_handler)
