from __future__ import annotations

from pyw.frontend import frontend_url
from pyw.protocol import PYW_INDEX_URL


def test_frontend_url_default(monkeypatch) -> None:
    monkeypatch.delenv("PYW_DEV_URL", raising=False)
    assert frontend_url() == PYW_INDEX_URL


def test_frontend_url_dev(monkeypatch) -> None:
    monkeypatch.setenv("PYW_DEV_URL", "http://127.0.0.1:5173")
    assert frontend_url() == "http://127.0.0.1:5173"
