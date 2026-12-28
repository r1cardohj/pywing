from __future__ import annotations

import os
import threading
import time

_lock = threading.Lock()


def trace(label: str) -> None:
    if os.environ.get("PYWING_TRACE") != "1":
        return
    path = os.environ.get("PYWING_TRACE_OUT", "")
    line = f"{time.time():.6f}\t{label}\n"
    if path:
        with _lock:
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(line)
    else:
        print(f"[pywing trace] {line}", end="", flush=True)
