from __future__ import annotations

import ctypes

DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
WM_DPICHANGED = 0x02E0


def ensure_dpi_awareness() -> bool:
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
    except (AttributeError, OSError):
        return False

    set_context = getattr(user32, "SetProcessDpiAwarenessContext", None)
    if set_context is not None:
        set_context.argtypes = [ctypes.c_void_p]
        set_context.restype = ctypes.c_bool
        if set_context(ctypes.c_void_p(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)):
            return True
        try:
            shcore = ctypes.WinDLL("shcore", use_last_error=True)
            get_awareness = shcore.GetProcessDpiAwareness
            get_awareness.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
            get_awareness.restype = ctypes.c_long
            awareness = ctypes.c_int(0)
            if get_awareness(None, ctypes.byref(awareness)) == 0 and awareness.value > 0:
                return True
        except (AttributeError, OSError):
            pass

    set_legacy = getattr(user32, "SetProcessDPIAware", None)
    if set_legacy is not None:
        set_legacy.argtypes = []
        set_legacy.restype = ctypes.c_bool
        return bool(set_legacy())
    return False
