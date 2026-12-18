"""Isolated cost of the CLR side of pywing startup (no window, no WebView2).

This is the upper bound of what removing pythonnet could ever save.
Run: uv run python scripts/bench/clr_cost.py
"""

from __future__ import annotations

import os
import sys
import time

sys.coinit_flags = 2  # COINIT_APARTMENTTHREADED, same as pywing.app
os.environ.setdefault("PYTHONNET_RUNTIME", "netfx")

_marks: list[tuple[str, float]] = []
_last = time.perf_counter()
_t0 = _last


def mark(label: str) -> None:
    global _last
    now = time.perf_counter()
    _marks.append((label, (now - _last) * 1000))
    _last = now


import pythoncom  # noqa: E402

mark("import pythoncom")
pythoncom.CoInitialize()
mark("CoInitialize")

import clr  # noqa: E402

mark("import clr (CLR + pythonnet init)")

import WebView2  # noqa: E402,F401 - import timing is the benchmark

mark("import WebView2 (loads Core + loader)")

clr.AddReference("System.Drawing")
mark("AddReference System.Drawing")
clr.AddReference("System.Threading")
mark("AddReference System.Threading")

from Microsoft.Web.WebView2.Core import CoreWebView2Environment  # noqa: E402,F401

mark("import CoreWebView2Environment")

from System.Collections.Generic import List  # noqa: E402,F401

mark("import System.Collections.Generic")

if __name__ == "__main__":
    for label, ms in _marks:
        print(f"{ms:8.1f} ms  {label}")
    print(f"{(time.perf_counter() - _t0) * 1000:8.1f} ms  TOTAL (CLR side)")
