"""Stateful native splash: text, a static logo, or a GIF animation.

Rendering is GDI/GDI+ only, because no HTML renderer exists yet at this point
of startup. Painting is double-buffered so animation does not flicker.
"""

from __future__ import annotations

import ctypes
import logging

import win32con
import win32gui

from pywing.platforms.win import gdiplus
from pywing.splash import SplashOptions
from pywing.window import colorref

logger = logging.getLogger("pywing.splash")

_gdi32 = ctypes.windll.gdi32
# pywin32 does not expose CreateFont; call GDI directly.
_gdi32.CreateFontW.argtypes = [ctypes.c_int] * 13 + [ctypes.c_wchar_p]
_gdi32.CreateFontW.restype = ctypes.c_void_p

_user32 = ctypes.windll.user32
# SetTimer/KillTimer are not exposed by pywin32 either.
_user32.SetTimer.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint, ctypes.c_void_p]
_user32.SetTimer.restype = ctypes.c_size_t
_user32.KillTimer.argtypes = [ctypes.c_void_p, ctypes.c_size_t]


def start_animation_timer(hwnd: int, timer_id: int, interval_ms: int) -> None:
    _user32.SetTimer(hwnd, timer_id, interval_ms, None)


def stop_animation_timer(hwnd: int, timer_id: int) -> None:
    _user32.KillTimer(hwnd, timer_id)


def splash_colors(rgb: tuple[int, int, int] | None) -> tuple[int, int]:
    """(background, foreground) COLORREFs, defaulting to system window colors."""
    if rgb is None:
        return (
            win32gui.GetSysColor(win32con.COLOR_WINDOW),
            win32gui.GetSysColor(win32con.COLOR_GRAYTEXT),
        )
    r, g, b = rgb
    dark_background = (0.299 * r + 0.587 * g + 0.114 * b) < 128
    return colorref(rgb), 0x00FFFFFF if dark_background else 0x00333333


def _create_font(height: int, weight: int) -> int:
    return _gdi32.CreateFontW(
        height, 0, 0, 0, weight, 0, 0, 0,
        0,  # DEFAULT_CHARSET
        0,  # OUT_DEFAULT_PRECIS
        0,  # CLIP_DEFAULT_PRECIS
        0,  # DEFAULT_QUALITY
        0,  # DEFAULT_PITCH | FF_DONTCARE
        "Segoe UI",
    )


_TEXT_FLAGS = (
    win32con.DT_CENTER
    | win32con.DT_VCENTER
    | win32con.DT_SINGLELINE
    | win32con.DT_END_ELLIPSIS
)


class SplashRenderer:
    """Per-window splash state; owns GDI+ images and fonts."""

    def __init__(
        self,
        options: SplashOptions,
        title: str,
        *,
        background: int,
        foreground: int,
    ) -> None:
        self.options = options
        self.title = options.text if options.text is not None else title
        self.background = background
        self.foreground = foreground
        self.frame = 0
        self.image: gdiplus.Image | None = None
        self.animation: gdiplus.Image | None = None
        self._title_font = _create_font(-34, win32con.FW_SEMIBOLD)
        self._subtitle_font = _create_font(-18, win32con.FW_NORMAL)
        self.image = self._load(options.image_path)
        self.animation = self._load(options.animation_path)

    @staticmethod
    def _load(path) -> gdiplus.Image | None:
        if path is None:
            return None
        try:
            return gdiplus.Image(path)
        except Exception:  # noqa: BLE001 — a bad asset must not block startup
            logger.warning("splash image could not be loaded: %s", path, exc_info=True)
            return None

    @property
    def animated(self) -> bool:
        return self.animation is not None and self.animation.frame_count > 1

    def advance(self) -> None:
        if self.animated and self.animation is not None:
            self.frame = (self.frame + 1) % self.animation.frame_count
            self.animation.select_frame(self.frame)

    def dispose(self) -> None:
        for image in (self.image, self.animation):
            if image is not None:
                image.dispose()
        self.image = self.animation = None
        for font in (self._title_font, self._subtitle_font):
            if font:
                win32gui.DeleteObject(font)
        self._title_font = self._subtitle_font = 0

    def paint(self, hwnd: int) -> None:
        hdc, ps = win32gui.BeginPaint(hwnd)
        try:
            rect = win32gui.GetClientRect(hwnd)
            width, height = rect[2] - rect[0], rect[3] - rect[1]
            if width <= 0 or height <= 0:
                return
            mem_dc = win32gui.CreateCompatibleDC(hdc)
            bitmap = win32gui.CreateCompatibleBitmap(hdc, width, height)
            previous = win32gui.SelectObject(mem_dc, bitmap)
            try:
                self._draw(mem_dc, width, height)
                win32gui.BitBlt(hdc, 0, 0, width, height, mem_dc, 0, 0, win32con.SRCCOPY)
            finally:
                win32gui.SelectObject(mem_dc, previous)
                win32gui.DeleteObject(bitmap)
                win32gui.DeleteDC(mem_dc)
        finally:
            win32gui.EndPaint(hwnd, ps)

    def _draw(self, dc: int, width: int, height: int) -> None:
        brush = win32gui.CreateSolidBrush(self.background)
        win32gui.FillRect(dc, (0, 0, width, height), brush)
        win32gui.DeleteObject(brush)

        image = self.animation or self.image
        draw_w = draw_h = 0
        if image is not None and image.width and image.height:
            scale = min(1.0, (width * 0.5) / image.width, (height * 0.35) / image.height)
            draw_w = max(1, int(image.width * scale))
            draw_h = max(1, int(image.height * scale))

        title_h = 52 if self.title else 0
        subtitle_h = 32 if self.options.subtitle else 0
        gap = 24 if draw_h and (title_h or subtitle_h) else 0
        total = draw_h + gap + title_h + subtitle_h
        y = max(0, (height - total) // 2)

        if image is not None and draw_h:
            image.draw(dc, (width - draw_w) // 2, y, draw_w, draw_h)
            y += draw_h + gap

        win32gui.SetBkMode(dc, win32con.TRANSPARENT)
        win32gui.SetTextColor(dc, self.foreground)

        if title_h:
            previous = win32gui.SelectObject(dc, self._title_font)
            win32gui.DrawText(dc, self.title, -1, (0, y, width, y + title_h), _TEXT_FLAGS)
            win32gui.SelectObject(dc, previous)
            y += title_h

        if subtitle_h:
            previous = win32gui.SelectObject(dc, self._subtitle_font)
            win32gui.DrawText(
                dc, self.options.subtitle, -1, (0, y, width, y + subtitle_h), _TEXT_FLAGS
            )
            win32gui.SelectObject(dc, previous)
