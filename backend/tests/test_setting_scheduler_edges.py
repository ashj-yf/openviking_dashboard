"""配置 URI 边缘。"""

from __future__ import annotations

import pytest

from app.config.setting import settings


def test_setting_uri_edges(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.config.setting.logger", None, raising=False)
    monkeypatch.setattr(settings.__class__, "_warn", classmethod(lambda cls, m: None), raising=False)
    old = settings.DATABASE_TYPE
    old_name = settings.DATABASE_NAME
    try:
        object.__setattr__(settings, "DATABASE_TYPE", "sqlite")
        object.__setattr__(settings, "DATABASE_NAME", "x")
        assert settings.DB_URI.startswith("sqlite:///") and settings.ASYNC_DB_URI.startswith("sqlite+aiosqlite:///")
        object.__setattr__(settings, "DATABASE_NAME", "x.db")
        assert settings.DB_URI.endswith("x.db")
        object.__setattr__(settings, "DATABASE_TYPE", "oracle")
        with pytest.raises(ValueError):
            _ = settings.DB_URI
        with pytest.raises(ValueError):
            _ = settings.ASYNC_DB_URI
    finally:
        object.__setattr__(settings, "DATABASE_TYPE", old)
        object.__setattr__(settings, "DATABASE_NAME", old_name)
