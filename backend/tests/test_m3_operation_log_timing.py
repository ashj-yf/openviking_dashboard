"""M3b.3 操作日志在请求事务结束后落库（DEC-041）。

改动前：``OperationLogRoute`` 把落库放在响应的后台任务里，而 FastAPI 0.138 的 ``yield`` 依赖
（请求事务）在「发送响应 + 后台任务」之后才退出。SQLite 是单写者，请求事务已持有写锁时，
后台落库等满 ``SQLITE_BUSY_TIMEOUT_MS`` 后失败并被吞掉——请求内写过库的接口一律没有操作日志。

改动后：路由处照常组装与脱敏，记录挂到请求作用域；最外层的冲刷中间件在请求事务提交后落库。
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Annotated, Any

import pytest
from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.config.setting import settings
from app.core.database import async_db_session
from app.core.dependencies import db_getter
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.core.middlewares import OperationLogFlushMiddleware
from app.core.router_class import OperationLogRoute
from app.modules.system.log.model import OperationLogModel
from app.modules.system.user.model import UserModel

PROBE_WRITE = "/m3probe/db-write"
PROBE_BOOM = "/m3probe/boom"
PROBE_REJECT = "/m3probe/reject"
CONCURRENT_REQUESTS = 10
# 同时在途的请求数上限。SQLite 是单写者：在途写事务排队依次提交，队尾的等待随在途数量线性增长；
# 测试环境的 busy_timeout 只有 100ms，10 个写事务同时排队时队尾请求等不到锁就会自己 500
# （与操作日志无关的平台限制，PostgreSQL 没有）。SQLite 上把在途数压到 3，10 个请求仍然彼此交错。
MAX_IN_FLIGHT = 3 if settings.DATABASE_TYPE == "sqlite" else CONCURRENT_REQUESTS


# ---------------------------------------------------------------------------
# 探针路由
# ---------------------------------------------------------------------------


def _install_probes(app: FastAPI) -> None:
    if getattr(app.state, "m3b3_probes_installed", False):
        return
    router = APIRouter(route_class=OperationLogRoute)

    @router.post(PROBE_WRITE)
    async def db_write(db: Annotated[AsyncSession, Depends(db_getter)]) -> dict[str, bool]:
        """请求内写库：本请求的事务在响应之后才提交，改动前后台落库必然撞上它持有的写锁。"""
        await db.execute(update(UserModel).where(UserModel.username == "admin").values(last_login=datetime.now(UTC)))
        return {"ok": True}

    @router.post(PROBE_BOOM)
    async def boom(request: Request) -> None:
        raise RuntimeError("m3 probe failure")

    @router.post(PROBE_REJECT)
    async def reject(request: Request) -> None:
        raise CustomException(msg="probe rejection", code=RET.FORBIDDEN.code)

    app.router.routes[0:0] = list(router.routes)
    app.state.m3b3_probes_installed = True


@pytest.fixture
def probe_client(test_client: TestClient) -> TestClient:
    _install_probes(test_client.app)
    return test_client


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------


@contextmanager
def _captured_logs(level: str = "WARNING") -> Iterator[list[str]]:
    """捕获应用日志，连堆栈一起断言（显式带出 {exception}，并开启 diagnose / backtrace）。"""
    lines: list[str] = []
    sink_id = logger.add(lambda message: lines.append(str(message)), level=level, format="{level} {name}: {message}\n{exception}", diagnose=True, backtrace=True)
    try:
        yield lines
    finally:
        logger.remove(sink_id)


def _operation_logs(client: TestClient, path: str) -> list[dict[str, Any]]:
    async def _query() -> list[dict[str, Any]]:
        async with async_db_session() as session:
            rows = (
                (
                    await session.execute(select(OperationLogModel).where(OperationLogModel.request_path == path).order_by(OperationLogModel.id))
                )
                .scalars()
                .all()
            )
            return [
                {
                    "id": row.id,
                    "request_method": row.request_method,
                    "request_path": row.request_path,
                    "request_payload": row.request_payload,
                    "response_code": row.response_code,
                    "response_json": row.response_json,
                    "process_time": row.process_time,
                    "description": row.description,
                }
                for row in rows
            ]

    portal = client.portal
    assert portal is not None
    return portal.call(_query)


# ---------------------------------------------------------------------------
# 落库时机
# ---------------------------------------------------------------------------


def test_write_request_logs_exactly_one_row_after_transaction_commit(probe_client: TestClient) -> None:
    probe_client.post(PROBE_WRITE)  # 预热：排除首次请求的建连与导入开销，只量稳态耗时
    before = _operation_logs(probe_client, PROBE_WRITE)

    with _captured_logs() as lines:
        start = time.perf_counter()
        resp = probe_client.post(PROBE_WRITE)
        elapsed_ms = (time.perf_counter() - start) * 1000

    assert resp.status_code == 200, resp.text
    rows = _operation_logs(probe_client, PROBE_WRITE)
    assert len(rows) - len(before) == 1, f"写请求应恰好新增一行操作日志，实际新增 {len(rows) - len(before)} 行"
    row = rows[-1]
    assert row["request_method"] == "POST"
    assert row["request_path"] == PROBE_WRITE
    assert row["response_code"] == 200
    assert row["response_json"] == '{"ok": true}'

    # 请求内写库后，响应不得为落库等锁：等满 busy_timeout 才失败是改动前的行为
    assert elapsed_ms < settings.SQLITE_BUSY_TIMEOUT_MS, f"写请求耗时 {elapsed_ms:.1f}ms，超过 busy_timeout {settings.SQLITE_BUSY_TIMEOUT_MS}ms"

    joined = "\n".join(lines)
    assert "database is locked" not in joined
    assert "操作日志写入失败" not in joined
    assert "操作日志采集异常" not in joined


def test_ten_concurrent_write_requests_are_all_logged(probe_client: TestClient) -> None:
    """10 个写请求并发执行：每个请求的操作日志都落在自己那次请求的事务之后，一行不少、不串。"""
    before = len(_operation_logs(probe_client, PROBE_WRITE))
    with ThreadPoolExecutor(max_workers=MAX_IN_FLIGHT) as pool:
        responses = list(pool.map(lambda _: probe_client.post(PROBE_WRITE), range(CONCURRENT_REQUESTS)))
    assert [resp.status_code for resp in responses] == [200] * CONCURRENT_REQUESTS
    after = len(_operation_logs(probe_client, PROBE_WRITE))
    assert after - before == CONCURRENT_REQUESTS, f"{CONCURRENT_REQUESTS} 个并发写请求应落 {CONCURRENT_REQUESTS} 行操作日志，实际 {after - before} 行"


def test_unhandled_exception_is_not_logged(probe_client: TestClient) -> None:
    """未捕获异常：路由没有产出响应，就没有操作日志——与改动前一致。

    TestClient 默认把服务端异常重新抛给调用方，这里接住它（对客户端是 500）。
    """
    before = len(_operation_logs(probe_client, PROBE_BOOM))
    with pytest.raises(RuntimeError, match="m3 probe failure"):
        probe_client.post(PROBE_BOOM)
    assert len(_operation_logs(probe_client, PROBE_BOOM)) == before


def test_business_exception_is_not_logged(probe_client: TestClient) -> None:
    """业务异常（如改密门禁的 403）：路由抛出、没有产出响应，同样不落操作日志——与改动前一致。"""
    before = len(_operation_logs(probe_client, PROBE_REJECT))
    resp = probe_client.post(PROBE_REJECT)
    assert resp.status_code == 403
    assert len(_operation_logs(probe_client, PROBE_REJECT)) == before


def test_flush_failure_only_warns_and_keeps_response(probe_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """落库失败只告警：已发出的响应不受影响。"""
    import app.core.router_class as router_class

    def _broken_session() -> None:
        raise RuntimeError("flush backend down")

    monkeypatch.setattr(router_class, "async_db_session", _broken_session)
    with _captured_logs() as lines:
        resp = probe_client.post(PROBE_WRITE)
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"ok": True}
    assert any("操作日志写入失败" in line for line in lines)


def test_flush_middleware_is_outermost_user_middleware() -> None:
    """冲刷中间件最后添加，位于全部用户中间件的最外层，必然包在路由与依赖退出栈之外。"""
    from app import create_app

    app = create_app()
    assert app.user_middleware[0].cls is OperationLogFlushMiddleware
    assert sum(1 for middleware in app.user_middleware if middleware.cls is OperationLogFlushMiddleware) == 1
