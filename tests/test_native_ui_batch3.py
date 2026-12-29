from __future__ import annotations

from pathlib import Path

import pytest
from native_ui_support import NATIVE_UI_AVAILABLE, native_window_context

from pywing import (
    Button,
    Column,
    Icon,
    NativeView,
    Scroll,
    Signal,
    Text,
    TextInput,
    Theme,
)
from pywing.ui import protocol as p
from pywing.ui.builder import UiBuilder
from pywing.ui.native import POINTER_DOWN, POINTER_UP, NativeUiContext

pytestmark = pytest.mark.skipif(
    not NATIVE_UI_AVAILABLE,
    reason="batch3 native UI tests require native library",
)


def _node_id(builder: UiBuilder, element: object) -> int:
    return next(node for node, item in builder._elements.items() if item is element)


def _drain(context: NativeUiContext, builder: UiBuilder) -> None:
    while (event := context.next_event()) is not None:
        builder.dispatch(event)


def _click(context: NativeUiContext, x: float, y: float) -> None:
    context.pointer(POINTER_DOWN, x, y, 1)
    context.pointer(POINTER_UP, x, y, 1)


def test_wrapped_text_grows_height() -> None:
    long_text = "alpha beta gamma delta " * 8
    wrapped = Text(long_text, width=120, wrap=True, line_height=20, align="left")
    single = Text(long_text, width=120, wrap=False)
    with native_window_context(400, 360) as (context, _window):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(NativeView(lambda: Column(wrapped, single, gap=8)))
            context.frame()
            wb = context.node_bounds(_node_id(builder, wrapped))
            sb = context.node_bounds(_node_id(builder, single))
            assert wb["width"] == pytest.approx(120, abs=1)
            assert wb["height"] > 80
            assert sb["height"] < 30
        finally:
            builder.close()


def test_text_ellipsis_icon_and_border_render_cleanly(tmp_path: Path) -> None:
    view = NativeView(
        lambda: Column(
            Text("short label", width=90, ellipsis=True),
            Text(
                "this is a very long label that will be truncated with an ellipsis",
                width=110,
                ellipsis=True,
            ),
            Icon("check", size=20, color="#16a34a"),
            Icon("chevron-down", size=20),
            Icon("circle", size=14, color="#2563eb"),
            Button("Bordered", border_color="#dc2626", border_width=3, width=160, height=44),
            gap=10,
            padding=12,
        )
    )
    with native_window_context(320, 300) as (context, _window):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(view)
            context.frame()
            target = tmp_path / "primitives.png"
            context.capture_png(str(target))
            assert target.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
            assert len(target.read_bytes()) > 1000
        finally:
            builder.close()


def test_overlay_escapes_scroll_clip_and_receives_click_above_underlying() -> None:
    under_clicks: list[str] = []
    over_clicks: list[str] = []
    overlay = Column(
        Button("Over", width=110, height=40, on_click=lambda: over_clicks.append("over")),
        overlay=True,
        x=10,
        y=50,
        width=120,
        height=60,
        background="#fef08a",
        on_click=lambda: over_clicks.append("container"),
    )
    view = NativeView(
        lambda: Column(
            Scroll(
                Column(
                    Button(
                        "Under",
                        width=200,
                        height=300,
                        on_click=lambda: under_clicks.append("under"),
                    ),
                    overlay,
                ),
                width=220,
                height=80,
            )
        )
    )
    with native_window_context(300, 220) as (context, _window):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(view)
            context.frame()

            # Overlay spans y=50..110: overlaps Scroll viewport (0..80) and extends beyond it.
            _click(context, 30, 65)
            context.frame()
            _drain(context, builder)
            assert over_clicks == ["over"]
            assert under_clicks == []

            _click(context, 30, 95)
            context.frame()
            _drain(context, builder)
            assert over_clicks == ["over", "container"]
            assert under_clicks == []
        finally:
            builder.close()


def test_overlay_child_button_receives_click_over_sibling_button() -> None:
    under_clicks: list[str] = []
    over_clicks: list[str] = []
    overlay = Button(
        "Over",
        width=80,
        height=40,
        on_click=lambda: over_clicks.append("over"),
        overlay=True,
        x=20,
        y=20,
    )
    view = NativeView(
        lambda: Column(
            Button(
                "Under",
                width=200,
                height=80,
                on_click=lambda: under_clicks.append("under"),
            ),
            overlay,
        )
    )
    with native_window_context(300, 160) as (context, _window):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(view)
            context.frame()
            _click(context, 30, 30)
            context.frame()
            _drain(context, builder)
            assert over_clicks == ["over"]
            assert under_clicks == []
        finally:
            builder.close()


def test_dark_theme_changes_rendered_pixels(tmp_path: Path) -> None:
    def build(theme: Theme, name: str) -> bytes:
        view = NativeView(
            lambda: Column(
                Text("Theme check"),
                TextInput(Signal("abc"), width=180),
                gap=10,
                padding=16,
            ),
            theme=theme,
        )
        with native_window_context(300, 160) as (context, _window):
            builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
            try:
                builder.attach(view)
                context.frame()
                out = tmp_path / f"{name}.png"
                context.capture_png(str(out))
                return out.read_bytes()
            finally:
                builder.close()

    assert build(Theme.light(), "light") != build(Theme.dark(), "dark")


def test_text_input_pointer_hit_test_uses_layout_positions() -> None:
    value = Signal("abcdefghij")
    editor = TextInput(value, width=240, height=40, font_size=16)
    with native_window_context(320, 100) as (context, _window):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(NativeView(lambda: editor))
            context.frame()
            box = context.node_bounds(_node_id(builder, editor))

            _click(context, box["x"] + box["width"] - 30, box["y"] + 20)
            context.text("Z")
            _drain(context, builder)
            assert value.value.endswith("Z") or value.value.endswith("jZ")
            assert value.value not in ("Zabcdefghij", "Z")
            assert len(value.value) == 11
        finally:
            builder.close()


def test_text_and_input_default_colors_omit_override_and_scroll_mask() -> None:
    assert p.PROP_COLOR not in Text("default color").properties
    assert p.PROP_COLOR not in Icon("check").properties
    editor = TextInput(Signal("x"))
    assert p.PROP_COLOR not in editor.properties
    assert p.PROP_BACKGROUND not in editor.properties

    sy = Signal(0.0)
    s_only = Scroll(Text("x"), scroll_y=sy)
    assert s_only.event_mask & p.EVENT_SCROLL


def test_reactive_native_view_theme_subscription(monkeypatch: pytest.MonkeyPatch) -> None:
    from pywing.ui.builder import UiBuilder

    class ThemeFakeNative:
        def __init__(self) -> None:
            self.themes = []

        def set_theme(self, theme) -> None:
            self.themes.append(theme)

        def apply(self, data: bytes) -> None:
            pass

    fake = ThemeFakeNative()
    theme_signal = Signal(Theme.light())
    builder = UiBuilder(fake, post=lambda fn: fn(), changed=lambda: None)
    builder.attach(NativeView(lambda: Column(Text("hi")), theme=theme_signal))
    assert fake.themes == [theme_signal.value]

    dark = Theme.dark()
    theme_signal.set(dark)
    assert fake.themes[-1] is dark

    builder.close()
    count = len(fake.themes)
    theme_signal.set(Theme.light())
    assert len(fake.themes) == count


def test_showcase_example_builds_and_mounts() -> None:
    import importlib.util

    from pywing.ui.builder import UiBuilder

    spec = importlib.util.spec_from_file_location(
        "showcase_main", "examples/native-showcase/src-pywing/main.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    class FakeNative:
        def __init__(self) -> None:
            self.batches = []
            self.themes = []

        def apply(self, data: bytes) -> None:
            self.batches.append(data)

        def set_theme(self, theme) -> None:
            self.themes.append(theme)

    fake = FakeNative()
    builder = UiBuilder(fake, post=lambda fn: fn(), changed=lambda: None)
    builder.attach(NativeView(module.showcase_view))
    initial = len(fake.batches)
    module.menu_open.set(True)
    module.modal_open.set(True)
    assert len(fake.batches) >= initial + 2
    builder.close()
