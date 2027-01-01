"""Loader for pywing_native.dll (native UI and pn_host_* runtime exports)."""

from __future__ import annotations

import ctypes
import os
from pathlib import Path
from typing import Any

BIN_DIR = Path(__file__).resolve().parent / "bin"
DLL_PATH = BIN_DIR / "pywing_native.dll"

_DLL_DIRECTORY_HANDLES: list[Any] = []


class NativeError(RuntimeError):
    """Raised when the native shim DLL is missing or fails to load."""


def load_native_dll() -> Any:
    if not DLL_PATH.is_file():
        raise NativeError(
            f"Native shim not found: {DLL_PATH}\n"
            "Build it with scripts/build_native.bat."
        )
    _DLL_DIRECTORY_HANDLES.append(os.add_dll_directory(str(BIN_DIR)))
    try:
        return ctypes.CDLL(str(DLL_PATH))
    except OSError as exc:
        raise NativeError(f"Failed to load native shim: {DLL_PATH}\nDetails: {exc}") from exc
