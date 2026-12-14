from __future__ import annotations

from pauri.frontend import frontend_url
from pauri.protocol import PAURI_INDEX_URL


def test_frontend_url_default(monkeypatch) -> None:
    monkeypatch.delenv("PAURI_DEV_URL", raising=False)
    assert frontend_url() == PAURI_INDEX_URL


def test_frontend_url_dev(monkeypatch) -> None:
    monkeypatch.setenv("PAURI_DEV_URL", "http://127.0.0.1:5173")
    assert frontend_url() == "http://127.0.0.1:5173"
