"""IP 归属地查询边缘。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import app.utils.ip_local_util as I


def test_searcher_branches(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(I, "_searcher", None)
    monkeypatch.setattr(I, "_searcher_init_failed", False)
    monkeypatch.setattr(I.xdb_util, "load_content_from_file", lambda p: (_ for _ in ()).throw(RuntimeError("x")))
    assert I._get_searcher() is None
    assert I._get_searcher() is None
    monkeypatch.setattr(I, "_searcher", object())
    assert I._get_searcher() is not None
    monkeypatch.setattr(I, "_searcher", None)
    monkeypatch.setattr(I, "_searcher_init_failed", False)
    monkeypatch.setattr(I.xdb_util, "load_content_from_file", lambda p: b"x")
    monkeypatch.setattr(I.xdb, "new_with_buffer", lambda *a: SimpleNamespace(search=lambda ip: "x"))
    assert I._get_searcher() is not None


def test_query_offline_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(I, "_get_searcher", lambda: None)
    assert I.IpLocalUtil._query_offline("1.1.1.1") == I.LOCATION_UNKNOWN
    monkeypatch.setattr(I, "_get_searcher", lambda: SimpleNamespace(search=lambda ip: (_ for _ in ()).throw(RuntimeError("x"))))
    assert I.IpLocalUtil._query_offline("1.1.1.1") == I.LOCATION_UNKNOWN
    assert I.IpLocalUtil._query_offline("::1") == I.LOCATION_UNKNOWN
