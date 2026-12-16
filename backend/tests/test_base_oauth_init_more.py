"""OAuth 渠道错误分支。"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

import app.modules.system.auth.oauth_service as O
from app.core.exceptions import CustomException


def test_oauth_channel_edges(monkeypatch) -> None:
    import asyncio
    monkeypatch.setattr(O, "_http_json", AsyncMock(return_value=[]))
    with pytest.raises(CustomException):
        asyncio.run(O.exchange_wechat_token("a", "s", "c"))
    monkeypatch.setattr(O, "_http_text", AsyncMock(return_value="a=1"))
    with pytest.raises(CustomException):
        asyncio.run(O.exchange_qq_token("c", "s", "code", "http://cb"))
    monkeypatch.setattr(O, "_http_json", AsyncMock(return_value=[]))
    with pytest.raises(CustomException):
        asyncio.run(O.fetch_qq_profile("t", "c", "o"))
