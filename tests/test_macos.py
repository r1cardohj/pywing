from __future__ import annotations

import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from pywing.platforms.mac.window_controller import MacWindowController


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

    def show_window(self, window=None) -> None:
        self.calls.append(("show", window))

    def hide_window(self, window=None) -> None:
        self.calls.append(("hide", window))

    def quit_app(self) -> None:
        self.calls.append("quit")

    def open_window(self, options) -> int:
        self.calls.append(("open", options))
        return 42

    def set_title(self, title, window=None) -> None:
        self.calls.append(("set_title", title, window))


def test_mac_controller_marshals_operations_and_inherits_defaults() -> None:
    controller = MacWindowController(lambda callback: callback())
    host = FakeHost()
    controller.bind(host, default_url="pywing://localhost/", default_debug=True)

    controller.show()
    controller.hide("second")
    window_id = controller.open(title="Second")
    controller.set_title("Renamed", window=window_id)

    assert window_id == 42
    show_call, hide_call, open_call, title_call = host.calls
    assert show_call == ("show", None)
    assert hide_call == ("hide", "second")
    operation, options = open_call
    assert operation == "open"
    assert options.title == "Second"
    assert options.url == "pywing://localhost/"
    assert options.debug is True
    assert title_call == ("set_title", "Renamed", 42)


def test_mac_controller_ignores_operations_queued_before_unbind() -> None:
    queued = []
    controller = MacWindowController(lambda callback: queued.append(callback))
    controller.bind(FakeHost(), default_url="about:blank", default_debug=False)
    controller.quit()
    controller.unbind()
    with pytest.raises(RuntimeError, match="not available"):
        queued[0]()  # App can close between queueing and main-thread delivery.
    with pytest.raises(RuntimeError, match="not available"):
        controller.show()


@pytest.mark.skipif(sys.platform != "darwin", reason="requires AppKit/Foundation")
def test_mac_tray_image_fits_the_menu_bar(tmp_path: Path) -> None:
    from AppKit import NSImage, NSMakeSize

    from pywing.platforms.mac import host as mac_host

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


def _install_menu(menu, title: str = "pywing hello"):
    from AppKit import NSApplication

    from pywing.platforms.mac.host import MacHost, MenuActionHandler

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
    from pywing import Menu, MenuItem
    from pywing.platforms.mac.host import MacHost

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
        "pywing hello",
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


    host, ns_app, main_menu = _install_menu(None)
    app_menu = main_menu.itemAtIndex_(0).submenu()
    app_items = _visible(app_menu)
    assert [item.title() for item in app_items] == [
        "About pywing hello",
        "Hide pywing hello",
        "Hide Others",
        "Show All",
        "Quit pywing hello",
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
def test_mac_checked_menu_items_set_initial_state() -> None:
    from pywing import Menu, MenuItem

    custom = Menu(
        (
            MenuItem(
                "view",
                "View",
                submenu=Menu(
                    (
                        MenuItem("minimap", "Minimap", action="show", checked=True),
                        MenuItem("wrap", "Word Wrap", action="show"),
                    )
                ),
            ),
        )
    )
    _, _, main_menu = _install_menu(custom)
    view_item = next(item for item in main_menu.itemArray() if item.title() == "View")
    items = {item.title(): item for item in _visible(view_item.submenu())}
    assert items["Minimap"].state() == 1
    assert items["Word Wrap"].state() == 0


@pytest.mark.skipif(sys.platform != "darwin", reason="requires AppKit/Foundation")
def test_mac_custom_menu_gets_standard_items_and_keeps_user_order() -> None:
    from pywing import Menu, MenuItem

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
        "About pywing hello",
        "Hide pywing hello",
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
    from pywing import Menu, MenuItem

    model = Menu(
        (
            MenuItem("app", "App", submenu=Menu((MenuItem("show", "Show", action="show"),))),
        )
    )
    _, _, main_menu = _install_menu(model)
    app_items = _visible(main_menu.itemAtIndex_(0).submenu())
    assert [item.title() for item in app_items][-1] == "Quit pywing hello"
    assert app_items[-1].keyEquivalent() == "q"


@pytest.mark.skipif(sys.platform != "darwin", reason="requires AppKit/Foundation")
def test_mac_custom_window_menu_keeps_its_own_shortcuts() -> None:
    from pywing import Menu, MenuItem
    from pywing.platforms.mac.host import MacHost, MenuActionHandler

    app = SimpleNamespace(menu=None, options=SimpleNamespace(title="pywing hello"))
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
    from pywing import SplashOptions
    from pywing.platforms.mac.host import MacHost
    from pywing.window import WindowOptions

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
            WindowOptions(title="pywing hello"), width, height
        )
        assert animator is None

        # Bottom to top: subtitle, title, image. None may reach into the next.
        frames = sorted(
            (sub.frame() for sub in view.subviews()), key=lambda f: f.origin.y
        )
        assert len(frames) == expected
        for lower, upper in zip(frames, frames[1:], strict=False):
            assert upper.origin.y >= lower.origin.y + lower.size.height
        # The whole stack is centred vertically.
        bottom = frames[0].origin.y
        top = frames[-1].origin.y + frames[-1].size.height
        assert bottom == pytest.approx(height - top)


@pytest.mark.skipif(sys.platform != "darwin", reason="requires AppKit/Foundation")
def test_mac_splash_plays_a_gif_and_stops_on_request(tmp_path: Path) -> None:
    from AppKit import NSImageView
    from Foundation import NSDate, NSRunLoop

    from pywing import SplashOptions
    from pywing.platforms.mac.gif import decode_gif
    from pywing.platforms.mac.host import MacHost
    from pywing.window import WindowOptions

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
    view, animator = MacHost(app).create_splash(WindowOptions(title="pywing hello"), 720, 480)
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

    from pywing import SplashOptions
    from pywing.platforms.mac.host import MacHost
    from pywing.window import WindowOptions

    _write_png(tmp_path / "logo.png", 96, 96)
    options = WindowOptions(title="pywing hello")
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

    from pywing import SplashOptions
    from pywing.platforms.mac.host import MacHost
    from pywing.window import WindowOptions

    gif_path = (
        Path(__file__).resolve().parents[1]
        / "examples"
        / "hello"
        / "public"
        / "splash.gif"
    )
    NSApplication.sharedApplication()
    app = SimpleNamespace(
        splash=SplashOptions(animation=gif_path),
        base_dir=tmp_path,
        background_rgb=(238, 243, 239),
        plugins=SimpleNamespace(window_ready=lambda *_: None),
    )
    host = MacHost(app)
    host._bridge_js = ""
    options = WindowOptions(title="pywing hello", url="about:blank")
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
    from pywing.platforms.mac.dev import ReloadServer, request_ui_reload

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

    from pywing.platforms.mac.resources import PywingSchemeHandler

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

    handler = PywingSchemeHandler.alloc().initWithAssetRoot_(tmp_path)
    ok = FakeTask("pywing://localhost/")
    handler.webView_startURLSchemeTask_(None, ok)
    assert ok.responses[0].statusCode() == 200
    assert ok.responses[0].allHeaderFields()["Content-Type"] == "text/html"
    assert b"<h1>ok</h1>" in b"".join(ok.data)
    assert ok.finished

    denied = FakeTask("pywing://localhost/../secret.txt")
    handler.webView_startURLSchemeTask_(None, denied)
    assert denied.responses[0].statusCode() == 404


@pytest.mark.skipif(sys.platform != "darwin", reason="requires AppKit/Foundation")
def test_mac_window_api_geometry_state_and_labels(tmp_path: Path) -> None:
    from AppKit import (
        NSApplication,
        NSResizableWindowMask,
        NSTitledWindowMask,
    )

    from pywing.platforms.mac.host import MacHost
    from pywing.window import WindowNotFoundError, WindowOptions

    _write_png(tmp_path / "icon.png", 16, 16)
    NSApplication.sharedApplication()
    app = SimpleNamespace(
        splash=None,
        base_dir=tmp_path,
        background_rgb=(255, 255, 255),
        options=SimpleNamespace(close_to_tray=False),
        tray=None,
        plugins=SimpleNamespace(window_ready=lambda *_: None),
    )
    host = MacHost(app)
    host._bridge_js = ""

    window_id = host.create_window(
        WindowOptions(title="pywing hello", width=400, height=300), primary=True
    )
    try:
        assert host.get_label() == "main"
        assert host.get_label(window=window_id) == "main"
        assert host.get_title() == "pywing hello"
        host.set_title("Renamed", window=window_id)
        assert host.get_title("main") == "Renamed"

        bounds = host.get_bounds()
        assert bounds["width"] >= 400
        assert bounds["height"] > 300
        host.set_bounds(x=110, y=120, width=520, height=360, window=window_id)
        assert host.get_bounds() == {
            "x": 110,
            "y": 120,
            "width": 520,
            "height": 360,
        }
        host.set_size(500, 340)
        assert host.get_size() == {"width": 500, "height": 340}
        host.set_position(130, 140)
        assert host.get_position() == {"x": 130, "y": 140}
        host.set_bounds(width=480)
        assert host.get_bounds()["width"] == 480
        host.set_bounds(height=330)
        assert host.get_bounds()["height"] == 330
        host.center()
        assert host.get_size() == {"width": 480, "height": 330}

        host.set_min_size(260, 200)
        host.set_max_size(900, 700)
        assert host.get_min_size() == {"width": 260, "height": 200}
        assert host.get_max_size() == {"width": 900, "height": 700}
        state = host.windows[window_id]
        assert state.window.minSize().width == 260
        assert state.window.maxSize().height == 700
        host.set_min_size(0, 0)
        host.set_max_size(0, 0)
        assert host.get_min_size() == {"width": 0, "height": 0}
        assert host.get_max_size() == {"width": 0, "height": 0}

        host.set_always_on_top(True)
        assert host.is_always_on_top() is True
        assert state.window.level() == 3  # NSFloatingWindowLevel
        host.set_always_on_top(False)
        assert host.is_always_on_top() is False
        assert state.window.level() == 0

        host.set_theme("dark")
        assert host.get_theme() == "dark"
        assert str(state.window.appearance().name()) == "NSAppearanceNameDarkAqua"
        host.set_theme("light")
        assert str(state.window.appearance().name()) == "NSAppearanceNameAqua"
        host.set_theme("system")
        assert state.window.appearance() is None
        with pytest.raises(ValueError, match="theme must be one of"):
            host.set_theme("neon")

        host.set_decorations(False)
        assert host.has_decorations() is False
        assert not (int(state.window.styleMask()) & NSTitledWindowMask)
        host.set_decorations(True)
        assert host.has_decorations() is True
        assert int(state.window.styleMask()) & NSTitledWindowMask
        host.set_resizable(False)
        assert host.is_resizable() is False
        assert not (int(state.window.styleMask()) & NSResizableWindowMask)
        host.set_resizable(True)
        assert int(state.window.styleMask()) & NSResizableWindowMask

        host.set_icon("icon.png")
        assert host.window_info()["icon"] == "icon.png"
        assert state.window.miniwindowImage() is not None
        host.set_icon(None)
        assert host.window_info()["icon"] is None
        assert state.window.miniwindowImage() is None
        with pytest.raises(ValueError, match="could not be loaded"):
            host.set_icon("missing.png")

        host.hide_window()
        assert host.is_visible() is False
        host.show_window()
        assert host.is_visible() is True

        host.window_fullscreen_changed(window_id, True)
        assert host.is_fullscreen() is True
        host.window_fullscreen_changed(window_id, False)
        assert host.is_fullscreen() is False
        host.set_fullscreen(False)  # already windowed: no-op

        second = host.open_window(
            WindowOptions(
                title="Second",
                label="second",
                width=360,
                height=260,
                x=120,
                y=130,
                decorations=False,
                always_on_top=True,
                theme="dark",
            )
        )
        assert second != window_id
        second_info = host.window_info("second")
        assert second_info["id"] == second
        assert second_info["label"] == "second"
        assert second_info["title"] == "Second"
        assert second_info["bounds"] == {
            "x": 120,
            "y": 130,
            "width": 360,
            "height": 260,
        }
        assert second_info["decorations"] is False
        assert second_info["always_on_top"] is True
        assert second_info["theme"] == "dark"
        assert second_info["maximized"] is False
        assert [info["label"] for info in host.list_windows()] == ["main", "second"]

        with pytest.raises(ValueError, match="label already in use"):
            host.open_window(WindowOptions(title="Duplicate", label="second"))
        with pytest.raises(WindowNotFoundError, match="label"):
            host.get_title("missing")
        with pytest.raises(WindowNotFoundError, match="id"):
            host.get_title(9999)
        with pytest.raises(TypeError, match="window must be"):
            host.get_title(True)

        host.close_window("second")
        assert [info["label"] for info in host.list_windows()] == ["main"]
    finally:
        for state in list(host.windows.values()):
            try:
                state.window.close()
            except Exception:
                pass
        host.windows.clear()


@pytest.mark.skipif(sys.platform != "darwin", reason="requires AppKit/Foundation")
def test_mac_close_request_interception_and_force(tmp_path: Path) -> None:
    from AppKit import NSApplication

    from pywing.events import EMITTER
    from pywing.platforms.mac.host import MacHost
    from pywing.window import WindowOptions

    NSApplication.sharedApplication()
    app = SimpleNamespace(
        splash=None,
        base_dir=tmp_path,
        background_rgb=(255, 255, 255),
        options=SimpleNamespace(close_to_tray=False),
        tray=None,
        plugins=SimpleNamespace(window_ready=lambda *_: None),
    )
    host = MacHost(app)
    host._bridge_js = ""
    window_id = host.create_window(
        WindowOptions(title="Close test", width=400, height=300), primary=True
    )
    borderless_id = host.create_window(
        WindowOptions(
            title="Borderless", width=320, height=240, decorations=False
        )
    )
    messages: list[tuple[int | None, dict]] = []
    EMITTER.set_transport(lambda target, message: messages.append((target, message)))
    try:
        host.set_close_interception(True, window=window_id)
        host.set_close_interception(True, window=borderless_id)
        assert host.window_should_close(window_id) is False
        assert len(messages) == 1
        first_id = messages[0][1]["payload"]["requestId"]
        assert messages[0][0] == window_id
        assert messages[0][1]["payload"]["windowId"] == window_id

        host.close_window(window_id, force=False)
        assert len(messages) == 1  # duplicate while pending is coalesced
        host.resolve_close("wrong-token", True, window=window_id)
        assert window_id in host.windows
        host.resolve_close(first_id, False, window=window_id)
        assert window_id in host.windows

        host.close_window(borderless_id, force=False)
        assert borderless_id in host.windows
        assert len(messages) == 2

        host.close_window(window_id, force=True)
        assert window_id not in host.windows
        assert len(messages) == 2

        borderless_token = messages[1][1]["payload"]["requestId"]
        host.resolve_close(borderless_token, True, window=borderless_id)
        assert borderless_id not in host.windows
    finally:
        EMITTER.set_transport(None)
        for state in list(host.windows.values()):
            state.window.close()
        host.windows.clear()


@pytest.mark.skipif(sys.platform != "darwin", reason="requires AppKit/Foundation")
def test_mac_close_to_tray_precedes_interception(tmp_path: Path) -> None:
    from AppKit import NSApplication

    from pywing.platforms.mac.host import MacHost

    NSApplication.sharedApplication()
    app = SimpleNamespace(
        splash=None,
        base_dir=tmp_path,
        background_rgb=(255, 255, 255),
        options=SimpleNamespace(close_to_tray=True),
        tray=object(),
        plugins=SimpleNamespace(window_ready=lambda *_: None),
    )
    host = MacHost(app)
    from AppKit import NSClosableWindowMask

    host.primary_id = 1
    state = SimpleNamespace(
        id=1, label="main", force_close=False, closed=False, hidden=[]
    )

    class FakeWindow:
        def styleMask(self):
            return NSClosableWindowMask

        def performClose_(self, _sender):
            if host.window_should_close(1):
                state.closed = True

        def close(self):
            state.closed = True

    state.window = FakeWindow()
    host.windows[1] = state
    host._close_requests.set_js_enabled(1, True)
    host.hide_primary = lambda: state.hidden.append(True)  # type: ignore[method-assign]

    host.close_window(1, force=False)
    assert state.hidden == [True]
    assert state.closed is False

    host.close_window(1, force=True)
    assert state.closed is True


@pytest.mark.skipif(sys.platform != "darwin", reason="requires AppKit/Foundation")
def test_mac_web_message_window_self_target(tmp_path: Path) -> None:
    import json

    from pywing.platforms.mac.host import MacHost

    class Router:
        def __init__(self) -> None:
            self.messages = []

        def dispatch(self, message, *, runtime, on_done) -> None:
            self.messages.append(message)

    router = Router()
    host = MacHost(SimpleNamespace(router=router, base_dir=tmp_path))
    host.on_web_message(
        7,
        json.dumps(
            {
                "id": "1",
                "cmd": "window_set_title",
                "args": {"title": "Hi", "window": "__self__"},
            }
        ),
        "pywing://localhost/",
    )
    assert router.messages[0]["args"] == {"title": "Hi", "window": 7}
    host.on_web_message(
        7,
        json.dumps({"id": "2", "cmd": "window_list", "args": {}}),
        "pywing://localhost/",
    )
    assert router.messages[1]["args"] == {}


@pytest.mark.skipif(sys.platform != "darwin", reason="requires AppKit/Foundation")
def test_mac_popup_ns_menu_structure_has_no_action_selectors() -> None:
    from pywing import Menu, MenuItem
    from pywing.platforms.mac.host import MacHost

    host = MacHost(SimpleNamespace(menu=None, options=SimpleNamespace(title="x")))
    model = Menu(
        (
            MenuItem("open", "Open", action="quit"),
            None,
            MenuItem("on", "On", checked=True, enabled=False),
            MenuItem(
                "more",
                "More",
                submenu=Menu((MenuItem("child", "Child"),)),
            ),
        )
    )
    ns_menu = host._build_popup_ns_menu(model)
    assert ns_menu.autoenablesItems() is False
    open_item = ns_menu.itemAtIndex_(0)
    assert open_item.action() is None
    assert open_item.representedObject() == "open"
    assert ns_menu.itemAtIndex_(1).isSeparatorItem()
    on_item = ns_menu.itemAtIndex_(2)
    assert on_item.state() == 1 and on_item.isEnabled() is False
    more_item = ns_menu.itemAtIndex_(3)
    assert more_item.submenu() is not None
    child = more_item.submenu().itemAtIndex_(0)
    assert child.representedObject() == "child"
    assert child.action() is None


@pytest.mark.skipif(sys.platform != "darwin", reason="requires AppKit/Foundation")
def test_mac_host_buffers_events_until_page_ready() -> None:
    from types import SimpleNamespace

    from pywing.events import EarlyEventBuffer
    from pywing.platforms.mac.host import MacHost

    scripts: list[str] = []
    fake_wv = SimpleNamespace(
        evaluateJavaScript_completionHandler_=lambda script, *_args: scripts.append(script)
    )
    host = object.__new__(MacHost)
    host.app = SimpleNamespace(router=None)
    host._early_events = EarlyEventBuffer()
    host.windows = {3: SimpleNamespace(webview=fake_wv, page_ready=False)}

    host.deliver_message(None, {"event": "early", "payload": {"n": 1}})
    host.deliver_message(None, {"event": "early", "payload": {"n": 2}})
    host.deliver_message(None, {"id": "q9", "ok": True, "result": 1})
    assert len(scripts) == 1 and "q9" in scripts[0]

    state = host.windows[3]
    state.page_ready = True
    host._flush_early_events(3)
    assert len(scripts) == 3 and '\\"n\\": 1' in scripts[1] and '\\"n\\": 2' in scripts[2]

    host.navigation_started(3)
    assert state.page_ready is False
    host.deliver_message(None, {"event": "early", "payload": {"n": 3}})
    assert len(scripts) == 3
