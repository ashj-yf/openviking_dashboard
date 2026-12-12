"""OpenViking Dashboard 应用工厂：唯一的应用构建与生命周期定义点（基于 FastapiAdmin v3.4.1）。"""

from collections.abc import AsyncGenerator
from typing import Any

from fastapi import FastAPI
from fastapi.concurrency import asynccontextmanager
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html, get_swagger_ui_oauth2_redirect_html
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from .config import path_conf
from .config.setting import settings
from .config.validation import validate_settings
from .core.exceptions import handle_exception
from .core.logger import logger
from .utils.common_util import import_module
from .utils.console import console_end, console_start


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[Any, Any]:
    from app.core.database import async_engine
    from app.core.redis_crud import redis_connect
    from app.modules.system.dict.service import DictDataService
    from app.modules.system.params.service import ParamsService
    from app.scripts.initialize import InitializeData

    # 启动配置校验须先于任何 DB / Redis 初始化：配置不合法时直接拒绝启动
    validate_settings()

    await InitializeData().init_db()
    logger.info(f"✅ {settings.DATABASE_TYPE} 连接初始化完成")

    # .env 超管同步紧随数据库初始化：种子账号落库后，按配置创建或刷新超管并（生产环境）停用种子账号
    from app.scripts.ov_bootstrap import sync_env_admin, sync_ov_rbac_on_startup

    await sync_env_admin()

    # OV 三角色权限矩阵与菜单行的启动对账（M9 / DEC-037）：种子只在空库导入一次，
    # 已有库靠这里补齐 19 个 ov:* 权限点、两个 OV 角色及其授权（只补不删）
    await sync_ov_rbac_on_startup()

    # OV 管理面客户端是应用级单例（M5.5）：启动时创建一次放 app.state 上，整个进程复用；
    # 未配置 OPENVIKING_ROOT_KEY 时跳过（相关接口在请求期按 503 拒绝）
    from app.plugin.module_ov_openviking.dep import create_root_client_singleton

    create_root_client_singleton(app)

    await redis_connect(app, status=True)
    logger.info("✅ Redis 连接初始化完成")
    await ParamsService.init_cache(redis=app.state.redis)
    logger.info("✅ Redis系统参数 初始化完成")
    await DictDataService.init_cache(redis=app.state.redis)
    logger.info("✅ Redis数据字典 初始化完成")

    console_start(
        host=settings.SERVER_HOST,
        port=settings.SERVER_PORT,
        reload=settings.DEBUG,
        database_type=settings.DATABASE_TYPE,
        database_ready=True,
        redis_ready=True,
        scheduler_ready=False,  # 定时任务模块（task）与 ap_scheduler 已裁剪，调度器不再启动
    )

    yield

    try:
        # OV 客户端连接池（应用级单例 + M4 的共享实例）在停机时统一回收
        from app.plugin.module_ov_openviking.dep import aclose_shared_clients, pop_root_client_singleton

        pop_root_client_singleton(app)
        await aclose_shared_clients()
        await redis_connect(app, status=False)
        logger.info("✅ redis 连接已关闭")
        await async_engine.dispose()
        logger.info(f"✅ {settings.DATABASE_TYPE} 连接已关闭")
    except Exception as e:
        logger.error("❌ 应用关闭过程中发生错误: {}", e)
        raise SystemExit(1)
    finally:
        console_end()


def register_middlewares(app: FastAPI) -> None:
    for middleware in settings.MIDDLEWARE_LIST[::-1]:
        if not middleware:
            continue
        middleware = import_module(middleware, desc="中间件")
        app.add_middleware(middleware)

    # 操作日志冲刷中间件必须最后添加：add_middleware 后加的在最外层，才必然包在路由与
    # yield 依赖（请求事务）的退出栈之外，从而在请求事务提交之后落库（DEC-041）
    from app.core.middlewares import OperationLogFlushMiddleware

    app.add_middleware(OperationLogFlushMiddleware)


def register_exceptions(app: FastAPI) -> None:
    handle_exception(app)
    # OV 插件的异常处理器（DEC-028）：core 不得在模块顶层依赖插件，故在函数内延迟导入
    from app.plugin.module_ov_openviking.errors import register_openviking_errors

    register_openviking_errors(app)


def register_routers(app: FastAPI) -> None:
    from app.api.v1.routers import api_v1
    app.include_router(api_v1)

    # 根路径 /healthz（对账表 #1）：插件发现器会把插件 controller.py 里的 APIRouter 全部
    # 挂到 /ov_overview 等前缀下，根路径探活只能由应用工厂直接挂载；且必须先于
    # register_frontend()（它把前端构建产物挂到 /）——路由按注册顺序匹配
    from app.plugin.module_ov_overview.health import health_router
    app.include_router(health_router)

    from app.core.discover import dynamic_router
    dynamic_router.init_app(app)


def register_static(app: FastAPI) -> None:
    """注册静态文件路由。"""
    path_conf.STATIC_DIR.mkdir(parents=True, exist_ok=True)
    app.mount(path=settings.STATIC_URL, app=StaticFiles(directory=path_conf.STATIC_DIR), name=path_conf.STATIC_DIR.name)


def register_docs(app: FastAPI) -> None:
    """注册文档路由。"""
    swagger_ui_redirect_url = str(app.swagger_ui_oauth2_redirect_url)
    root_openapi_url = str(app.root_path) + str(app.openapi_url)

    @app.get(swagger_ui_redirect_url, include_in_schema=False)
    async def swagger_ui_redirect():
        return get_swagger_ui_oauth2_redirect_html()

    @app.get(settings.DOCS_URL, include_in_schema=False)
    async def custom_swagger_ui_html() -> HTMLResponse:
        return get_swagger_ui_html(
            openapi_url=root_openapi_url,
            title=app.title + " - Swagger UI",
            oauth2_redirect_url=app.swagger_ui_oauth2_redirect_url,
            swagger_js_url=settings.SWAGGER_JS_URL,
            swagger_css_url=settings.SWAGGER_CSS_URL,
            swagger_favicon_url=settings.FAVICON_URL,
        )

    @app.get(settings.REDOC_URL, include_in_schema=False)
    async def custom_redoc_html() -> HTMLResponse:
        return get_redoc_html(
            openapi_url=root_openapi_url,
            title=app.title + " - ReDoc",
            redoc_js_url=settings.REDOC_JS_URL,
            redoc_favicon_url=settings.FAVICON_URL,
        )


def register_frontend(app: FastAPI) -> None:
    """注册前端静态文件路由。"""
    if path_conf.FRONTEND_DIST_DIR.is_dir():
        # 上游此处写作 app.frontend(...)，但 FastAPI 并无该 API（会抛 AttributeError），改为等价的 StaticFiles 挂载；
        # 仅在构建产物目录存在时挂载（前端文件可能稍后由单独的构建步骤生成），check_dir=False 保持上游语义
        app.mount(
            path="/",
            app=StaticFiles(directory=str(path_conf.FRONTEND_DIST_DIR), html=True, check_dir=False),
            name="frontend",
        )


def create_app() -> FastAPI:
    """创建 FastAPI 应用实例并完成日志、中间件、路由与静态资源注册。

    返回:
    - FastAPI: 已配置生命周期的应用对象。
    """

    # 创建FastAPI应用
    app = FastAPI(**settings.FASTAPI_CONFIG, lifespan=lifespan)
    # 注册异常处理器
    register_exceptions(app)
    # 注册中间件
    register_middlewares(app)
    # 注册路由
    register_routers(app)
    # 注册静态文件
    register_static(app)
    # 注册API文档（豁免限流）
    register_docs(app)
    # 注册前端
    register_frontend(app)
    return app
