"""Guards the cross-platform contract.

These tests run without a GUI: they fail if OS-specific imports creep back
into the public layer, or if window/event APIs leak native handle semantics.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

import pywing
from pywing.events import EMITTER, EventEmitter
from pywing.platforms import create_host
from pywing.platforms.base import WindowController
from pywing.window_api import (
    get_window,
    install_window_controller,
    reset_window_controller,
)

PUBLIC_MODULES = [
    "app.py",
    "async_runtime.py",
    "close_request.py",
    "commands.py",
    "devprotocol.py",
    "events.py",
    "frontend.py",
    "ipc.py",
    "menu.py",
    "plugins/__init__.py",
    "plugins/base.py",
    "plugins/clipboard.py",
    "plugins/config.py",
    "plugins/dialogs.py",
    "plugins/global_shortcut.py",
    "plugins/notifications.py",
    "plugins/single_instance.py",
    "protocol.py",
    "splash.py",
    "tray.py",
    "window.py",
    "window_api.py",
]


@pytest.fixture(autouse=True)
def _reset_globals():
    reset_window_controller()
    EMITTER.set_transport(None)
    yield
    reset_window_controller()
    EMITTER.set_transport(None)


def test_public_layer_has_no_os_specific_imports() -> None:
    root = Path(pywing.__file__).parent
    offenders = []
    for rel in PUBLIC_MODULES:
        for line in (root / rel).read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith(("import ", "from ")) and any(
                token in stripped
                for token in (
                    "win32",
                    "ctypes",
                    "pythoncom",
                    "AppKit",
                    "objc",
                    "gi.repository",
                )
            ):
                offenders.append(f"{rel}: {stripped}")
    assert not offenders, "OS-specific imports in the public layer:\n" + "\n".join(offenders)


def test_get_window_unbound_raises() -> None:
    with pytest.raises(RuntimeError, match="not available"):
        get_window().show()
    with pytest.raises(RuntimeError, match="not available"):
        get_window().open(title="x")


def test_install_and_reset_controller() -> None:
    class Dummy(WindowController):
        def __init__(self) -> None:
            self.calls: list[object] = []

        def show(self, window=None) -> None:
            self.calls.append(("show", window))

        def hide(self, window=None) -> None:
            self.calls.append("hide")

        def quit(self) -> None:
            self.calls.append("quit")

        def open(self, **kwargs) -> int:
            self.calls.append(("open", kwargs))
            return 7

        def set_title(self, title, *, window=None) -> None:
            self.calls.append(("set_title", title, window))

    Dummy.__abstractmethods__ = frozenset()
    dummy = Dummy()
    install_window_controller(dummy)
    get_window().show(window="main")
    get_window().set_title("x", window=7)
    assert get_window().open(title="x") == 7
    assert dummy.calls == [
        ("show", "main"),
        ("set_title", "x", 7),
        ("open", {"title": "x"}),
    ]

    reset_window_controller()
    with pytest.raises(RuntimeError):
        get_window().show()


def test_unbound_controller_covers_window_surface() -> None:
    from pywing.window import WindowNotFoundError, normalize_theme

    assert normalize_theme(None) == "system"
    assert normalize_theme(" Dark ") == "dark"
    with pytest.raises(ValueError, match="theme must be one of"):
        normalize_theme("blue")
    assert issubclass(WindowNotFoundError, LookupError)
    with pytest.raises(RuntimeError, match="not available"):
        get_window().get_bounds()
    with pytest.raises(RuntimeError, match="not available"):
        get_window().set_theme("dark")
    with pytest.raises(RuntimeError, match="not available"):
        get_window().list_windows()
    with pytest.raises(RuntimeError, match="not available"):
        get_window().close(force=True)
    with pytest.raises(RuntimeError, match="not available"):
        get_window().set_close_interception(True)
    with pytest.raises(RuntimeError, match="not available"):
        get_window().resolve_close("token", True)


def test_emit_window_id_and_hwnd_alias() -> None:
    sent: list[tuple[int | None, dict]] = []
    emitter = EventEmitter()
    emitter.set_transport(lambda target, message: sent.append((target, message)))

    emitter.emit("tick", window=7)
    emitter.emit("tick", hwnd=7)  # deprecated alias, same meaning
    assert [target for target, _ in sent] == [7, 7]

    with pytest.raises(ValueError, match="not conflicting"):
        emitter.emit("tick", window=1, hwnd=2)


def test_create_host_rejects_unsupported_platform(monkeypatch) -> None:
    from pywing import App

    monkeypatch.setattr(sys, "platform", "freebsd")
    with pytest.raises(NotImplementedError, match="no backend"):
        create_host(App())


def test_create_host_selects_macos_lazily(monkeypatch) -> None:
    from pywing import App

    module = types.ModuleType("pywing.host.mac_host")

    class FakeMacHost:
        def __init__(self, app) -> None:
            self.app = app

    module.MacHost = FakeMacHost
    monkeypatch.setitem(sys.modules, "pywing.host.mac_host", module)
    monkeypatch.setattr(sys, "platform", "darwin")
    app = App()
    host = create_host(app)
    assert isinstance(host, FakeMacHost)
    assert host.app is app


def test_create_host_selects_linux_lazily(monkeypatch) -> None:
    from pywing import App

    module = types.ModuleType("pywing.platforms.linux.host")

    class FakeLinuxHost:
        def __init__(self, app) -> None:
            self.app = app

    module.LinuxHost = FakeLinuxHost
    monkeypatch.setitem(sys.modules, "pywing.platforms.linux.host", module)
    monkeypatch.setattr(sys, "platform", "linux")
    app = App(url="about:blank")
    host = create_host(app)
    assert isinstance(host, FakeLinuxHost)
    assert host.app is app
