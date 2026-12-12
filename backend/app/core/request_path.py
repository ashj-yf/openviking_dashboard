"""请求的接口路径归一化：操作日志脱敏与改密门禁共用的唯一口径。"""

from fastapi import Request

from app.config.setting import settings


def get_endpoint_path(request: Request) -> str:
    """请求命中的接口路径：去掉 ``/api/v1`` 这类 ``root_path`` 前缀后的实际路径。

    带与不带前缀的两种请求形式得到同一结果（如 ``/system/auth/logout``）。

    这里不取 ``request.scope["route"].path``：FastAPI 0.138 对嵌套 ``include_router`` 是惰性包含，
    作用域里的路由对象是**未加前缀的原始路由**（登出接口拿到的是 ``/logout`` 而不是
    ``/system/auth/logout``），完整模板只存在于它的私有作用域键中。因此按路径做的精确匹配
    （令牌端点清单、改密门禁白名单）只适用于静态路径，不含路径参数。
    """
    path = request.url.path
    root_path = settings.ROOT_PATH.rstrip("/")
    if root_path and path.startswith(f"{root_path}/"):
        return path[len(root_path) :]
    return path
