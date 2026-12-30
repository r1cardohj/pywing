from __future__ import annotations

import sys
import threading
import uuid

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows-only")


def test_windows_filter_text() -> None:
    from pywing.host.services import _build_filter_text

    text, ext = _build_filter_text(
        [
            {"name": "Text", "extensions": ["txt", "md"]},
            {"name": "All", "extensions": []},
        ]
    )
    assert text == "Text (*.txt;*.md)\0*.txt;*.md\0All (*.*)\0*.*\0\0", repr(text)
    assert ext == "txt"
    assert _build_filter_text(None) == ("", None)


def test_windows_clipboard_roundtrip() -> None:
    from pywing.host.services import HostClipboardService

    service = HostClipboardService()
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
    from pywing.host.services import HostSingleInstanceService

    app_id = f"pywing-test-{uuid.uuid4().hex[:8]}"
    primary = HostSingleInstanceService()
    secondary = HostSingleInstanceService()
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
        secondary.release()


def test_windows_global_shortcut_parse_and_dispatch(monkeypatch) -> None:
    from pywing.host.context import PN_OK
    from pywing.host.services import (
        HostGlobalShortcutService,
        parse_accelerator,
    )

    assert parse_accelerator("Ctrl+Shift+Space") == (0x0002 | 0x0004, 0x20)
    assert parse_accelerator("CommandOrControl+Alt+F12") == (
        0x0002 | 0x0001,
        0x7B,
    )
    with pytest.raises(ValueError, match="unknown modifier"):
        parse_accelerator("Hyper+K")
    with pytest.raises(ValueError, match="unknown key"):
        parse_accelerator("Ctrl+NoSuchKey")

    class _FakeDll:
        def pn_host_register_hotkey(self, *_args):
            return PN_OK

        def pn_host_unregister_hotkey(self, *_args):
            return PN_OK

    monkeypatch.setattr(
        "pywing.host.services.bind_webview_host_abi", lambda d: d
    )
    monkeypatch.setattr(
        "pywing.host.services.load_host_library", lambda _dll=None: _FakeDll()
    )
    monkeypatch.setattr(
        "pywing.host.services._GetAsyncKeyState", lambda _vk: 0
    )

    service = HostGlobalShortcutService(host_ptr=1234)
    fired: list[str] = []
    service.register(
        "test", "Ctrl+Alt+Shift+F11", lambda state: fired.append(state)
    )
    try:
        hotkey_id = next(iter(service._callbacks))
        service.handle_hotkey_event(hotkey_id)
        assert fired == ["Pressed"]
        service.poll_released()
        assert fired == ["Pressed", "Released"]
        assert service.unregister("test") is True
        assert service.unregister("test") is False
    finally:
        service.unregister_all()
