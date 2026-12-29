from __future__ import annotations

import importlib.util
import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest
from native_ui_support import NATIVE_UI_AVAILABLE

from pywing import App, get_window
from pywing.automation_client import send_request
from pywing.plugins.automation import AutomationPlugin

pytestmark = pytest.mark.skipif(
    not NATIVE_UI_AVAILABLE, reason="native automation requires Windows or macOS native UI"
)


def test_agent_socket_drives_native_greeting(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = Path("examples/native-greeting/src-pywing/main.py").resolve()
    spec = importlib.util.spec_from_file_location("native_greeting_agent_test", source)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)

    runtime_dir = tmp_path / "automation"
    runtime_dir.mkdir()
    monkeypatch.setenv("PYWING_AUTOMATION_HOME", str(runtime_dir))
    monkeypatch.setenv("PYWING_AUTOMATION", "0")
    plugin = AutomationPlugin(runtime_dir=runtime_dir)
    app = App(
        content=module.NativeView(module.greeting_view),
        title="pywing native greeting",
        base_dir=tmp_path,
        plugins=[plugin],
        splash=False,
    )
    errors: list[BaseException] = []
    screenshot_path = tmp_path / "greeting.png"

    def drive() -> None:
        try:
            discovery = runtime_dir / f"{os.getpid()}.json"
            deadline = time.time() + 15
            while time.time() < deadline and not discovery.is_file():
                time.sleep(0.05)
            instance = json.loads(discovery.read_text(encoding="utf-8"))

            snapshot = None
            deadline = time.time() + 15
            while time.time() < deadline:
                try:
                    snapshot = send_request(
                        instance,
                        "snapshot",
                        {"window": None, "session": "agent", "full": True},
                    )
                    break
                except Exception:
                    time.sleep(0.1)
            assert snapshot is not None
            assert "Enter your name" in snapshot["text"]

            textbox = next(entry["ref"] for entry in snapshot["entries"] if entry["role"] == "textbox")
            greet = next(
                entry["ref"]
                for entry in snapshot["entries"]
                if entry["role"] == "button" and entry["text"] == "Greet"
            )
            filled = send_request(
                instance,
                "fill",
                {
                    "window": None,
                    "session": "agent",
                    "selector": textbox,
                    "value": "Ada",
                    "settle": True,
                },
            )
            assert "Ada" in filled["diff"]

            text_value = send_request(
                instance,
                "text",
                {"window": None, "session": "agent", "selector": textbox},
            )
            assert text_value["value"] == "Ada"

            clicked = send_request(
                instance,
                "click",
                {
                    "window": None,
                    "session": "agent",
                    "selector": greet,
                    "settle": True,
                },
            )
            assert "Hello, Ada!" in clicked["diff"]
            shot = send_request(
                instance, "screenshot", {"window": None, "path": str(screenshot_path)}
            )
            assert shot["size"] > 1000
            assert screenshot_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")

            send_request(
                instance,
                "key",
                {
                    "window": None,
                    "session": "agent",
                    "selector": textbox,
                    "keys": ["End"],
                },
            )
            send_request(
                instance,
                "type",
                {"window": None, "session": "agent", "text": "!"},
            )
            final_text = send_request(
                instance,
                "text",
                {"window": None, "session": "agent", "selector": textbox},
            )
            assert final_text["value"] == "Ada!"
            if sys.platform == "win32":
                import ctypes

                user32 = ctypes.WinDLL("user32", use_last_error=True)
                user32.PostMessageW.argtypes = [
                    ctypes.c_void_p,
                    ctypes.c_uint32,
                    ctypes.c_size_t,
                    ctypes.c_ssize_t,
                ]
                user32.PostMessageW(ctypes.c_void_p(snapshot["window"]), 0x0010, 0, 0)
            else:
                get_window().close(force=True, window=snapshot["window"])
        except BaseException as exc:
            errors.append(exc)

    worker = threading.Thread(target=drive)
    worker.start()
    app.run()
    worker.join(timeout=20)
    assert not worker.is_alive()
    assert not errors, errors[0] if errors else None
