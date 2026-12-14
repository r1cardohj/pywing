from __future__ import annotations

import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from pyw.platforms.mac.window_controller import MacWindowController


def _write_png(path: Path, width: int, height: int) -> None:
    from AppKit import (
        NSBitmapImageFileTypePNG,
        NSBitmapImageRep,
        NSCalibratedRGBColorSpace,
    )

    rep = NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None, width, height, 8, 4, True, False, NSCalibratedRGBColorSpace, 0, 0
    )
    png = rep.representationUsingType_properties_(NSBitmapImageFileTypePNG, {})
    path.write_bytes(bytes(png))


class FakeHost:
    def __init__(self) -> None:
        self.calls = []

    def show_primary(self) -> None:
        self.calls.append("show")

    def hide_primary(self) -> None:
        self.calls.append("hide")

    def quit_app(self) -> None:
        self.calls.append("quit")

    def open_window(self, options) -> None:
        self.calls.append(("open", options))


def test_mac_controller_marshals_operations_and_inherits_defaults() -> None:
    scheduled = []
    controller = MacWindowController(scheduled.append)
    host = FakeHost()
    controller.bind(host, default_url="pyw://localhost/", default_debug=True)

    controller.show()
    controller.hide()
    controller.open(title="Second")
    assert host.calls == []
    for callback in scheduled:
        callback()

    assert host.calls[:2] == ["show", "hide"]
    operation, options = host.calls[2]
    assert operation == "open"
    assert options.title == "Second"
    assert options.url == "pyw://localhost/"
    assert options.debug is True


def test_mac_controller_ignores_operations_queued_before_unbind() -> None:
    scheduled = []
    controller = MacWindowController(scheduled.append)
    controller.bind(FakeHost(), default_url="about:blank", default_debug=False)
    controller.quit()
    controller.unbind()
    scheduled[0]()  # App can close between queueing and main-thread delivery.
    with pytest.raises(RuntimeError, match="not available"):
        controller.show()


@pytest.mark.skipif(sys.platform != "darwin", reason="requires AppKit/Foundation")
def test_mac_tray_image_fits_the_menu_bar(tmp_path: Path) -> None:
    from AppKit import NSImage, NSMakeSize
    from pyw.platforms.mac import host as mac_host

    # No icon: a template symbol, never the 128pt application icon.
    fallback = mac_host._tray_image(None, tmp_path)
    assert fallback is not None
    assert fallback.isTemplate()
    assert max(fallback.size().width, fallback.size().height) <= mac_host.TRAY_ICON_SIZE

    # A custom icon keeps its aspect ratio instead of being squashed to a square.
    _write_png(tmp_path / "wide.png", 40, 20)
    loaded = mac_host._tray_image("wide.png", tmp_path)
    assert loaded is not None
    assert (loaded.size().width, loaded.size().height) == (18.0, 9.0)

    small = NSImage.alloc().initWithSize_(NSMakeSize(12, 12))
    assert mac_host._fit_tray_image(small) is small

    # A path that does not load falls back to the symbol.
    assert mac_host._tray_image("missing.png", tmp_path) is not None


@pytest.mark.skipif(sys.platform != "darwin", reason="requires AppKit/Foundation")
def test_mac_main_menu_has_a_standard_edit_menu() -> None:
    from AppKit import NSApplication
    from pyw import Menu, MenuItem
    from pyw.platforms.mac.host import MacHost, MenuActionHandler

    def install(menu):
        app = SimpleNamespace(menu=menu, options=SimpleNamespace(title="pyw hello"))
        host = MacHost(app)
        host._menu_handler = MenuActionHandler.alloc().initWithHost_(host)
        host.install_main_menu(NSApplication.sharedApplication())
        main_menu = NSApplication.sharedApplication().mainMenu()
        return [item.title() for item in main_menu.itemArray()]

    custom = Menu(
        (
            MenuItem("window", "Window", submenu=Menu(())),
            MenuItem("app", "App", submenu=Menu(())),
        )
    )
    assert install(custom) == ["Window", "Edit", "App"]
    assert install(None) == ["pyw hello", "Edit"]

    # An app that brings its own top-level "edit" menu keeps it.
    own = Menu(
        (
            MenuItem("app", "App", submenu=Menu(())),
            MenuItem("edit", "Own Edit", submenu=Menu(())),
        )
    )
    assert install(own) == ["App", "Own Edit"]

    host = MacHost(SimpleNamespace(menu=None, options=SimpleNamespace(title="x")))
    items = [item for item in host.build_edit_menu().itemArray() if not item.isSeparatorItem()]
    assert [(item.title(), str(item.action()), item.keyEquivalent()) for item in items] == [
        ("Undo", "undo:", "z"),
        ("Redo", "redo:", "Z"),
        ("Cut", "cut:", "x"),
        ("Copy", "copy:", "c"),
        ("Paste", "paste:", "v"),
        ("Select All", "selectAll:", "a"),
    ]
    # No target: the action travels up the responder chain to the web view.
    assert all(item.target() is None for item in items)


@pytest.mark.skipif(sys.platform != "darwin", reason="requires AppKit/Foundation")
def test_mac_splash_stacks_image_and_text_without_overlap(tmp_path: Path) -> None:
    from pyw import SplashOptions
    from pyw.platforms.mac.host import MacHost
    from pyw.window import WindowOptions

    _write_png(tmp_path / "logo.png", 96, 96)
    width, height = 720, 480
    variants = (
        (SplashOptions(subtitle="Loading…", image="logo.png"), 3),
        (SplashOptions(subtitle="Loading…"), 2),
        (SplashOptions(image="logo.png", subtitle=None), 2),
    )
    for splash, expected in variants:
        app = SimpleNamespace(
            splash=splash, base_dir=tmp_path, background_rgb=(255, 255, 255)
        )
        view = MacHost(app).create_splash(WindowOptions(title="pyw hello"), width, height)

        # Bottom to top: subtitle, title, image. None may reach into the next.
        frames = sorted(
            (sub.frame() for sub in view.subviews()), key=lambda f: f.origin.y
        )
        assert len(frames) == expected
        for lower, upper in zip(frames, frames[1:]):
            assert upper.origin.y >= lower.origin.y + lower.size.height
        # The whole stack is centred vertically.
        bottom = frames[0].origin.y
        top = frames[-1].origin.y + frames[-1].size.height
        assert bottom == pytest.approx(height - top)


@pytest.mark.skipif(sys.platform != "darwin", reason="requires macOS sockets")
def test_mac_dev_reload_socket(tmp_path: Path) -> None:
    from pyw.platforms.mac.dev import ReloadServer, request_ui_reload

    received = threading.Event()
    server = ReloadServer(tmp_path, received.set)
    server.start()
    try:
        assert request_ui_reload(tmp_path, retries=2)
        assert received.wait(timeout=1)
    finally:
        server.close()
    assert not request_ui_reload(tmp_path, retries=1)


@pytest.mark.skipif(sys.platform != "darwin", reason="requires AppKit/Foundation")
def test_mac_scheme_handler_serves_files_and_rejects_traversal(tmp_path: Path) -> None:
    from Foundation import NSURL
    from pyw.platforms.mac.resources import PywSchemeHandler

    (tmp_path / "index.html").write_text("<h1>ok</h1>", encoding="utf-8")

    class FakeTask:
        def __init__(self, uri: str) -> None:
            self.request = lambda: type(
                "Request", (), {"URL": lambda self: NSURL.URLWithString_(uri)}
            )()
            self.responses = []
            self.data = []
            self.finished = False

        def didReceiveResponse_(self, response) -> None:
            self.responses.append(response)

        def didReceiveData_(self, data) -> None:
            self.data.append(bytes(data))

        def didFinish(self) -> None:
            self.finished = True

    handler = PywSchemeHandler.alloc().initWithAssetRoot_(tmp_path)
    ok = FakeTask("pyw://localhost/")
    handler.webView_startURLSchemeTask_(None, ok)
    assert ok.responses[0].statusCode() == 200
    assert ok.responses[0].allHeaderFields()["Content-Type"] == "text/html"
    assert b"<h1>ok</h1>" in b"".join(ok.data)
    assert ok.finished

    denied = FakeTask("pyw://localhost/../secret.txt")
    handler.webView_startURLSchemeTask_(None, denied)
    assert denied.responses[0].statusCode() == 404
