from __future__ import annotations

import sys

import pytest

from pywing.window import colorref, parse_hex_color


def test_parse_hex_color() -> None:
    assert parse_hex_color("#1e1e1e") == (30, 30, 30)
    assert parse_hex_color("#fff") == (255, 255, 255)
    assert parse_hex_color("1E2E3E") == (30, 46, 62)


@pytest.mark.parametrize("value", ["", "#12", "red", "#12345g", None])
def test_parse_hex_color_rejects_bad_input(value) -> None:
    with pytest.raises((ValueError, AttributeError)):
        parse_hex_color(value)  # type: ignore[arg-type]


def test_colorref_byte_order() -> None:
    # COLORREF is 0x00bbggrr, not 0x00rrggbb.
    assert colorref((0x11, 0x22, 0x33)) == 0x00332211
    assert colorref((255, 255, 255)) == 0x00FFFFFF


@pytest.mark.skipif(sys.platform != "win32", reason="uses system colors")
def test_splash_colors_contrast() -> None:
    from pywing.platforms.win.splash_renderer import splash_colors

    dark_bg, dark_fg = splash_colors((30, 30, 30))
    assert dark_fg == 0x00FFFFFF  # light text on a dark splash
    light_bg, light_fg = splash_colors((255, 255, 255))
    assert light_fg != 0x00FFFFFF
    assert dark_bg != light_bg

    default_bg, default_fg = splash_colors(None)
    assert isinstance(default_bg, int) and isinstance(default_fg, int)


def test_splash_options_defaults() -> None:
    from pywing import SplashOptions

    options = SplashOptions()
    assert options.subtitle == "Loading…"
    assert options.image_path is None
    assert options.animation_path is None
    assert options.frame_interval_ms == 83  # 12 fps


def test_splash_options_paths_and_fps() -> None:
    from pywing import SplashOptions

    options = SplashOptions(image="a.png", animation="b.gif", animation_fps=30)
    assert options.image_path is not None
    assert options.animation_path is not None
    assert options.frame_interval_ms == 33
    # A nonsensical fps falls back instead of dividing by zero.
    assert SplashOptions(animation_fps=0).frame_interval_ms == 83


def test_app_splash_normalization() -> None:
    from pywing import App, SplashOptions

    assert isinstance(App().splash, SplashOptions)
    assert App(splash=False).splash is None
    assert App(splash=None).splash is None

    custom = SplashOptions(text="custom")
    assert App(splash=custom).splash is custom
    assert App(background="#1e1e1e").background_rgb == (30, 30, 30)
    assert App().background_rgb is None

