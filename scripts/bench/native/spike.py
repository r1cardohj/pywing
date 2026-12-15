"""Drive the native WebView2 spike with ctypes. No CLR is loaded in this process.

Run after building pywing_native.dll:
  uv run python scripts/bench/native/spike.py
"""

from __future__ import annotations

import ctypes
import json
import os
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE / "build"

os.add_dll_directory(str(BUILD))
dll = ctypes.CDLL(str(BUILD / "pywing_native.dll"))

CALLBACK = ctypes.CFUNCTYPE(None, ctypes.c_char_p)
dll.pn_run.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, CALLBACK]
dll.pn_run.restype = ctypes.c_int
dll.pn_post_message.argtypes = [ctypes.c_wchar_p]
dll.pn_close.argtypes = []

T0 = time.perf_counter()


def elapsed() -> float:
    return (time.perf_counter() - T0) * 1000


def on_message(raw: bytes) -> None:
    message = json.loads(raw.decode("utf-8"))
    print(f"[python] {elapsed():8.1f} ms  received {message}", flush=True)
    if message.get("cmd") == "ping":
        # Round trip back into the page through the native shim.
        dll.pn_post_message(json.dumps({"pong": True, "from": "python"}))
    elif message.get("cmd") == "done":
        print(f"[python] {elapsed():8.1f} ms  IPC round trip verified", flush=True)
        dll.pn_close()


def main() -> int:
    callback = CALLBACK(on_message)  # keep alive for the whole run
    user_data = BUILD / "webview2-data"
    user_data.mkdir(parents=True, exist_ok=True)
    url = (HERE / "spike.html").as_uri()

    print(f"[python] {elapsed():8.1f} ms  pn_run begin", flush=True)
    rc = dll.pn_run(str(user_data), url, callback)
    print(f"[python] {elapsed():8.1f} ms  pn_run exited rc={rc}", flush=True)

    # GetModuleHandle does not load anything: it only reports loaded modules.
    candidates = (
        "clr.dll",
        "coreclr.dll",
        "mscoree.dll",
        "Python.Runtime.dll",
        "Microsoft.Web.WebView2.Core.dll",
    )
    loaded = [name for name in candidates if ctypes.windll.kernel32.GetModuleHandleW(name)]
    print(f"[python] CLR modules loaded: {loaded or 'none'}", flush=True)
    return rc if not loaded else 2


if __name__ == "__main__":
    raise SystemExit(main())
