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


def test_windows_global_shortcut_parse_and_dispatch() -> None:
    import win32con
    import win32gui

    from pywing.platforms.win.shortcuts import (
        WindowsGlobalShortcutService,
        parse_accelerator,
    )

    assert parse_accelerator("Ctrl+Shift+Space") == (0x0002 | 0x0004, 0x20)
    assert parse_accelerator("CommandOrControl+Alt+F12") == (0x0002 | 0x0001, 0x7B)
    with pytest.raises(ValueError, match="unknown modifier"):
        parse_accelerator("Hyper+K")
    with pytest.raises(ValueError, match="unknown key"):
        parse_accelerator("Ctrl+NoSuchKey")

    service = WindowsGlobalShortcutService(lambda fn: fn())
    fired: list[str] = []
    try:
        try:
            service.register(
                "test",
                "Ctrl+Alt+Shift+F11",
                lambda state: fired.append(state),
            )
        except OSError as exc:
            pytest.skip(f"global shortcut unavailable: {exc}")
        hotkey_id = next(iter(service._callbacks))
        win32gui.SendMessage(
            service._hwnd, win32con.WM_HOTKEY, hotkey_id, 0
        )
        assert fired == ["Pressed"]
        assert service._timer_active is True
        service._poll_released(service._hwnd)
        assert fired == ["Pressed", "Released"]
        assert service._timer_active is False
        assert service.unregister("test") is True
    finally:
        service.unregister_all()
        if service._hwnd and win32gui.IsWindow(service._hwnd):
            win32gui.DestroyWindow(service._hwnd)
