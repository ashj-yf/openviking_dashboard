"""根路径 ``GET /healthz`` 探活端点（对账表 #1，分类 N：公开免鉴权、不走信封）。

为什么不在 ``controller.py`` 里定义：插件发现器会把 ``controller.py`` 顶层的每个
``APIRouter`` 都挂到插件前缀下（``module_ov_overview`` → ``/ov_overview``），而
``/healthz`` 必须保留根路径（红线 #5）。本模块的 ``health_router`` 由
``app/__init__.py`` 的 ``register_routers()`` 直接挂到应用根上，且必须先于
``register_frontend()``（它把前端构建产物挂到 ``/``）——路由按注册顺序匹配。

行为与现网逐条一致（``pre-fa-migration:backend/app/services/health_service.py``）：

- 数据库探针 ``SELECT 1``：探针自己取连接并捕获全部异常，不让异常冒泡。**不能使用
  ``db_getter``**——它在建会话失败时于进入处理函数之前抛异常，会被全局处理器变成
  500 的错误信封，永远拿不到「503 + 四键响应体」的探活语义；
- OpenViking 探针：新建一次性 root 客户端调 ``OVSystemAPI.health()``，任何异常
  （未配置 root key、HTTP 4xx/5xx、传输错误）只降级不外抛；
- 版本探测：仅当拿到了客户端时调 ``client.request("GET", "/health")``，结果为字典且
  ``version`` 是字符串才取用；任何失败只影响 ``version``，不影响 ``openviking`` 结论；
  用完关闭自己创建的客户端；
- 响应体恒为 ``{"status", "db", "openviking", "version"}`` 四键；HTTP 状态码只看数据库
  （``db=true`` → 200，否则 503）；不套 ``ResponseSchema`` 信封、不写操作日志、不需要
  任何请求头；响应不含异常文本、连接串、主机名等内部信息。

限流说明：FA 基座没有全局限流中间件（唯一的限流是登录接口的按 IP 尝试计数，
``modules/system/auth/service.py``），``/healthz`` 不在任何限流路径上；M2 裁剪时也未
引入 slowapi 等限流组件。``WHITE_API_LIST_PATH`` 加 ``/healthz`` 与演示模式（demo
拦截非 GET 请求）的放行口径对齐。
"""

from typing import Literal

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.plugin.module_ov_openviking.client import OVClient, root_client
from app.plugin.module_ov_openviking.system import OVSystemAPI

health_router = APIRouter(tags=["系统探活"])


class HealthResponse(BaseModel):
    """``/healthz`` 响应体（对账表 #1：不走信封，原样四键；仅用于 OpenAPI 展示）。"""

    status: Literal["ok", "degraded"] = Field(description="db 与 openviking 都为真时 ok，否则 degraded")
    db: bool = Field(description="数据库探针（SELECT 1）结果")
    openviking: bool = Field(description="OpenViking 探针（/api/v1/debug/health）结果")
    version: str | None = Field(default=None, description="OV 版本（取自根路径 /health，取不到为 null）")


async def _probe_db() -> bool:
    """数据库探针：自己取连接执行 ``SELECT 1``，任何异常都降级为 False，不让异常冒泡。"""
    from app.core.database import async_db_session  # 调用期导入：PG 测试模式在 conftest 里替换工厂

    try:
        async with async_db_session() as session:
            await session.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001 - 探针语义：任何失败一律降级为不可用
        return False


async def _probe_openviking() -> tuple[bool, str | None]:
    """OpenViking 探针与版本探测：一次性 root 客户端，任何异常只降级不外抛。

    Returns:
        ``(openviking, version)``：探活结论与探测到的 OV 版本（取不到为 ``None``）。
    """
    ov_ok = False
    version: str | None = None
    client: OVClient | None = None
    try:
        client = root_client()
        await OVSystemAPI(client).health()
        ov_ok = True
    except Exception:  # noqa: BLE001 - root key 未配置、HTTP 4xx/5xx、传输错误等一律只降级
        ov_ok = False

    if client is not None:
        # 版本探测：OV 根路径 /health 免鉴权，v0.5.4 真机为平铺响应
        # {"status","healthy","version","auth_mode"}（client 剥壳后原样透传）。
        # 任何失败（异常/缺字段/非 str）仅降级 version=None，不影响 ov_ok 探活语义。
        try:
            payload = await client.request("GET", "/health")
            if isinstance(payload, dict):
                v = payload.get("version")
                version = v if isinstance(v, str) else None
        except Exception:  # noqa: BLE001 - 探测失败只影响 version
            version = None
        finally:
            await client.aclose()

    return ov_ok, version


async def get_health() -> HealthResponse:
    """双探针独立执行，任一失败整体降级为 degraded。"""
    db_ok = await _probe_db()
    ov_ok, version = await _probe_openviking()
    return HealthResponse(
        status="ok" if db_ok and ov_ok else "degraded",
        db=db_ok,
        openviking=ov_ok,
        version=version,
    )


@health_router.get("/healthz", summary="健康探活", response_model=HealthResponse)
async def healthz() -> JSONResponse:
    """根路径健康探活：公开免鉴权、不走信封；HTTP 状态码只看数据库（200/503）。"""
    body = await get_health()
    # content 与 HTTP 状态按位置传参：M3 的护栏（test_error_code_single_source）禁止业务代码
    # 用关键字形式传 HTTP 状态，位置传参是本仓库对框架层 HTTP 语义的既定写法（common/response.py）
    return JSONResponse(body.model_dump(), 200 if body.db else 503)
