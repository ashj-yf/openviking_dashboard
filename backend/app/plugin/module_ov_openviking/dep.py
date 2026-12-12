"""应用级 OV 客户端依赖（M5.5）。

M4 的 ``OVClient`` 是持久连接池：按请求创建/关闭会失去复用的意义（现网
``_root_ov`` 依赖就是每请求一建一关）。这里改为**应用级单例**——启动时（或首个
请求）创建一次，放在 ``request.app.state`` 上，整个进程复用，停机时统一回收。
"""

from fastapi import Request
from starlette.applications import Starlette

from app.common.enums import RET
from app.config.setting import settings
from app.core.exceptions import CustomException
from app.plugin.module_ov_openviking.admin import OVAdminAPI
from app.plugin.module_ov_openviking.client import OVClient, aclose_shared_clients, root_client

#: ``app.state`` 上存放 root client 单例的属性名
_ROOT_CLIENT_ATTR = "ov_root_client"


def _build_root_client() -> OVClient:
    """按配置构建 root client；未配置 ``OPENVIKING_ROOT_KEY`` 时抛 503（与现网一致）。"""
    if not settings.OPENVIKING_ROOT_KEY.strip():
        raise CustomException(msg="未配置 OPENVIKING_ROOT_KEY", code=RET.SERVICE_UNAVAILABLE.code)
    return root_client()


def create_root_client_singleton(app: Starlette) -> OVClient | None:
    """启动阶段创建应用级 root client 单例（lifespan 接线）。

    未配置 root key 时**不创建**也不拒绝启动（OV 相关接口在请求期按 503 拒绝），
    返回 ``None`` 并记一条 warning。
    """
    if not settings.OPENVIKING_ROOT_KEY.strip():
        from app.core.logger import logger

        logger.warning("未配置 OPENVIKING_ROOT_KEY，OV 管理面客户端未创建（相关接口将返回 503）")
        return None
    client = root_client()
    setattr(app.state, _ROOT_CLIENT_ATTR, client)
    return client


def pop_root_client_singleton(app: Starlette) -> OVClient | None:
    """取走并清除单例（停机接线与测试收尾用）；返回被清掉的那个 client（可能为 ``None``）。"""
    client = getattr(app.state, _ROOT_CLIENT_ATTR, None)
    if client is not None:
        delattr(app.state, _ROOT_CLIENT_ATTR)
    return client


def get_root_admin_api(request: Request) -> OVAdminAPI:
    """FastAPI 依赖：返回绑定应用级 root client 单例的 ``OVAdminAPI``。

    单例第一次被用到时惰性创建并缓存到 ``app.state``；请求结束时**不关闭**
    （连接池按进程复用）。未配置 root key 时抛 503 业务异常。
    """
    client = getattr(request.app.state, _ROOT_CLIENT_ATTR, None)
    if client is None:
        client = _build_root_client()
        setattr(request.app.state, _ROOT_CLIENT_ATTR, client)
    return OVAdminAPI(client)


__all__ = [
    "aclose_shared_clients",
    "create_root_client_singleton",
    "get_root_admin_api",
    "pop_root_client_singleton",
]
