"""岗位 controller 接口。"""

from __future__ import annotations

import os
import uuid
from contextlib import asynccontextmanager
from typing import AsyncIterator

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from app.config.setting import settings

pytestmark = pytest.mark.skipif(os.getenv("RUN_INTEGRATION") != "1", reason="需要真实 PostgreSQL")


def _n(p): return f"{p}_{uuid.uuid4().hex[:8]}"


@asynccontextmanager
async def _db() -> AsyncIterator[AsyncSession]:
    e = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    f = async_sessionmaker(e, expire_on_commit=False)
    try:
        async with f() as s:
            yield s
    finally:
        await e.dispose()


async def _clean(sql, **params):
    from app.config.setting import settings
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool
    e = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    try:
        async with e.begin() as c:
            await c.execute(text(sql), params)
    finally:
        await e.dispose()


async def test_position_controller(test_client, auth_headers) -> None:
    name = _n("it_pos"); code = _n("pos")
    paths = test_client.get("/openapi.json").json()["paths"]
    base = next(p for p in paths if p.endswith("/position/list")).rsplit("/list", 1)[0]
    try:
        r = test_client.post(f"{base}/create", json={"name": name, "code": code, "status": 0, "order": 1}, headers=auth_headers)
        assert r.status_code in (200, 201), r.text
        pid = r.json()["data"]["id"]
        assert test_client.get(f"{base}/list", params={"page_no": 1, "page_size": 10}, headers=auth_headers).status_code == 200
        assert test_client.get(f"{base}/detail/{pid}", headers=auth_headers).status_code == 200
        assert test_client.get(f"{base}/options", headers=auth_headers).status_code == 200
        assert test_client.put(f"{base}/update/{pid}", json={"name": name, "code": code, "status": 0, "order": 1}, headers=auth_headers).status_code == 200
        assert test_client.patch(f"{base}/status/batch", json={"ids": [pid], "status": 1}, headers=auth_headers).status_code == 200
        assert test_client.request("DELETE", f"{base}/delete", json=[pid], headers=auth_headers).status_code == 200
    finally:
        await _clean("DELETE FROM sys_position WHERE code=:v", v=code)
