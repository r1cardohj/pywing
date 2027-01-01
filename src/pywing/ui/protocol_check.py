"""Native UI protocol and build-stamp handshake checks."""

from __future__ import annotations

import ctypes as c
import sys
from pathlib import Path
from typing import Any

from pywing.ui.protocol import ABI_MAJOR, PROTOCOL_VERSION


def rebuild_hint(binary_name: str = "") -> str:
    lower = binary_name.lower()
    if lower.endswith(".dll"):
        return "Rebuild with scripts/build_native.bat (or run pyw dev for host rebuild), or reinstall a matching pywing wheel."
    if lower.endswith(".exe"):
        return "Rebuild with scripts/build_host.bat (or run pyw dev to auto-rebuild), or reinstall a matching pywing wheel."
    if ".dylib" in lower:
        return "Rebuild with scripts/build_native.sh (or run pyw doctor for details), or reinstall a matching pywing wheel."
    if sys.platform == "darwin":
        return "Rebuild with scripts/build_host.sh and scripts/build_native.sh (pyw dev auto-rebuilds the host), or reinstall pywing."
    return "Rebuild the native host (pyw dev auto-rebuilds in a source checkout) or reinstall a matching pywing wheel."



def binary_display_name(dll: Any) -> str:
    name = getattr(dll, "_name", None)
    return str(name) if name else "<ctypes library>"


def verify_host_protocol(dll: Any) -> None:
    from pywing.ui.native import NativeUiError

    name = binary_display_name(dll)
    proto_fn = getattr(dll, "pn_ui_get_protocol_version", None)
    abi_fn = getattr(dll, "pn_ui_get_abi_major", None)

    found_proto = 0
    if proto_fn is not None:
        try:
            proto_fn.restype = c.c_uint32
            proto_fn.argtypes = []
        except (AttributeError, TypeError):
            pass
        found_proto = int(proto_fn())

    found_abi = ABI_MAJOR
    if abi_fn is not None:
        try:
            abi_fn.restype = c.c_uint32
            abi_fn.argtypes = []
        except (AttributeError, TypeError):
            pass
        found_abi = int(abi_fn())

    if found_proto != PROTOCOL_VERSION or found_abi != ABI_MAJOR:
        raise NativeUiError(
            f"native UI protocol mismatch in {name}: host protocol v{found_proto} / ABI v{found_abi}, "
            f"Python expects protocol v{PROTOCOL_VERSION} / ABI v{ABI_MAJOR}. "
            f"Old host binaries that predate pn_ui_get_protocol_version report v0. {rebuild_hint(name)}"
        )

    _verify_host_build_stamp(dll, name)


def _verify_host_build_stamp(dll: Any, name: str) -> None:
    from pywing.host import native_freshness
    from pywing.ui.native import NativeUiError

    raw_path = getattr(dll, "_name", None)
    if not raw_path or not isinstance(raw_path, (str, Path)):
        return
    binary = Path(raw_path)
    if not binary.is_file():
        return
    repo = native_freshness.default_repo_root()
    ok, reason = native_freshness.binary_stamp_status(binary, repo)
    if not ok:
        raise NativeUiError(f"native binary is stale: {reason}. {rebuild_hint(name)}")


def raise_if_host_error(
    dll: Any,
    host_ptr: Any,
    operation: str,
    *,
    ignore_device_lost: bool = False,
) -> None:
    import ctypes as c

    from pywing.ui.native import NativeUiError

    fn = getattr(dll, "pn_host_take_last_error", None)
    if fn is None:
        return
    try:
        fn.argtypes = [c.c_void_p, c.c_char_p, c.c_uint32]
        fn.restype = c.c_int32
    except (AttributeError, TypeError):
        pass
    buf = c.create_string_buffer(1024)
    hp = host_ptr if isinstance(host_ptr, c.c_void_p) else c.c_void_p(int(host_ptr))
    status = int(fn(hp, buf, c.c_uint32(c.sizeof(buf))) or 0)
    if status == -4 and ignore_device_lost:
        return
    if status < 0:
        message = buf.value.decode("utf-8", errors="replace") or "native UI operation failed"
        hint = ""
        if "invalid node" in message or "invalid operation" in message or "protocol" in message:
            hint = f" {rebuild_hint(binary_display_name(dll))}"
        raise NativeUiError(f"{operation} failed (status {status}): {message}{hint}")

