"""Minimal GDI+ bindings used by the native splash (PNG/GIF decoding).

Only what the splash needs: startup/shutdown, image loading, size, GIF frame
selection and drawing onto an HDC. No third-party imaging dependency.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from pathlib import Path

_gdip = ctypes.windll.gdiplus


class _StartupInput(ctypes.Structure):
    _fields_ = [
        ("version", wintypes.DWORD),
        ("debug_callback", ctypes.c_void_p),
        ("suppress_background_thread", wintypes.BOOL),
        ("suppress_external_codecs", wintypes.BOOL),
    ]


class _Guid(ctypes.Structure):
    _fields_ = [
        ("data1", wintypes.DWORD),
        ("data2", wintypes.WORD),
        ("data3", wintypes.WORD),
        ("data4", ctypes.c_ubyte * 8),
    ]


# GDI+ FrameDimensionTime, the dimension that indexes GIF frames.
FRAME_TIME = _Guid(
    0x6AEDBD6D,
    0x3FB5,
    0x418A,
    (ctypes.c_ubyte * 8)(0x83, 0xA6, 0x7F, 0x45, 0x22, 0x9D, 0xC8, 0x72),
)

_PTR = ctypes.POINTER
_U32 = wintypes.UINT
_HANDLE = ctypes.c_void_p

_gdip.GdiplusStartup.argtypes = [_PTR(ctypes.c_ulong), _PTR(_StartupInput), ctypes.c_void_p]
_gdip.GdiplusShutdown.argtypes = [ctypes.c_ulong]
_gdip.GdipLoadImageFromFile.argtypes = [wintypes.LPCWSTR, _PTR(_HANDLE)]
_gdip.GdipDisposeImage.argtypes = [_HANDLE]
_gdip.GdipGetImageWidth.argtypes = [_HANDLE, _PTR(_U32)]
_gdip.GdipGetImageHeight.argtypes = [_HANDLE, _PTR(_U32)]
_gdip.GdipImageGetFrameCount.argtypes = [_HANDLE, _PTR(_Guid), _PTR(_U32)]
_gdip.GdipImageSelectActiveFrame.argtypes = [_HANDLE, _PTR(_Guid), _U32]
_gdip.GdipCreateFromHDC.argtypes = [_HANDLE, _PTR(_HANDLE)]
_gdip.GdipDeleteGraphics.argtypes = [_HANDLE]
_gdip.GdipDrawImageRect.argtypes = [
    _HANDLE,
    _HANDLE,
    ctypes.c_float,
    ctypes.c_float,
    ctypes.c_float,
    ctypes.c_float,
]


class GdiplusError(RuntimeError):
    pass


def startup() -> int:
    """Initialize GDI+ once per process; returns the token for shutdown()."""
    token = ctypes.c_ulong()
    inputs = _StartupInput(version=1)
    status = _gdip.GdiplusStartup(ctypes.byref(token), ctypes.byref(inputs), None)
    if status != 0:
        raise GdiplusError(f"GdiplusStartup failed with status {status}")
    return token.value


def shutdown(token: int) -> None:
    if token:
        _gdip.GdiplusShutdown(token)


class Image:
    """A loaded image; GIFs expose ``frame_count`` for animation."""

    def __init__(self, path: str | Path) -> None:
        self.handle = _HANDLE()
        status = _gdip.GdipLoadImageFromFile(str(path), ctypes.byref(self.handle))
        if status != 0 or not self.handle:
            raise GdiplusError(f"cannot load image {path} (GDI+ status {status})")
        self.width = self._dimension(_gdip.GdipGetImageWidth)
        self.height = self._dimension(_gdip.GdipGetImageHeight)
        self.frame_count = self._frame_count()

    def _dimension(self, getter) -> int:
        value = _U32()
        if getter(self.handle, ctypes.byref(value)) != 0:
            raise GdiplusError("cannot read image dimensions")
        return value.value

    def _frame_count(self) -> int:
        count = _U32()
        status = _gdip.GdipImageGetFrameCount(
            self.handle, ctypes.byref(FRAME_TIME), ctypes.byref(count)
        )
        return count.value if status == 0 and count.value > 0 else 1

    def select_frame(self, index: int) -> None:
        if self.frame_count > 1:
            _gdip.GdipImageSelectActiveFrame(
                self.handle, ctypes.byref(FRAME_TIME), index % self.frame_count
            )

    def draw(self, hdc: int, x: int, y: int, width: int, height: int) -> None:
        graphics = _HANDLE()
        if _gdip.GdipCreateFromHDC(hdc, ctypes.byref(graphics)) != 0:
            return
        try:
            _gdip.GdipDrawImageRect(
                graphics,
                self.handle,
                float(x),
                float(y),
                float(width),
                float(height),
            )
        finally:
            _gdip.GdipDeleteGraphics(graphics)

    def dispose(self) -> None:
        if self.handle:
            _gdip.GdipDisposeImage(self.handle)
            self.handle = _HANDLE()
