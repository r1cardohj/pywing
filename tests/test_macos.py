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


def _install_menu(menu, title: str = "pyw hello"):
    from AppKit import NSApplication
    from pyw.platforms.mac.host import MacHost, MenuActionHandler

    app = SimpleNamespace(menu=menu, options=SimpleNamespace(title=title))
    host = MacHost(app)
    host._menu_handler = MenuActionHandler.alloc().initWithHost_(host)
    ns_app = NSApplication.sharedApplication()
    host.install_main_menu(ns_app)
    return host, ns_app, ns_app.mainMenu()


def _entries(menu):
    return [
        (item.title(), None if item.isSeparatorItem() else str(item.action() or ""), item.keyEquivalent())
        for item in menu.itemArray()
    ]


def _visible(menu):
    return [item for item in menu.itemArray() if not item.isSeparatorItem()]


@pytest.mark.skipif(sys.platform != "darwin", reason="requires AppKit/Foundation")
def test_mac_main_menu_has_a_standard_edit_menu() -> None:
    from pyw import Menu, MenuItem
    from pyw.platforms.mac.host import MacHost

    custom = Menu(
        (
            MenuItem("window", "Window", submenu=Menu(())),
            MenuItem("app", "App", submenu=Menu(())),
        )
    )
    # The app menu is moved to the front, where macOS draws it, and every
    # app gets a Window menu even when the model has none.
    _, _, main_menu = _install_menu(custom)
    assert [item.title() for item in main_menu.itemArray()] == ["App", "Edit", "Window"]
    _, _, main_menu = _install_menu(None)
    assert [item.title() for item in main_menu.itemArray()] == [
        "pyw hello",
        "Edit",
        "Window",
    ]

    # An app that brings its own top-level "edit" menu keeps it.
    own = Menu(
        (
            MenuItem("app", "App", submenu=Menu(())),
            MenuItem("edit", "Own Edit", submenu=Menu(())),
        )
    )
    _, _, main_menu = _install_menu(own)
    assert [item.title() for item in main_menu.itemArray()] == [
        "App",
        "Own Edit",
        "Window",
    ]

    host = MacHost(SimpleNamespace(menu=None, options=SimpleNamespace(title="x")))
    items = _visible(host.build_edit_menu())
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
def test_mac_default_menu_has_app_and_window_items() -> None:
    from AppKit import NSEventModifierFlagCommand, NSEventModifierFlagOption
    from pyw.platforms.mac.host import MacHost

    host, ns_app, main_menu = _install_menu(None)
    app_menu = main_menu.itemAtIndex_(0).submenu()
    app_items = _visible(app_menu)
    assert [item.title() for item in app_items] == [
        "About pyw hello",
        "Hide pyw hello",
        "Hide Others",
        "Show All",
        "Quit pyw hello",
    ]
    about, hide, hide_others, show_all, quit_item = app_items
    assert (str(about.action()), about.target()) == ("showAbout:", host._menu_handler)
    assert (str(hide.action()), hide.keyEquivalent(), hide.target()) == ("hide:", "h", None)
    assert str(hide_others.action()) == "hideOtherApplications:"
    assert hide_others.keyEquivalent() == "h"
    assert hide_others.keyEquivalentModifierMask() == (
        NSEventModifierFlagCommand | NSEventModifierFlagOption
    )
    assert (str(show_all.action()), show_all.target()) == (
        "unhideAllApplications:",
        None,
    )
    assert (str(quit_item.action()), quit_item.keyEquivalent()) == (
        "runMenuItem:",
        "q",
    )
    assert [host._menu_action(item) for item in app_items] == [
        None,
        None,
        None,
        None,
        "quit",
    ]

    window_menu = main_menu.itemAtIndex_(2).submenu()
    assert ns_app.windowsMenu() is window_menu
    assert [
        (item.title(), str(item.action()), item.keyEquivalent(), item.target())
        for item in _visible(window_menu)
    ] == [
        ("Minimize", "performMiniaturize:", "m", None),
        ("Zoom", "performZoom:", "", None),
        ("Close Window", "performClose:", "w", None),
    ]


@pytest.mark.skipif(sys.platform != "darwin", reason="requires AppKit/Foundation")
def test_mac_custom_menu_gets_standard_items_and_keeps_user_order() -> None:
    from pyw import Menu, MenuItem

    def open_about() -> None:
        pass

    window_menu = Menu(
        (
            MenuItem("show", "Show", action="show"),
            MenuItem("hide", "Hide to tray", action="hide"),
            None,
            MenuItem("about", "New window", action=open_about),
        )
    )
    model = Menu(
        (
            MenuItem("window", "Window", submenu=window_menu),
            MenuItem("app", "App", submenu=Menu((MenuItem("quit", "Quit", action="quit"),))),
        )
    )
    host, ns_app, main_menu = _install_menu(model)
    assert [item.title() for item in main_menu.itemArray()] == ["App", "Edit", "Window"]

    app_menu = main_menu.itemAtIndex_(0).submenu()
    assert [item.title() for item in _visible(app_menu)] == [
        "About pyw hello",
        "Hide pyw hello",
        "Hide Others",
        "Show All",
        "Quit",
    ]
    # The user's own Quit item stays; no second Quit is appended.
    assert [item.keyEquivalent() for item in _visible(app_menu)].count("q") == 1

    window_native = main_menu.itemAtIndex_(2).submenu()
    assert ns_app.windowsMenu() is window_native
    items = _visible(window_native)
    assert [item.title() for item in items] == [
        "Show",
        "Hide to tray",
        "New window",
        "Minimize",
        "Close Window",
    ]
    # Cmd-H belongs to the app's Hide, not to hiding the window.
    hide_to_tray = items[1]
    assert hide_to_tray.keyEquivalent() == ""
    assert (items[3].keyEquivalent(), str(items[3].action())) == ("m", "performMiniaturize:")
    assert (items[4].keyEquivalent(), str(items[4].action())) == ("w", "performClose:")


@pytest.mark.skipif(sys.platform != "darwin", reason="requires AppKit/Foundation")
def test_mac_custom_menu_without_quit_gets_one() -> None:
    from pyw import Menu, MenuItem

    model = Menu(
        (
            MenuItem("app", "App", submenu=Menu((MenuItem("show", "Show", action="show"),))),
        )
    )
    _, _, main_menu = _install_menu(model)
    app_items = _visible(main_menu.itemAtIndex_(0).submenu())
    assert [item.title() for item in app_items][-1] == "Quit pyw hello"
    assert app_items[-1].keyEquivalent() == "q"


@pytest.mark.skipif(sys.platform != "darwin", reason="requires AppKit/Foundation")
def test_mac_custom_window_menu_keeps_its_own_shortcuts() -> None:
    from pyw import Menu, MenuItem
    from pyw.platforms.mac.host import MacHost, MenuActionHandler

    app = SimpleNamespace(menu=None, options=SimpleNamespace(title="pyw hello"))
    host = MacHost(app)
    host._menu_handler = MenuActionHandler.alloc().initWithHost_(host)
    custom_window = Menu(
        (
            MenuItem("close", "Close", action="show"),
            MenuItem("min", "Minimize", action="hide"),
        )
    )
    window_menu = host.build_menu(custom_window, title="Window")
    # Model actions cannot bind key equivalents other than quit, so bind them
    # directly to mimic a menu that already owns Cmd-W and Cmd-M.
    _visible(window_menu)[0].setKeyEquivalent_("w")
    _visible(window_menu)[1].setKeyEquivalent_("m")
    host.augment_window_menu(window_menu)
    assert [item.title() for item in _visible(window_menu)] == ["Close", "Minimize"]
    assert len(window_menu.itemArray()) == 2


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
        view, animator = MacHost(app).create_splash(
            WindowOptions(title="pyw hello"), width, height
        )
        assert animator is None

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


@pytest.mark.skipif(sys.platform != "darwin", reason="requires AppKit/Foundation")
def test_mac_splash_plays_a_gif_and_stops_on_request(tmp_path: Path) -> None:
    from AppKit import NSImageView
    from Foundation import NSDate, NSRunLoop
    from pyw import SplashOptions
    from pyw.platforms.mac.gif import decode_gif
    from pyw.platforms.mac.host import MacHost
    from pyw.window import WindowOptions

    gif_path = (
        Path(__file__).resolve().parents[1]
        / "examples"
        / "hello"
        / "public"
        / "splash.gif"
    )
    app = SimpleNamespace(
        splash=SplashOptions(animation=gif_path),
        base_dir=tmp_path,
        background_rgb=(255, 255, 255),
    )
    view, animator = MacHost(app).create_splash(WindowOptions(title="pyw hello"), 720, 480)
    assert animator is not None
    image_view = next(sub for sub in view.subviews() if isinstance(sub, NSImageView))

    def pixels() -> bytes:
        return bytes(image_view.image().representations()[0].bitmapData())

    def wait(seconds: float) -> None:
        NSRunLoop.currentRunLoop().runUntilDate_(
            NSDate.dateWithTimeIntervalSinceNow_(seconds)
        )

    # The first frame is the decoder's own pixels, not AppKit's GIF frame.
    assert pixels() == decode_gif(gif_path.read_bytes()).frames[0]
    wait(0.25)  # three frames at the default 12 fps
    advanced = pixels()
    assert advanced != decode_gif(gif_path.read_bytes()).frames[0]

    animator.stop()
    wait(0.25)
    assert pixels() == advanced


@pytest.mark.skipif(sys.platform != "darwin", reason="requires AppKit/Foundation")
def test_mac_splash_falls_back_to_a_still_image(tmp_path: Path) -> None:
    from AppKit import NSImageView
    from pyw import SplashOptions
    from pyw.platforms.mac.host import MacHost
    from pyw.window import WindowOptions

    _write_png(tmp_path / "logo.png", 96, 96)
    options = WindowOptions(title="pyw hello")
    # A still image named as the animation shows as one frame.
    app = SimpleNamespace(
        splash=SplashOptions(animation="logo.png"),
        base_dir=tmp_path,
        background_rgb=(255, 255, 255),
    )
    view, animator = MacHost(app).create_splash(options, 720, 480)
    assert animator is None
    assert any(isinstance(sub, NSImageView) for sub in view.subviews())

    # A file that cannot be read leaves the splash with text only.
    app = SimpleNamespace(
        splash=SplashOptions(animation="missing.gif"),
        base_dir=tmp_path,
        background_rgb=(255, 255, 255),
    )
    view, animator = MacHost(app).create_splash(options, 720, 480)
    assert animator is None
    assert not any(isinstance(sub, NSImageView) for sub in view.subviews())


@pytest.mark.skipif(sys.platform != "darwin", reason="requires AppKit/Foundation")
def test_mac_create_window_attaches_and_stops_the_splash_animator(tmp_path: Path) -> None:
    from AppKit import NSApplication
    from pyw import SplashOptions
    from pyw.platforms.mac.host import MacHost
    from pyw.window import WindowOptions

    gif_path = (
        Path(__file__).resolve().parents[1]
        / "examples"
        / "hello"
        / "public"
        / "splash.gif"
    )
    html = tmp_path / "index.html"
    html.write_text("<h1>hi</h1>", encoding="utf-8")
    NSApplication.sharedApplication()
    app = SimpleNamespace(
        splash=SplashOptions(animation=gif_path),
        base_dir=tmp_path,
        background_rgb=(238, 243, 239),
    )
    host = MacHost(app)
    host._bridge_js = ""
    options = WindowOptions(title="pyw hello", url=html.as_uri())
    window_id = host.create_window(options, primary=True)

    state = host.windows[window_id]
    assert state.animator is not None
    animator = state.animator
    host.navigation_finished(window_id)
    assert state.animator is None
    assert animator._timer is None

    host.window_closed(window_id)
    assert window_id not in host.windows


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
