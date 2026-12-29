import ctypes
import struct
import sys
import time

KIND_COLUMN = 1
KIND_TEXT = 2
KIND_BUTTON = 3
KIND_TEXT_INPUT = 4

COL = 100
LABEL = 101
BUTTON = 102
INPUT = 103


class PnUiString(ctypes.Structure):
    _fields_ = [("data", ctypes.c_void_p), ("size", ctypes.c_size_t)]


class PnUiColor(ctypes.Structure):
    _fields_ = [
        ("r", ctypes.c_float),
        ("g", ctypes.c_float),
        ("b", ctypes.c_float),
        ("a", ctypes.c_float),
    ]


class PnUiLength(ctypes.Structure):
    _fields_ = [("kind", ctypes.c_uint32), ("value", ctypes.c_float)]


class PnUiInsets(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_float),
        ("top", ctypes.c_float),
        ("right", ctypes.c_float),
        ("bottom", ctypes.c_float),
    ]


class PnUiPoint(ctypes.Structure):
    _fields_ = [("x", ctypes.c_float), ("y", ctypes.c_float)]


class PnUiValueUnion(ctypes.Union):
    _fields_ = [
        ("boolean", ctypes.c_int32),
        ("int32_value", ctypes.c_int32),
        ("float64_value", ctypes.c_double),
        ("enum_value", ctypes.c_uint32),
        ("string", PnUiString),
        ("color", PnUiColor),
        ("length", PnUiLength),
        ("insets", PnUiInsets),
        ("point", PnUiPoint),
    ]


class PnUiValue(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int32), ("data", PnUiValueUnion)]


class PnUiEvent(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("type", ctypes.c_int32),
        ("node", ctypes.c_uint64),
        ("sequence", ctypes.c_uint64),
        ("detail", ctypes.c_uint32),
        ("value", PnUiValue),
    ]


class PnUiTheme(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("window_background", PnUiColor),
        ("surface_background", PnUiColor),
        ("input_background", PnUiColor),
        ("text_primary", PnUiColor),
        ("text_secondary", PnUiColor),
        ("accent", PnUiColor),
        ("border", PnUiColor),
        ("disabled_border", PnUiColor),
        ("selection_background", PnUiColor),
        ("scrollbar_thumb", PnUiColor),
        ("scrollbar_thumb_active", PnUiColor),
        ("focus_ring_width", ctypes.c_float),
        ("border_width", ctypes.c_float),
    ]


def _op(opcode, payload=b""):
    return struct.pack("<IHH", 8 + len(payload), opcode, 0) + payload


def create(node_id, kind):
    return _op(1, struct.pack("<QI", node_id, kind))


def set_root_child(node_id):
    return _op(3, struct.pack("<Q", node_id))


def set_children(parent_id, child_ids):
    return _op(
        4,
        struct.pack("<QI", parent_id, len(child_ids))
        + b"".join(struct.pack("<Q", c) for c in child_ids),
    )


def set_event_mask(node_id, mask):
    return _op(7, struct.pack("<QI", node_id, mask))


def prop_text(node_id, text):
    raw = text.encode("utf-8")
    return _op(
        5,
        struct.pack("<QII", node_id, 0x0300, 5)
        + struct.pack("<I", len(raw))
        + raw,
    )


def prop_float(node_id, prop, value):
    return _op(5, struct.pack("<QII", node_id, prop, 3) + struct.pack("<d", value))


def prop_length(node_id, prop, points):
    return _op(
        5,
        struct.pack("<QII", node_id, prop, 7) + struct.pack("<If", 1, points),
    )


def prop_insets(node_id, prop, left, top, right, bottom):
    return _op(
        5,
        struct.pack("<QII", node_id, prop, 8) + struct.pack("<4f", left, top, right, bottom),
    )


def build_initial_ui():
    return b"".join([
        create(COL, KIND_COLUMN),
        create(LABEL, KIND_TEXT),
        create(BUTTON, KIND_BUTTON),
        create(INPUT, KIND_TEXT_INPUT),
        set_root_child(COL),
        set_children(COL, [LABEL, BUTTON, INPUT]),
        prop_insets(COL, 0x0103, 24, 24, 24, 24),
        prop_float(COL, 0x0102, 14.0),
        prop_length(LABEL, 0x0101, 36),
        prop_text(LABEL, "Hello from embedded Python"),
        prop_float(LABEL, 0x0301, 20.0),
        prop_text(BUTTON, "Click me"),
        set_event_mask(BUTTON, 1),
        prop_text(INPUT, "type here"),
        set_event_mask(INPUT, 2 | 4),
    ])


def post_tx(lib, host, tx):
    lib.pn_host_post_apply(host, tx, len(tx))


def make_theme(lib):
    theme = PnUiTheme()
    lib.pn_ui_get_default_theme(ctypes.byref(theme))
    theme.window_background = PnUiColor(0.11, 0.13, 0.19, 1.0)
    theme.surface_background = PnUiColor(0.16, 0.19, 0.27, 1.0)
    theme.input_background = PnUiColor(0.09, 0.11, 0.16, 1.0)
    theme.text_primary = PnUiColor(0.93, 0.95, 1.0, 1.0)
    theme.text_secondary = PnUiColor(0.7, 0.76, 0.86, 1.0)
    theme.accent = PnUiColor(0.25, 0.56, 0.95, 1.0)
    return theme


def run(host_addr, stop_addr):
    host = ctypes.c_void_p(host_addr)
    stop = ctypes.c_int32.from_address(stop_addr)
    lib = _load_self()
    lib.pn_host_post_apply.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t]
    lib.pn_host_post_apply.restype = None
    lib.pn_host_take_events.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.POINTER(PnUiEvent)),
    ]
    lib.pn_host_take_events.restype = ctypes.c_size_t
    lib.pn_host_release_events.argtypes = [ctypes.c_void_p, ctypes.POINTER(PnUiEvent)]
    lib.pn_host_release_events.restype = None
    lib.pn_host_post_theme.argtypes = [ctypes.c_void_p, ctypes.POINTER(PnUiTheme)]
    lib.pn_host_post_theme.restype = None
    lib.pn_host_should_quit.argtypes = [ctypes.c_void_p]
    lib.pn_host_should_quit.restype = ctypes.c_int
    lib.pn_ui_get_default_theme.argtypes = [ctypes.POINTER(PnUiTheme)]
    lib.pn_ui_get_default_theme.restype = None

    print("[py-worker] posting initial UI transaction", file=sys.stderr, flush=True)
    post_tx(lib, host, build_initial_ui())

    start = time.monotonic()
    posted_05 = False
    posted_theme = False
    clicks = 0
    print("[py-worker] entering event loop", file=sys.stderr, flush=True)
    while stop.value == 0 and not lib.pn_host_should_quit(host):
        elapsed = time.monotonic() - start
        if not posted_05 and elapsed >= 0.5:
            post_tx(lib, host, prop_text(LABEL, "Label updated by Python worker after 0.5s"))
            posted_05 = True
            print("[py-worker] posted 0.5s label update", file=sys.stderr, flush=True)
        if not posted_theme and elapsed >= 1.0:
            theme = make_theme(lib)
            lib.pn_host_post_theme(host, ctypes.byref(theme))
            posted_theme = True
            print("[py-worker] posted theme switch via pn_host_post_theme", file=sys.stderr, flush=True)

        events_ptr = ctypes.POINTER(PnUiEvent)()
        count = lib.pn_host_take_events(host, ctypes.byref(events_ptr))
        if count:
            try:
                for i in range(count):
                    ev = events_ptr[i]
                    text = ""
                    if ev.value.type == 5 and ev.value.data.string.data and ev.value.data.string.size:
                        text = ctypes.string_at(ev.value.data.string.data, ev.value.data.string.size).decode("utf-8", "replace")
                    print(
                        f"[py-worker] event type={ev.type} node={ev.node} detail={ev.detail} text={text!r}",
                        file=sys.stderr,
                        flush=True,
                    )
                    if ev.type == 1 and ev.node == BUTTON:
                        clicks += 1
                        tx = prop_text(LABEL, f"Button clicked {clicks} time(s)!") + _op(
                            5,
                            struct.pack("<QII4f", BUTTON, 0x0201, 6, 0.2, 0.75, 0.35, 1.0),
                        )
                        post_tx(lib, host, tx)
                        print(f"[py-worker] handled CLICK #{clicks} on button {BUTTON}", file=sys.stderr, flush=True)
            finally:
                lib.pn_host_release_events(host, events_ptr)
        time.sleep(0.015)
    print(f"[py-worker] loop finished (clicks={clicks})", file=sys.stderr, flush=True)


def _load_self():
    # Windows CPython raises TypeError for ctypes.CDLL(None) (even with handle=),
    # so pass the current executable's path label plus its module handle.
    k32 = ctypes.windll.kernel32
    k32.GetModuleHandleW.restype = ctypes.c_void_p
    k32.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]
    k32.GetModuleFileNameW.restype = ctypes.c_uint32
    k32.GetModuleFileNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint32]
    handle = k32.GetModuleHandleW(None)
    buf = ctypes.create_unicode_buffer(1024)
    k32.GetModuleFileNameW(handle, buf, len(buf))
    return ctypes.CDLL(buf.value or "pywing_host_demo.exe", handle=handle)
