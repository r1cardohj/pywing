from __future__ import annotations

import sys
import time
from pathlib import Path

import psutil
import pytest

from pywing.testing import E2ESession, launch

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows-only")


def _write_app(root: Path, *, destroy_after: float | None) -> Path:
    app_dir = root / "background-app"
    (app_dir / "src-pywing").mkdir(parents=True)
    (app_dir / "dist-frontend").mkdir()
    (app_dir / "pywing.toml").write_text(
        '[app]\nname = "background-e2e"\nentry = "src-pywing/main.py"\n',
        encoding="utf-8",
    )
    (app_dir / "dist-frontend" / "index.html").write_text(
        "<!doctype html><html><body><p id='ready'>ready</p></body></html>",
        encoding="utf-8",
    )
    option = "None" if destroy_after is None else repr(destroy_after)
    (app_dir / "src-pywing" / "main.py").write_text(
        f'''from pathlib import Path
import threading
import time

from pywing import App, get_window
from pywing.project import resolve_app_root

ROOT = resolve_app_root(Path(__file__).resolve().parent)
CONTROL = ROOT / "control"


def control_window() -> None:
    CONTROL.mkdir(exist_ok=True)
    while True:
        for request in CONTROL.glob("*.cmd"):
            action = request.read_text(encoding="utf-8")
            request.unlink(missing_ok=True)
            if action == "hide":
                get_window().hide()
            elif action == "show":
                get_window().show()
            elif action == "minimize":
                get_window().minimize()
            elif action == "restore":
                get_window().restore()
        time.sleep(0.02)


if __name__ == "__main__":
    threading.Thread(target=control_window, daemon=True).start()
    App(
        url="pywing://localhost/",
        base_dir=ROOT,
        splash=False,
        background_destroy_after={option},
    ).run()
''',
        encoding="utf-8",
    )
    return app_dir


def _request(app_dir: Path, action: str) -> None:
    control = app_dir / "control"
    control.mkdir(exist_ok=True)
    temporary = control / f"{action}.tmp"
    temporary.write_text(action, encoding="utf-8")
    for attempt in range(40):
        try:
            temporary.replace(control / f"{action}.cmd")
            return
        except PermissionError:
            if attempt == 39:
                raise
            time.sleep(0.05)


def _wait_window(app: E2ESession, key: str, value: bool) -> None:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        windows = app.windows()
        if windows and bool(windows[0][key]) is value:
            return
        time.sleep(0.05)
    raise AssertionError(f"window {key} did not become {value}: {app.windows()}")


def _webview_pids(app: E2ESession) -> set[int]:
    try:
        process = psutil.Process(app.pid)
        return {
            child.pid
            for child in process.children(recursive=True)
            if child.name() == "msedgewebview2.exe"
        }
    except psutil.NoSuchProcess:
        return set()


def _wait_webviews(app: E2ESession, *, present: bool) -> None:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if bool(_webview_pids(app)) is present:
            return
        time.sleep(0.1)
    raise AssertionError(
        f"WebView presence did not become {present}: {_webview_pids(app)}"
    )


def test_background_suspend_preserves_page_state(tmp_path: Path) -> None:
    app_dir = _write_app(tmp_path, destroy_after=None)
    with launch(app_dir, startup_timeout=60.0) as app:
        assert app.eval("window.__backgroundState = 42") == 42

        _request(app_dir, "hide")
        _wait_window(app, "visible", False)
        time.sleep(0.5)
        assert _webview_pids(app)

        _request(app_dir, "show")
        _wait_window(app, "visible", True)
        assert app.eval("window.__backgroundState") == 42

        _request(app_dir, "minimize")
        _wait_window(app, "minimized", True)
        _request(app_dir, "restore")
        _wait_window(app, "minimized", False)
        assert app.eval("window.__backgroundState") == 42


def test_background_destroy_releases_webviews_and_recreates_on_show(
    tmp_path: Path,
) -> None:
    app_dir = _write_app(tmp_path, destroy_after=0.2)
    with launch(app_dir, startup_timeout=60.0) as app:
        assert app.eval("window.__backgroundState = 42") == 42

        _request(app_dir, "hide")
        _wait_window(app, "visible", False)
        _wait_webviews(app, present=False)

        _request(app_dir, "show")
        _wait_window(app, "visible", True)
        _wait_webviews(app, present=True)
        app.wait_for("#ready", timeout=20.0)
        assert app.eval("typeof window.__backgroundState") == "undefined"

        assert app.eval("window.__backgroundState = 43") == 43
        _request(app_dir, "hide")
        _wait_window(app, "visible", False)
        _request(app_dir, "show")
        _wait_window(app, "visible", True)
        time.sleep(0.5)
        assert app.eval("window.__backgroundState") == 43
        assert _webview_pids(app)
