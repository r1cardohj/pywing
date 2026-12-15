from __future__ import annotations

import sys
import threading
import uuid

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows-only")


def test_windows_filter_text() -> None:
    from pywing.platforms.win.capabilities import _build_filter_text

    text, ext = _build_filter_text(
        [
            {"name": "Text", "extensions": ["txt", "md"]},
            {"name": "All", "extensions": []},
        ]
    )
    assert text == "Text (*.txt;*.md)\0*.txt;*.md\0All (*.*)\0*.*\0\0"
    assert ext == "txt"
    assert _build_filter_text(None) == ("", None)


def test_windows_clipboard_roundtrip() -> None:
    from pywing.platforms.win.capabilities import WindowsClipboardService

    service = WindowsClipboardService()
    try:
        original = service.read_text()
    except Exception as exc:  # noqa: BLE001 — headless CI may lack a clipboard
        pytest.skip(f"clipboard unavailable: {exc}")
    try:
        service.write_text("pywing-clipboard-test 你好")
        assert service.read_text() == "pywing-clipboard-test 你好"
    finally:
        service.write_text(original)


def test_windows_single_instance_acquire_and_forward() -> None:
    from pywing.platforms.win.capabilities import WindowsSingleInstanceService

    app_id = f"pywing-test-{uuid.uuid4().hex[:8]}"
    primary = WindowsSingleInstanceService()
    secondary = WindowsSingleInstanceService()
    received: list[dict] = []
    done = threading.Event()

    def on_second(payload: dict) -> None:
        received.append(payload)
        done.set()

    assert primary.acquire(app_id, on_second) is True
    try:
        assert secondary.acquire(app_id, lambda payload: None) is False
        assert done.wait(timeout=3.0)
        assert received and set(received[0]) == {"args", "cwd"}
        assert isinstance(received[0]["args"], list)
    finally:
        primary.release()
