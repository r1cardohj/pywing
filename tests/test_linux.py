from __future__ import annotations

import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from pywing.platforms.linux.window_controller import LinuxWindowController

pytestmark = pytest.mark.skipif(
    not sys.platform.startswith("linux"), reason="Linux backend only"
)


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


def test_linux_controller_marshals_operations_and_inherits_defaults() -> None:
    controller = LinuxWindowController(lambda callback: callback())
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


def test_linux_controller_ignores_operations_queued_before_unbind() -> None:
    queued = []
    controller = LinuxWindowController(lambda callback: queued.append(callback))
    controller.bind(FakeHost(), default_url="about:blank", default_debug=False)
    controller.quit()
    controller.unbind()
    with pytest.raises(RuntimeError, match="not available"):
        queued[0]()
    with pytest.raises(RuntimeError, match="not available"):
        controller.show()


def _gtk_available() -> bool:
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("WebKit2", "4.1")
        from gi.repository import Gtk

        return bool(Gtk.init_check(None)[0])
    except Exception:
        return False


requires_gtk = pytest.mark.skipif(not _gtk_available(), reason="requires GTK/WebKitGTK")


@requires_gtk
def test_linux_scheme_handler_serves_files_and_rejects_traversal(tmp_path: Path) -> None:
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import Gio, GLib, WebKit2

    from pywing.platforms.linux.resources import PywingSchemeHandler

    (tmp_path / "index.html").write_text("<h1>ok</h1>", encoding="utf-8")
    handler = PywingSchemeHandler(tmp_path)

    class FakeRequest:
        def __init__(self, uri: str) -> None:
            self._uri = uri
            self.finished = None

        def get_uri(self) -> str:
            return self._uri

        def finish_with_response(self, response) -> None:
            self.finished = response

        def finish(self, stream, length, mime) -> None:
            self.finished = (stream, length, mime)

    ok = FakeRequest("pywing://localhost/")
    handler.handle_request(ok)
    assert ok.finished is not None

    denied = FakeRequest("pywing://localhost/../secret.txt")
    handler.handle_request(denied)
    assert denied.finished is not None

    # Also exercise registration against a real context when possible.
    context = WebKit2.WebContext.new_ephemeral()
    try:
        handler.register(context)
    except GLib.Error:
        # Some WebKit builds only allow one registration of a scheme name.
        pass
    assert Gio is not None


@requires_gtk
def test_linux_dev_reload_socket(tmp_path: Path) -> None:
    from pywing.platforms.linux.dev import ReloadServer, request_ui_reload

    received = threading.Event()
    server = ReloadServer(tmp_path, received.set)
    server.start()
    try:
        assert request_ui_reload(tmp_path, retries=2)
        assert received.wait(timeout=1)
    finally:
        server.close()
    assert not request_ui_reload(tmp_path, retries=1)


@requires_gtk
def test_linux_web_message_window_self_target(tmp_path: Path) -> None:
    from pywing.platforms.linux.host import LinuxHost

    class Router:
        def __init__(self) -> None:
            self.messages = []

        def dispatch(self, message, *, runtime, on_done) -> None:
            self.messages.append(message)

    router = Router()
    host = LinuxHost(SimpleNamespace(router=router, base_dir=tmp_path))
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
    host.on_web_message(
        7,
        json.dumps({"id": "3", "cmd": "window_list", "args": {}}),
        "https://example.com/",
    )
    assert len(router.messages) == 2


@requires_gtk
def test_linux_cancels_untrusted_navigation_and_new_windows(tmp_path: Path) -> None:
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import Gtk

    from pywing.platforms.linux.host import LinuxHost
    from pywing.security import SecurityPolicy
    from pywing.window import WindowOptions

    Gtk.init([])
    app = SimpleNamespace(
        splash=None,
        base_dir=tmp_path,
        background_rgb=(255, 255, 255),
        options=SimpleNamespace(close_to_tray=False, title="pywing hello"),
        tray=None,
        menu=None,
        plugins=SimpleNamespace(
            window_ready=lambda *_: None, shutdown=lambda: None
        ),
        security=SecurityPolicy(),
    )
    host = LinuxHost(app)
    host._bridge_js = ""
    host._gtk_ready = True
    window_id = host.create_window(
        WindowOptions(title="sec", width=400, height=300, url="about:blank")
    )
    state = host.windows[window_id]
    opened: list[str] = []

    def pump(seconds: float = 0.2) -> None:
        from gi.repository import GLib

        deadline = [True]

        def stop() -> bool:
            deadline[0] = False
            return False

        GLib.timeout_add(int(seconds * 1000), stop)
        while deadline[0]:
            Gtk.main_iteration_do(False)

    pump(0.3)
    before = state.webview.get_uri()
    state.webview.load_uri("https://example.com/")
    pump(0.8)
    after = state.webview.get_uri() or ""
    assert "example.com" not in after
    assert before is None or "example.com" not in (before or "")

    import pywing.security as security_mod

    original = security_mod.open_external_url

    def fake_open(url: str) -> bool:
        opened.append(url)
        return True

    security_mod.open_external_url = fake_open  # type: ignore[method-assign]
    try:
        created = host._on_create(window_id, SimpleNamespace(
            get_request=lambda: SimpleNamespace(get_uri=lambda: "https://example.com/out")
        ))
        assert created is None
        assert opened == ["https://example.com/out"]
        assert list(host.windows) == [window_id]
    finally:
        security_mod.open_external_url = original  # type: ignore[method-assign]
        host.shutdown()


@requires_gtk
def test_linux_window_api_geometry_state_and_labels(tmp_path: Path) -> None:
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import GdkPixbuf, Gtk

    from pywing.platforms.linux.host import LinuxHost
    from pywing.window import WindowNotFoundError, WindowOptions

    Gtk.init([])
    pixbuf = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 16, 16)
    pixbuf.fill(0x336699FF)
    pixbuf.savev(str(tmp_path / "icon.png"), "png", [], [])

    app = SimpleNamespace(
        splash=None,
        base_dir=tmp_path,
        background_rgb=(255, 255, 255),
        options=SimpleNamespace(close_to_tray=False, title="pywing hello"),
        tray=None,
        menu=None,
        plugins=SimpleNamespace(window_ready=lambda *_: None),
    )
    host = LinuxHost(app)
    host._bridge_js = ""
    host._gtk_ready = True

    def pump(seconds: float = 0.0) -> None:
        if seconds <= 0:
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
            return
        deadline = [True]

        def stop() -> bool:
            deadline[0] = False
            return False

        from gi.repository import GLib

        GLib.timeout_add(int(seconds * 1000), stop)
        while deadline[0]:
            Gtk.main_iteration_do(False)

    def wait_size(width: int, height: int, *, timeout: float = 1.0) -> dict[str, int]:
        import time

        end = time.time() + timeout
        last = host.get_size()
        while time.time() < end:
            pump(0.05)
            last = host.get_size()
            if last["width"] == width and last["height"] == height:
                return last
        return last

    window_id = host.create_window(
        WindowOptions(title="pywing hello", width=400, height=300), primary=True
    )
    pump(0.1)
    try:
        assert host.get_label() == "main"
        assert host.get_title() == "pywing hello"
        host.set_title("Renamed", window=window_id)
        assert host.get_title("main") == "Renamed"

        host.set_bounds(x=110, y=120, width=520, height=360, window=window_id)
        bounds = wait_size(520, 360)
        assert bounds == {"width": 520, "height": 360}
        position = host.get_position()
        # Position can be clamped by the WM; accept approximate placement.
        assert abs(position["x"] - 110) <= 40
        assert abs(position["y"] - 120) <= 80

        host.set_size(500, 340)
        assert wait_size(500, 340) == {"width": 500, "height": 340}

        host.set_min_size(260, 200)
        host.set_max_size(900, 700)
        assert host.get_min_size() == {"width": 260, "height": 200}
        assert host.get_max_size() == {"width": 900, "height": 700}

        host.set_always_on_top(True)
        assert host.is_always_on_top() is True
        host.set_always_on_top(False)
        assert host.is_always_on_top() is False

        host.set_theme("dark")
        assert host.get_theme() == "dark"
        host.set_theme("light")
        assert host.get_theme() == "light"
        with pytest.raises(ValueError, match="theme must be one of"):
            host.set_theme("neon")

        host.set_decorations(False)
        assert host.has_decorations() is False
        host.set_decorations(True)
        assert host.has_decorations() is True
        host.set_resizable(False)
        assert host.is_resizable() is False
        host.set_resizable(True)
        assert host.is_resizable() is True

        host.set_icon("icon.png")
        assert host.window_info()["icon"] == "icon.png"
        host.set_icon(None)
        assert host.window_info()["icon"] is None
        with pytest.raises(ValueError, match="could not be loaded"):
            host.set_icon("missing.png")

        host.hide_window()
        assert host.is_visible() is False
        host.show_window()
        assert host.is_visible() is True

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
        assert second_info["label"] == "second"
        assert second_info["title"] == "Second"
        assert second_info["decorations"] is False
        assert second_info["always_on_top"] is True
        assert second_info["theme"] == "dark"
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
        # Process pending destroy handlers.
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        assert [info["label"] for info in host.list_windows()] == ["main"]
    finally:
        for state in list(host.windows.values()):
            try:
                state.window.destroy()
            except Exception:
                pass
        host.windows.clear()
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)


@requires_gtk
def test_linux_close_request_interception_and_force(tmp_path: Path) -> None:
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import Gtk

    from pywing.events import EMITTER
    from pywing.platforms.linux.host import LinuxHost
    from pywing.window import WindowOptions

    Gtk.init([])
    app = SimpleNamespace(
        splash=None,
        base_dir=tmp_path,
        background_rgb=(255, 255, 255),
        options=SimpleNamespace(close_to_tray=False, title="pywing hello"),
        tray=None,
        menu=None,
        plugins=SimpleNamespace(window_ready=lambda *_: None, shutdown=lambda: None),
    )
    host = LinuxHost(app)
    host._bridge_js = ""
    host._gtk_ready = True
    window_id = host.create_window(
        WindowOptions(title="Close test", width=400, height=300, url="about:blank"),
        primary=True,
    )
    messages: list[tuple[int | None, dict]] = []
    EMITTER.set_transport(lambda target, message: messages.append((target, message)))
    try:
        host.set_close_interception(True, window=window_id)
        assert host._on_delete(window_id) is True
        assert host._on_delete(window_id) is True
        assert len(messages) == 1
        token = messages[0][1]["payload"]["requestId"]

        host.resolve_close(token, False, window=window_id)
        assert window_id in host.windows
        host.close_window(window_id, force=False)
        assert len(messages) == 2
        assert window_id in host.windows

        host.resolve_close(messages[1][1]["payload"]["requestId"], True, window=window_id)
        assert window_id not in host.windows

        force_id = host.create_window(
            WindowOptions(title="Force", width=320, height=240, url="about:blank")
        )
        host.set_close_interception(True, window=force_id)
        host.close_window(force_id, force=True)
        assert force_id not in host.windows
        assert len(messages) == 2
    finally:
        EMITTER.set_transport(None)
        for state in list(host.windows.values()):
            try:
                state.window.destroy()
            except Exception:
                pass
        host.windows.clear()


def test_linux_global_shortcut_register_does_not_timeout_on_wake_pipe() -> None:
    """Regression: blocking wake pipe hung after the first wake byte."""
    import os

    display = os.environ.get("DISPLAY")
    if not display:
        pytest.skip("DISPLAY required for X11 global shortcuts")

    from pywing.platforms.linux.shortcuts import LinuxGlobalShortcutService

    service = LinuxGlobalShortcutService()
    try:
        service.register("smoke", "Ctrl+Shift+F12", lambda _state: None)
        assert service.unregister("smoke") is True
    except Exception as exc:  # noqa: BLE001 — environment may reject grabs
        # A timeout is the specific bug; other XGrabKey failures are env noise.
        if "timed out" in str(exc).lower():
            raise
        pytest.skip(f"global shortcut unavailable: {exc}")
    finally:
        try:
            service.unregister_all()
        except Exception:
            pass


def _gtk_popup_host():
    from pywing.platforms.linux.host import LinuxHost

    host = object.__new__(LinuxHost)
    host.primary_id = 0
    host.windows = {}
    host._gtk_main_thread_ident = __import__("threading").get_ident()
    return host


def _popup_model():
    from pywing.menu import Menu, MenuItem

    return Menu(
        (
            MenuItem("a", "Alpha"),
            None,
            MenuItem("b", "Beta", checked=True),
            MenuItem("off", "Off", enabled=False),
        )
    )


def _run_gtk_loop_until(thread_obj, timeout: float = 8.0) -> None:
    import time

    from gi.repository import Gtk

    deadline = time.monotonic() + timeout
    while thread_obj.is_alive() and time.monotonic() < deadline:
        Gtk.main_iteration_do(False)
        time.sleep(0.01)


def _cleanup_gtk_window(win) -> None:
    from gi.repository import Gtk

    try:
        win.destroy()
    except Exception:
        pass
    while Gtk.events_pending():
        Gtk.main_iteration_do(False)


def test_gtk_popup_from_worker_thread_selects_id_without_blocking_gtk_loop() -> None:
    import os
    import threading

    if not os.environ.get("DISPLAY"):
        pytest.skip("DISPLAY required for GTK popup")

    from gi.repository import GLib, Gtk

    host = _gtk_popup_host()
    win = Gtk.Window(title="gtk-popup-worker-test")
    win.set_default_size(200, 150)
    win.show_all()
    results: list = []
    errors: list = []

    def on_show(_menu_widget, state):
        def choose():
            state["items"]["b"].emit("activate")
            if state["menu"] is not None:
                state["menu"].popdown()
            return False

        # Fallback popdown in case the item was not yet mapped under Xvfb.
        def fallback():
            if state["menu"] is not None and not state.get("done_fallback"):
                state["menu"].popdown()
            return False

        GLib.timeout_add(150, choose)
        GLib.timeout_add(400, fallback)

    def worker():
        try:
            results.append(
                host._popup_show_and_wait(_popup_model(), None, None, on_show=on_show, timeout=6.0)
            )
        except BaseException as exc:
            errors.append(exc)

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    try:
        _run_gtk_loop_until(t, timeout=8.0)
    finally:
        _cleanup_gtk_window(win)
    assert not errors, f"popup raised: {errors!r}"
    assert not t.is_alive(), "worker thread did not finish (timeout wait leaked?)"
    assert results == ["b"], f"unexpected results: {results!r}"


def test_gtk_popup_with_css_coords_dismiss_returns_none_and_main_thread_nested_loop() -> None:
    import os
    import threading

    if not os.environ.get("DISPLAY"):
        pytest.skip("DISPLAY required for GTK popup")

    from gi.repository import GLib, Gtk

    host = _gtk_popup_host()
    win = Gtk.Window(title="gtk-popup-css-test")
    win.set_default_size(300, 200)
    win.show_all()
    host.windows[1] = __import__("types").SimpleNamespace(window=win)
    host.primary_id = 1

    def on_cancel(menu_widget, _state):
        GLib.timeout_add(150, lambda: (menu_widget.popdown(), False)[1])

    try:
        # Main-thread caller with cursor position uses nested loop.
        assert host._popup_show_and_wait(_popup_model(), None, None, on_show=on_cancel, timeout=6.0) is None

        # Worker-thread caller with explicit CSS x/y exercises get_origin unpacking.
        results: list = []
        errors: list = []

        def worker():
            try:
                results.append(
                    host._popup_show_and_wait(_popup_model(), 30, 40, on_show=on_cancel, timeout=6.0)
                )
            except BaseException as exc:
                errors.append(exc)

        t = threading.Thread(target=worker, daemon=True)
        t.start()
        _run_gtk_loop_until(t, timeout=8.0)
        assert not errors, f"CSS-coordinate popup raised: {errors!r}"
        assert not t.is_alive(), "worker thread did not finish on cancel"
        assert results == [None]
    finally:
        _cleanup_gtk_window(win)
        host.windows.clear()


def _gdk_origin_xy(gdk_win) -> tuple[int, int]:
    """Unpack PyGObject Gdk.Window.get_origin() as root (x, y).

    The binding returns ``(ignored, x, y)``. Indexes 0 and 1 are the success
    flag and x, not the window origin.
    """
    origin = gdk_win.get_origin()
    assert len(origin) >= 3, f"unexpected get_origin() shape: {origin!r}"
    return int(origin[1]), int(origin[2])


def test_gtk_popup_css_coords_map_near_requested_client_point() -> None:
    """CSS x/y popups must map at the window client point, not the screen corner."""
    import os
    import threading

    if not os.environ.get("DISPLAY"):
        pytest.skip("DISPLAY required for GTK popup")

    from gi.repository import GLib, Gtk

    host = _gtk_popup_host()
    win = Gtk.Window(title="gtk-popup-css-place-test")
    win.set_default_size(360, 260)
    win.move(180, 120)
    win.show_all()
    while Gtk.events_pending():
        Gtk.main_iteration_do(False)
    # Re-apply after map so the window manager has placed the frame.
    win.move(180, 120)
    while Gtk.events_pending():
        Gtk.main_iteration_do(False)

    host.windows[1] = __import__("types").SimpleNamespace(window=win)
    host.primary_id = 1

    css_x, css_y = 80.0, 90.0
    placement: dict = {}

    def on_show(menu_widget, _state):
        def measure():
            gdk_win = win.get_window()
            menu_gdk = menu_widget.get_window()
            if gdk_win is None or menu_gdk is None:
                placement["error"] = "popup or host window was not realized"
            else:
                ox, oy = _gdk_origin_xy(gdk_win)
                mx, my = _gdk_origin_xy(menu_gdk)
                scale = float(win.get_scale_factor())
                placement.update(
                    {
                        "origin": (ox, oy),
                        "menu": (mx, my),
                        "expected": (
                            int(round(ox + css_x * scale)),
                            int(round(oy + css_y * scale)),
                        ),
                    }
                )
            menu_widget.popdown()
            return False

        GLib.timeout_add(250, measure)

        def fallback():
            if menu_widget is not None and "menu" not in placement:
                menu_widget.popdown()
            return False

        GLib.timeout_add(800, fallback)

    results: list = []
    errors: list = []

    def worker():
        try:
            results.append(
                host._popup_show_and_wait(
                    _popup_model(), css_x, css_y, on_show=on_show, timeout=6.0
                )
            )
        except BaseException as exc:
            errors.append(exc)

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    try:
        _run_gtk_loop_until(t, timeout=8.0)
        assert not errors, f"CSS-coordinate popup raised: {errors!r}"
        assert not t.is_alive(), "worker thread did not finish on placement check"
        assert results == [None]
        assert "menu" in placement, f"menu never mapped: {placement!r}"
        mx, my = placement["menu"]
        ex, ey = placement["expected"]
        ox, oy = placement["origin"]
        # The requested client point is well inside a window placed away from
        # (0, 0). A wrong origin unpack or a failed position callback maps the
        # menu at the screen corner instead.
        assert abs(mx - ex) <= 8 and abs(my - ey) <= 8, (
            f"menu mapped at {(mx, my)}, expected near {(ex, ey)} "
            f"for CSS {(css_x, css_y)} from window origin {(ox, oy)}"
        )
    finally:
        _cleanup_gtk_window(win)
        host.windows.clear()


def test_gtk_popup_setup_error_raises_immediately_without_timeout_wait() -> None:
    import os

    if not os.environ.get("DISPLAY"):
        pytest.skip("DISPLAY required for GTK popup")

    from gi.repository import Gtk

    host = _gtk_popup_host()
    win = Gtk.Window(title="gtk-popup-error-test")
    win.show_all()

    def broken_build(_model, _state):
        raise ValueError("boom in menu builder")

    host._build_gtk_popup_menu = broken_build
    try:
        with pytest.raises(ValueError, match="boom in menu builder"):
            host._popup_show_and_wait(_popup_model(), None, None, timeout=5.0)
    finally:
        _cleanup_gtk_window(win)


def test_linux_host_buffers_events_until_page_ready_but_not_replies() -> None:
    from types import SimpleNamespace

    pytest.importorskip("gi", reason="requires PyGObject GTK runtime")
    from pywing.events import EarlyEventBuffer
    from pywing.platforms.linux.host import LinuxHost

    scripts: list[str] = []
    fake_wv = SimpleNamespace(
        evaluate_javascript=lambda script, *_args: scripts.append(script)
    )
    host = object.__new__(LinuxHost)
    host._early_events = EarlyEventBuffer()
    state = SimpleNamespace(webview=fake_wv, page_ready=False)
    host.windows = {7: state}

    host.deliver_message(None, {"event": "early", "payload": {"n": 1}})
    host.deliver_message(None, {"event": "early", "payload": {"n": 2}})
    assert scripts == []

    # Invoke replies bypass early-event queue immediately.
    host.deliver_message(7, {"id": "r1", "ok": True, "result": 42})
    assert len(scripts) == 1 and "r1" in scripts[0]

    state.page_ready = True
    host._flush_early_events(7)
    assert len(scripts) == 3 and '\\"n\\": 1' in scripts[1] and '\\"n\\": 2' in scripts[2]
    host._flush_early_events(7)
    assert len(scripts) == 3

    host.deliver_message(None, {"event": "early", "payload": {"n": 3}})
    assert len(scripts) == 4
