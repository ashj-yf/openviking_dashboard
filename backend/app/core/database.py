from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import Pool

from app.config.setting import settings
from app.core.base_model import MappedBase
from app.core.logger import logger


def create_sync_engine(db_url: str = settings.DB_URI) -> Engine:
    """创建同步数据库引擎。

    同步引擎仅供同步脚本与工具使用（原 APScheduler JobStore 与代码生成器 Inspector 已随模块裁剪）。
    请求侧一律走异步会话，勿在事件循环内直接使用本引擎。

    参数:
    - db_url (str): 数据库连接URL,默认从配置中获取。

    返回:
    - Engine: 同步数据库引擎。
    """
    try:
        engine: Engine = create_engine(
            url=db_url,
            echo=settings.DATABASE_ECHO,
            pool_pre_ping=settings.POOL_PRE_PING,
            pool_recycle=settings.POOL_RECYCLE,
        )
        if db_url.startswith("sqlite"):

            @event.listens_for(engine, "connect")
            def _set_sync_sqlite_pragma(dbapi_connection, connection_record) -> None:
                """同步 SQLite 连接同样启用外键约束，与异步引擎、PostgreSQL 行为对齐（A1）。"""
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.close()
    except Exception as e:
        logger.error(f"❌ 数据库连接失败 {e}")
        raise
    return engine


def create_async_engine_and_session(
    db_url: str = settings.ASYNC_DB_URI,
    *,
    poolclass: type[Pool] | None = None,
) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    """获取异步数据库会话连接。

    分支按传入 URL 的方言（而非全局 DATABASE_TYPE）选择：全局配置与 URL 一致时（生产与测试的
    正常情况）行为逐字不变；显式传入另一方言的 URL 时（如全局配置为 PostgreSQL 的进程里
    自建 SQLite 引擎）也能拿到与该方言匹配的引擎，而不是把不兼容的连接池参数交给对方言抛 TypeError。

    参数:
    - db_url (str): 异步数据库 URL，默认取配置项 ASYNC_DB_URI。
    - poolclass (type[Pool] | None): 显式指定的连接池类。None（默认）用方言默认池，行为不变；
      非 None 时（测试注入 NullPool 用）不再附带仅适用于默认 QueuePool 的容量参数。

    返回:
    - tuple[AsyncEngine, async_sessionmaker[AsyncSession]]: 异步数据库引擎和会话工厂。
    """
    try:
        # 异步数据库引擎（按 URL 方言选分支）
        is_sqlite_url = make_url(db_url).get_dialect().name == "sqlite"
        engine_kwargs: dict[str, Any] = {
            "echo": settings.DATABASE_ECHO,
            "echo_pool": settings.ECHO_POOL,
            "pool_pre_ping": settings.POOL_PRE_PING,
            "pool_recycle": settings.POOL_RECYCLE,
        }
        if is_sqlite_url:
            engine_kwargs["connect_args"] = {"timeout": settings.SQLITE_BUSY_TIMEOUT_MS / 1000}  # 等待锁释放，避免并发写立即报 database is locked
        elif poolclass is None:
            # 连接池容量参数仅适用于方言默认的 QueuePool；显式指定其他池类时传入会抛 TypeError
            engine_kwargs.update(
                pool_size=settings.POOL_SIZE,
                max_overflow=settings.MAX_OVERFLOW,
                pool_timeout=settings.POOL_TIMEOUT,
                pool_use_lifo=settings.POOL_USE_LIFO,
            )
        if poolclass is not None:
            engine_kwargs["poolclass"] = poolclass
        async_engine = create_async_engine(url=db_url, **engine_kwargs)

        if is_sqlite_url:

            @event.listens_for(async_engine.sync_engine, "connect")
            def _set_sqlite_pragma(dbapi_connection, connection_record) -> None:
                """SQLite 启用外键约束 + WAL + busy_timeout，提升读写并发（后台任务与请求并存时尤为必要）。"""
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")  # SQLite 默认不强制外键，开启以对齐 PostgreSQL（A1）
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute(f"PRAGMA busy_timeout={settings.SQLITE_BUSY_TIMEOUT_MS}")
                cursor.close()
    except Exception as e:
        logger.error(f"❌ 数据库连接失败 {e}")
        raise
    else:
        # 异步数据库会话工厂
        AsyncSessionLocal = async_sessionmaker[AsyncSession](
            bind=async_engine,
            autocommit=settings.AUTOCOMMIT,
            autoflush=settings.AUTOFLUSH if settings.AUTOFETCH is None else settings.AUTOFETCH,
            expire_on_commit=settings.EXPIRE_ON_COMMIT,
            class_=AsyncSession,
        )
        return async_engine, AsyncSessionLocal


engine = create_sync_engine()
async_engine, async_db_session = create_async_engine_and_session()

async def create_tables() -> None:
    """创建数据库表（根据 ORM metadata）。

    返回:
    - None
    """
    try:
        async with async_engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
    except Exception as e:
        logger.error(f"❌ 数据库表结构初始化失败: {e}")
        raise


async def drop_tables() -> None:
    """删除数据库表（根据 ORM metadata）。

    返回:
    - None
    """
    try:
        async with async_engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.drop_all)
    except Exception as e:
        logger.error(f"❌ 数据库表结构删除失败: {e}")
        raise
