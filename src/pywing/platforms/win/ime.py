from __future__ import annotations

import ctypes
from collections.abc import Callable
from typing import Any

from pywing.platforms.win.native import NativeError
from pywing.ui.native import NativeUiError

CFS_POINT = 0x0002
CFS_FORCE_POSITION = 0x0020
CFS_CANDIDATEPOS = 0x0002
GCS_COMPSTR = 0x0008
GCS_RESULTSTR = 0x0800

WM_IME_SETCONTEXT = 0x0281
WM_IME_CHAR = 0x0286
WM_IME_COMPOSITION = 0x010F
WM_IME_STARTCOMPOSITION = 0x010D
WM_IME_ENDCOMPOSITION = 0x010E


class _Point(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _Rect(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class _CompositionForm(ctypes.Structure):
    _fields_ = [
        ("dwStyle", ctypes.c_uint32),
        ("ptCurrentPos", _Point),
        ("rcArea", _Rect),
    ]


class _CandidateForm(ctypes.Structure):
    _fields_ = [
        ("dwIndex", ctypes.c_uint32),
        ("dwStyle", ctypes.c_uint32),
        ("ptCurrentPos", _Point),
        ("rcArea", _Rect),
    ]


_imm32 = ctypes.windll.imm32
_imm32.ImmGetContext.argtypes = [ctypes.c_void_p]
_imm32.ImmGetContext.restype = ctypes.c_void_p
_imm32.ImmSetCompositionWindow.argtypes = [ctypes.c_void_p, ctypes.POINTER(_CompositionForm)]
_imm32.ImmSetCompositionWindow.restype = ctypes.c_int
_imm32.ImmSetCandidateWindow.argtypes = [ctypes.c_void_p, ctypes.POINTER(_CandidateForm)]
_imm32.ImmSetCandidateWindow.restype = ctypes.c_int
_imm32.ImmGetCompositionStringW.argtypes = [
    ctypes.c_void_p,
    ctypes.c_uint32,
    ctypes.c_void_p,
    ctypes.c_uint32,
]
_imm32.ImmGetCompositionStringW.restype = ctypes.c_int32


def _composition_text(himc: int, composition_type: int) -> str:
    length = _imm32.ImmGetCompositionStringW(himc, composition_type, None, 0)
    if length <= 0:
        return ""
    buffer = ctypes.create_string_buffer(length + 4)
    written = _imm32.ImmGetCompositionStringW(
        himc, composition_type, buffer, ctypes.sizeof(buffer)
    )
    if written <= 0:
        return ""
    return buffer.raw[:written].decode("utf-16-le", errors="replace")


def _composition_cursor(himc: int) -> int:
    cursor = _imm32.ImmGetCompositionStringW(himc, 0x0020, None, 0)  # GCS_CURSORPOS
    return max(0, int(cursor) & 0xFFFF)


class WindowsIme:
    def __init__(self, hwnd: int, context: Any, scale: float) -> None:
        self.hwnd = hwnd
        self.context = context
        self.scale = scale
        self.composing = False
        self.last_position: tuple[int, int] | None = None
        self._last_rect: tuple[int, int, int, int] | None = None

    def position(self) -> bool:
        node = self.context.focused_node()
        if not node:
            self.last_position = None
            self._last_rect = None
            return False
        try:
            caret = self.context.caret_rect(node)
        except (NativeError, NativeUiError):
            self.last_position = None
            self._last_rect = None
            return False

        x = max(0, round(caret["x"] * self.scale))
        top = max(0, round(caret["y"] * self.scale))
        bottom = max(0, round((caret["y"] + caret["height"]) * self.scale))
        width = max(1, round(caret["width"] * self.scale))
        rect = (x, top, bottom, width)
        y = bottom + 4
        if rect == self._last_rect and self.last_position == (x, y):
            return True
        himc = _imm32.ImmGetContext(ctypes.c_void_p(self.hwnd))
        if not himc:
            self.last_position = None
            return False
        composition = _CompositionForm(
            dwStyle=CFS_POINT | CFS_FORCE_POSITION,
            ptCurrentPos=_Point(x, top),
            rcArea=_Rect(x, top, x + width, bottom),
        )
        candidate = _CandidateForm(
            dwIndex=0,
            dwStyle=CFS_CANDIDATEPOS,
            ptCurrentPos=_Point(x, y),
            rcArea=_Rect(0, 0, 0, 0),
        )
        _imm32.ImmSetCompositionWindow(himc, ctypes.byref(composition))
        _imm32.ImmSetCandidateWindow(himc, ctypes.byref(candidate))
        self._last_rect = rect
        self.last_position = (x, y)
        return True

    def handle_message(
        self,
        message: int,
        wparam: int,
        lparam: int,
        on_text: Callable[[str], None],
        on_composition: Callable[[str, int], None],
    ) -> bool:
        self._last_rect = None
        if message == WM_IME_COMPOSITION:
            himc = _imm32.ImmGetContext(ctypes.c_void_p(self.hwnd))
            if lparam & GCS_RESULTSTR:
                text = _composition_text(int(himc), GCS_RESULTSTR) if himc else ""
                on_composition("", 0)
                if text:
                    on_text(text)
            else:
                composition = _composition_text(int(himc), GCS_COMPSTR) if himc else ""
                cursor = _composition_cursor(int(himc)) if himc else 0
                on_composition(composition, cursor)
            self.position()
            return True
        if message == WM_IME_CHAR:
            if wparam:
                try:
                    on_text(chr(int(wparam)))
                except ValueError:
                    pass
            on_composition("", 0)
            self.position()
            return True
        if message == WM_IME_ENDCOMPOSITION:
            self.composing = False
            on_composition("", 0)
            self.position()
            return False
        if message in (WM_IME_SETCONTEXT, WM_IME_STARTCOMPOSITION):
            if message == WM_IME_STARTCOMPOSITION:
                self.composing = True
            self.position()
        return False
