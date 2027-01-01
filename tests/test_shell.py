from __future__ import annotations

import pytest

from pywing.shell import open_external_url


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://example.com/docs", True),
        ("http://127.0.0.1:8080/path", True),
        ("mailto:hello@example.com", True),
        ("javascript:alert(1)", False),
        ("file:///etc/passwd", False),
        ("pywing://localhost/index.html", False),
        ("about:blank", False),
        ("/local/path.html", False),
        ("https://", False),
        ("", False),
    ],
)
def test_open_external_url_schemes(monkeypatch, url: str, expected: bool) -> None:
    calls: list[tuple[str, int]] = []

    def fake_open(target: str, new: int = 0) -> bool:
        calls.append((target, new))
        return True

    monkeypatch.setattr("pywing.shell.webbrowser.open", fake_open)
    assert open_external_url(url) is expected
    if expected:
        assert calls == [(url.strip(), 2)]
    else:
        assert calls == []


def test_open_external_url_handles_browser_errors(monkeypatch) -> None:
    def raise_error(url: str, new: int = 0) -> bool:
        raise RuntimeError("no browser")

    monkeypatch.setattr("pywing.shell.webbrowser.open", raise_error)
    assert open_external_url("https://example.com") is False

    monkeypatch.setattr("pywing.shell.webbrowser.open", lambda url, new=0: False)
    assert open_external_url("https://example.com") is False


def test_open_external_url_not_in_top_level_exports() -> None:
    import pywing

    assert "open_external_url" not in pywing._EXPORTS
    assert "open_external_url" not in pywing.__all__
