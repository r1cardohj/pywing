from __future__ import annotations

from types import SimpleNamespace

import pytest
from native_ui_support import NATIVE_UI_AVAILABLE, native_window_context

from pywing import Button, Column, NativeView, Show, Signal, Text, TextInput
from pywing.ui import protocol as p
from pywing.ui.builder import UiBuilder
from pywing.ui.native import FEEDBACK_NEEDS_FRAME
from pywing.ui.protocol import Transaction

PN_FRAME_PRESENTED = 1 << 0


class RecordingNative:
    def __init__(self, change_flags: int | None = None) -> None:
        self.change_flags = change_flags
        self.batches: list[bytes] = []

    def apply(self, operations: bytes):
        self.batches.append(operations)
        if self.change_flags is None:
            return None
        return SimpleNamespace(change_flags=self.change_flags)


def test_builder_invalidates_window_only_when_native_needs_frame() -> None:
    value = Signal("a")
    native = RecordingNative(change_flags=0)
    invalidated: list[bool] = []
    builder = UiBuilder(
        native, post=lambda fn: fn(), changed=lambda: invalidated.append(True)
    )
    builder.attach(NativeView(lambda: Text(value)))

    initial_invalidations = len(invalidated)
    value.set("b")
    assert native.batches  # property transaction was sent
    assert len(invalidated) == initial_invalidations

    native.change_flags = FEEDBACK_NEEDS_FRAME
    value.set("c")
    assert len(invalidated) == initial_invalidations + 1

    native.change_flags = None  # legacy / fake contexts without result metadata
    value.set("d")
    assert len(invalidated) == initial_invalidations + 2


def test_show_same_truthiness_does_not_rebuild_subtree() -> None:
    flag = Signal(1)
    builds: list[str] = []

    def make_label() -> Text:
        builds.append("built")
        return Text("hello")

    native = RecordingNative()
    invalidated: list[bool] = []
    builder = UiBuilder(
        native, post=lambda fn: fn(), changed=lambda: invalidated.append(True)
    )
    show = Show(flag, make_label, Text("off"))
    builder.attach(NativeView(lambda: Column(show)))
    assert len(builds) == 1
    child_before = builder._child_nodes[show_node(builder)][0]
    batches_before = len(native.batches)
    invalidations_before = len(invalidated)

    flag.set(2)  # truthy -> truthy: branch is unchanged
    assert builds == ["built"]
    assert builder._child_nodes[show_node(builder)][0] == child_before
    assert len(native.batches) == batches_before
    assert len(invalidated) == invalidations_before

    flag.set(0)  # actual branch switch rebuilds once
    assert len(builds) == 1  # false branch is static Text("off"), not make_label
    assert len(native.batches) == batches_before + 1
    flag.set(3)  # back to truthy branch -> builds when_true again
    assert len(builds) == 2


def show_node(builder: UiBuilder) -> int:
    from pywing.ui.structure import Show as ShowElement

    return next(
        node for node, el in builder._elements.items() if isinstance(el, ShowElement)
    )


@pytest.mark.skipif(
    not NATIVE_UI_AVAILABLE, reason="requires native UI library"
)
def test_native_engine_noop_and_idle_frames() -> None:
    with native_window_context(320, 200) as (context, _window):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        view = NativeView(
            lambda: Column(
                Text("hello", color="#111111"),
                Button("Click"),
                TextInput("abc"),
                width="fill",
                height="fill",
            )
        )
        builder.attach(view)
        context.frame()

        # Idle frame without any dirty state presents nothing.
        idle = context.frame()
        assert not (idle.flags & PN_FRAME_PRESENTED)

        # Setting identical property value again requests no frame.
        text_node = next(
            node for node, el in builder._elements.items() if isinstance(el, Text)
        )
        el = builder._elements[text_node]
        color_prop = el.properties.get(p.PROP_COLOR)
        if color_prop is not None:
            tx = Transaction()
            tx.set_property(text_node, p.PROP_COLOR, color_prop)
            res = context.apply(tx.finish())
            assert not (res.change_flags & FEEDBACK_NEEDS_FRAME)
            assert not (context.frame().flags & PN_FRAME_PRESENTED)

        # event_mask change alone does not dirty paint/layout.
        btn_node = next(
            node for node, el in builder._elements.items() if isinstance(el, Button)
        )
        tx = Transaction()
        tx.set_event_mask(btn_node, 1 | 64)
        res = context.apply(tx.finish())
        assert not (res.change_flags & FEEDBACK_NEEDS_FRAME)
        assert not (context.frame().flags & PN_FRAME_PRESENTED)


def _partial_test_view(menu_open: Signal, modal_open: Signal, bg: Signal) -> NativeView:
    return NativeView(
        lambda: Column(
            Button("UNDER", width=200, height=40, background=bg),
            Column(
                Button("Alpha", width=200, height=36),
                Button("Beta", width=200, height=36),
                visible=menu_open,
                overlay=True,
                x=100,
                y=100,
                width=220,
                height=100,
                background="#0f172a",
                border_color="#3b82f6",
                border_width=2,
                radius=8,
            ),
            Column(
                Column(
                    Text("MODAL TITLE", font_size=20),
                    Button(
                        "CLOSE",
                        width=120,
                        height=36,
                        on_click=lambda: modal_open.set(False),
                    ),
                    padding=20,
                    width=300,
                    background="#1e293b",
                    radius=10,
                ),
                visible=modal_open,
                overlay=True,
                x=0,
                y=0,
                width="fill",
                height="fill",
                background="#0f172a99",
                align="center",
                justify="center",
            ),
            width="fill",
            height="fill",
        )
    )


def _fresh_render(menu_open: bool, modal_open: bool, bg: str, path) -> bytes:
    m_sig, d_sig, bg_sig = Signal(menu_open), Signal(modal_open), Signal(bg)
    with native_window_context(800, 600) as (ctx, _win):
        builder = UiBuilder(ctx, post=lambda fn: fn(), changed=lambda: None)
        builder.attach(_partial_test_view(m_sig, d_sig, bg_sig))
        ctx.frame()
        ctx.capture_png(str(path))
    return path.read_bytes()


@pytest.mark.skipif(
    not NATIVE_UI_AVAILABLE, reason="requires native UI library"
)
def test_partial_repaint_matches_full_render_pixels(tmp_path) -> None:
    menu_open = Signal(True)
    modal_open = Signal(False)
    bg = Signal("#2563eb")

    with native_window_context(800, 600) as (context, _win):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        builder.attach(_partial_test_view(menu_open, modal_open, bg))
        context.frame()

        menu_open.set(False)
        context.frame()
        out = tmp_path / "menu_closed.png"
        context.capture_png(str(out))
        assert out.read_bytes() == _fresh_render(
            False, False, "#2563eb", tmp_path / "ref1.png"
        )

        modal_open.set(True)
        context.frame()
        modal_open.set(False)
        context.frame()
        out = tmp_path / "modal_closed.png"
        context.capture_png(str(out))
        assert out.read_bytes() == _fresh_render(
            False, False, "#2563eb", tmp_path / "ref2.png"
        )

        bg.set("#dc2626")
        context.frame()
        out = tmp_path / "recolored.png"
        context.capture_png(str(out))
        assert out.read_bytes() == _fresh_render(
            False, False, "#dc2626", tmp_path / "ref3.png"
        )

        menu_open.set(True)
        context.frame()
        out = tmp_path / "menu_open.png"
        context.capture_png(str(out))
        assert out.read_bytes() == _fresh_render(
            True, False, "#dc2626", tmp_path / "ref4.png"
        )
