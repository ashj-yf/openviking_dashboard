"""在线用户/字典 CRUD。"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import os

pytestmark = pytest.mark.skipif(os.getenv("RUN_INTEGRATION") != "1", reason="需要真实 PostgreSQL")

from app.modules.system.dict.crud import DictDataCRUD


async def test_dict_batch_delete_and_type_list() -> None:
    auth = SimpleNamespace(user=SimpleNamespace(id=1, is_superuser=True))
    c = DictDataCRUD(auth, None)
    c.get_list = AsyncMock(return_value=[SimpleNamespace(id=1)])
    c.delete = AsyncMock()
    assert await c.batch_delete([1, 2]) == 1
    assert await c.batch_delete([2], exclude_system=False) == 1


async def test_online_controller(test_client, auth_headers) -> None:
    paths = test_client.get("/openapi.json").json()["paths"]
    base = next(p for p in paths if p.endswith("/online/list")).rsplit("/list", 1)[0]
    assert test_client.get(f"{base}/list", headers=auth_headers).status_code == 200
    assert test_client.get(f"{base}/current", headers=auth_headers).status_code == 200
    assert test_client.get(f"{base}/stats", headers=auth_headers).status_code == 200
    assert test_client.request("DELETE", f"{base}/delete", json="badtoken", headers=auth_headers).status_code in (200, 400, 422)
