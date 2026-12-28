from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any, cast

import pywing.ui.protocol as p
from pywing.ui.signal import Binding, Signal, as_binding

_ALIGN = {
    "start": p.ALIGN_START,
    "center": p.ALIGN_CENTER,
    "end": p.ALIGN_END,
    "stretch": p.ALIGN_STRETCH,
}
_JUSTIFY = {
    "start": p.ALIGN_START,
    "center": p.ALIGN_CENTER,
    "end": p.ALIGN_END,
    "space-between": p.SPACE_BETWEEN,
    "space-around": p.SPACE_AROUND,
    "space-evenly": p.SPACE_EVENLY,
}
_DIRECTION = {
    "column": p.DIRECTION_COLUMN,
    "row": p.DIRECTION_ROW,
    "column-reverse": p.DIRECTION_COLUMN_REVERSE,
    "row-reverse": p.DIRECTION_ROW_REVERSE,
}
_WRAP = {
    "nowrap": p.WRAP_NOWRAP,
    "wrap": p.WRAP_WRAP,
    "wrap-reverse": p.WRAP_WRAP_REVERSE,
}


class Element:
    kind: p.NodeKind
    children: tuple[Element, ...] = ()

    def __init__(self) -> None:
        self.properties: dict[int, Any] = {}
        self.bindings: dict[int, Binding[Any]] = {}
        self.handlers: dict[str, Callable[..., Any]] = {}

    def _property(self, prop: int, value: Any) -> None:
        binding = as_binding(value)
        if binding is not None:
            self.bindings[prop] = binding
            self.properties[prop] = binding.value
        else:
            self.properties[prop] = value

    @property
    def event_mask(self) -> int:
        mask = 0
        if "click" in self.handlers:
            mask |= p.EVENT_CLICK
        if "change" in self.handlers or getattr(self, "value_signal", None) is not None:
            mask |= p.EVENT_CHANGE
        if "submit" in self.handlers:
            mask |= p.EVENT_SUBMIT
        if "focus" in self.handlers or "blur" in self.handlers:
            mask |= p.EVENT_FOCUS_CHANGED
        if "key" in self.handlers:
            mask |= p.EVENT_KEY
        return mask


class Column(Element):
    kind = p.NodeKind.COLUMN

    def __init__(
        self,
        *children: Element | Iterable[Element],
        gap: float = 0,
        padding: float | tuple[float, ...] | p.Insets = 0,
        width: float | str | p.Length | None = None,
        height: float | str | p.Length | None = None,
        align: str = "stretch",
        justify: str = "start",
        background: str | p.Color | None = None,
        direction: str = "column",
        min_width: float | str | p.Length | None = None,
        min_height: float | str | p.Length | None = None,
        max_width: float | str | p.Length | None = None,
        max_height: float | str | p.Length | None = None,
        margin: float | tuple[float, ...] | p.Insets = 0,
        flex_grow: float | None = None,
        flex_shrink: float = 1,
        flex_basis: float | str | p.Length | None = None,
        align_self: str = "auto",
        wrap: bool | str = False,
        align_content: str = "stretch",
    ) -> None:
        super().__init__()
        if len(children) == 1 and not isinstance(children[0], Element):
            self.children = tuple(children[0])
        else:
            self.children = tuple(cast(Element, child) for child in children)
        if align not in _ALIGN:
            raise ValueError("align must be start, center, end or stretch")
        if justify not in _JUSTIFY:
            raise ValueError("unsupported justify value")
        if direction not in _DIRECTION:
            raise ValueError("unsupported direction value")
        align_self_values = {**_ALIGN, "auto": p.ALIGN_AUTO}
        if align_self not in align_self_values:
            raise ValueError("unsupported align_self value")
        wrap_value = int(wrap) if isinstance(wrap, bool) else _WRAP.get(wrap)
        if wrap_value is None:
            raise ValueError("wrap must be bool, nowrap, wrap or wrap-reverse")
        align_content_values = {**_JUSTIFY, "stretch": p.ALIGN_CONTENT_STRETCH}
        if align_content not in align_content_values:
            raise ValueError("unsupported align_content value")

        self._property(p.PROP_WIDTH, p.length(width))
        self._property(p.PROP_HEIGHT, p.length(height))
        self._property(p.PROP_MIN_WIDTH, p.length(min_width))
        self._property(p.PROP_MIN_HEIGHT, p.length(min_height))
        self._property(p.PROP_MAX_WIDTH, p.length(max_width))
        self._property(p.PROP_MAX_HEIGHT, p.length(max_height))
        self._property(p.PROP_MARGIN, p.insets(margin))
        self._property(p.PROP_GAP, float(gap))
        self._property(p.PROP_PADDING, p.insets(padding))
        self._property(p.PROP_ALIGN, _ALIGN[align])
        self._property(p.PROP_ALIGN_SELF, align_self_values[align_self])
        self._property(p.PROP_JUSTIFY, _JUSTIFY[justify])
        self._property(p.PROP_ALIGN_CONTENT, align_content_values[align_content])
        self._property(p.PROP_DIRECTION, _DIRECTION[direction])
        if flex_grow is not None:
            self._property(p.PROP_FLEX_GROW, float(flex_grow))
        self._property(p.PROP_FLEX_SHRINK, float(flex_shrink))
        self._property(p.PROP_FLEX_BASIS, p.length(flex_basis))
        self._property(p.PROP_WRAP, wrap_value)
        if background is not None:
            self._property(p.PROP_BACKGROUND, p.color(background))


class Row(Column):
    def __init__(self, *children: Element | Iterable[Element], **kwargs: Any) -> None:
        kwargs["direction"] = "row"
        super().__init__(*children, **kwargs)


def _set_item_constraints(
    element: Element,
    *,
    margin: float | tuple[float, ...] | p.Insets = 0,
    min_width: float | str | p.Length | None = None,
    min_height: float | str | p.Length | None = None,
    max_width: float | str | p.Length | None = None,
    max_height: float | str | p.Length | None = None,
    flex_grow: float | None = None,
    flex_shrink: float = 1,
    flex_basis: float | str | p.Length | None = None,
    align_self: str = "auto",
) -> None:
    align_values = {**_ALIGN, "auto": p.ALIGN_AUTO}
    if align_self not in align_values:
        raise ValueError("unsupported align_self value")
    element._property(p.PROP_MARGIN, p.insets(margin))
    element._property(p.PROP_MIN_WIDTH, p.length(min_width))
    element._property(p.PROP_MIN_HEIGHT, p.length(min_height))
    element._property(p.PROP_MAX_WIDTH, p.length(max_width))
    element._property(p.PROP_MAX_HEIGHT, p.length(max_height))
    if flex_grow is not None:
        element._property(p.PROP_FLEX_GROW, float(flex_grow))
    element._property(p.PROP_FLEX_SHRINK, float(flex_shrink))
    element._property(p.PROP_FLEX_BASIS, p.length(flex_basis))
    element._property(p.PROP_ALIGN_SELF, align_values[align_self])


class Text(Element):
    kind = p.NodeKind.TEXT

    def __init__(
        self,
        text: str | Signal[str] | Binding[str],
        *,
        font_size: float = 16,
        color: str | p.Color = "#111827",
        width: float | str | p.Length | None = None,
        height: float | str | p.Length | None = None,
        margin: float | tuple[float, ...] | p.Insets = 0,
        min_width: float | str | p.Length | None = None,
        min_height: float | str | p.Length | None = None,
        max_width: float | str | p.Length | None = None,
        max_height: float | str | p.Length | None = None,
        flex_grow: float | None = None,
        flex_shrink: float = 1,
        flex_basis: float | str | p.Length | None = None,
        align_self: str = "auto",
    ) -> None:
        super().__init__()
        self.children: tuple[Element, ...] = ()
        self._property(p.PROP_TEXT, text)
        self._property(p.PROP_FONT_SIZE, float(font_size))
        self._property(p.PROP_COLOR, p.color(color))
        self._property(p.PROP_WIDTH, p.length(width))
        self._property(p.PROP_HEIGHT, p.length(height))
        _set_item_constraints(
            self,
            margin=margin,
            min_width=min_width,
            min_height=min_height,
            max_width=max_width,
            max_height=max_height,
            flex_grow=flex_grow,
            flex_shrink=flex_shrink,
            flex_basis=flex_basis,
            align_self=align_self,
        )


class Button(Element):
    kind = p.NodeKind.BUTTON

    def __init__(
        self,
        text: str | Signal[str] | Binding[str],
        *,
        on_click: Callable[[], Any] | None = None,
        on_focus: Callable[[], Any] | None = None,
        on_blur: Callable[[], Any] | None = None,
        on_key: Callable[[Any], Any] | None = None,
        font_size: float = 14,
        color: str | p.Color = "#ffffff",
        background: str | p.Color = "#2563eb",
        radius: float = 6,
        width: float | str | p.Length | None = None,
        height: float | str | p.Length | None = None,
        margin: float | tuple[float, ...] | p.Insets = 0,
        min_width: float | str | p.Length | None = None,
        min_height: float | str | p.Length | None = None,
        max_width: float | str | p.Length | None = None,
        max_height: float | str | p.Length | None = None,
        flex_grow: float | None = None,
        flex_shrink: float = 1,
        flex_basis: float | str | p.Length | None = None,
        align_self: str = "auto",
    ) -> None:
        super().__init__()
        self.children: tuple[Element, ...] = ()
        self._property(p.PROP_TEXT, text)
        self._property(p.PROP_FONT_SIZE, float(font_size))
        self._property(p.PROP_COLOR, p.color(color))
        self._property(p.PROP_BACKGROUND, p.color(background))
        self._property(p.PROP_RADIUS, float(radius))
        self._property(p.PROP_WIDTH, p.length(width))
        self._property(p.PROP_HEIGHT, p.length(height))
        _set_item_constraints(
            self,
            margin=margin,
            min_width=min_width,
            min_height=min_height,
            max_width=max_width,
            max_height=max_height,
            flex_grow=flex_grow,
            flex_shrink=flex_shrink,
            flex_basis=flex_basis,
            align_self=align_self,
        )
        self._property(p.PROP_FOCUSABLE, True)
        if on_click is not None:
            self.handlers["click"] = on_click
        if on_focus is not None:
            self.handlers["focus"] = on_focus
        if on_blur is not None:
            self.handlers["blur"] = on_blur
        if on_key is not None:
            self.handlers["key"] = on_key


class TextInput(Element):
    """Single-line native text input with a two-way string Signal binding."""

    kind = p.NodeKind.TEXT_INPUT

    def __init__(
        self,
        value: str | Signal[str],
        *,
        on_change: Callable[[str], Any] | None = None,
        on_submit: Callable[[], Any] | None = None,
        on_focus: Callable[[], Any] | None = None,
        on_blur: Callable[[], Any] | None = None,
        on_key: Callable[[Any], Any] | None = None,
        placeholder: str = "",
        font_size: float = 16,
        color: str | p.Color = "#0f172a",
        background: str | p.Color = "#ffffff",
        width: float | str | p.Length | None = None,
        height: float | str | p.Length | None = None,
        read_only: bool = False,
        margin: float | tuple[float, ...] | p.Insets = 0,
        min_width: float | str | p.Length | None = None,
        min_height: float | str | p.Length | None = None,
        max_width: float | str | p.Length | None = None,
        max_height: float | str | p.Length | None = None,
        flex_grow: float | None = None,
        flex_shrink: float = 1,
        flex_basis: float | str | p.Length | None = None,
        align_self: str = "auto",
    ) -> None:
        if not isinstance(value, (str, Signal)):
            raise TypeError("TextInput value must be a string or Signal[str]")
        super().__init__()
        self.children: tuple[Element, ...] = ()
        self.value_signal = value if isinstance(value, Signal) else None
        self._property(p.PROP_TEXT, value)
        self._property(p.PROP_PLACEHOLDER, placeholder)
        self._property(p.PROP_FONT_SIZE, float(font_size))
        self._property(p.PROP_COLOR, p.color(color))
        self._property(p.PROP_BACKGROUND, p.color(background))
        self._property(p.PROP_FOCUSABLE, True)
        self._property(p.PROP_READ_ONLY, read_only)
        self._property(p.PROP_WIDTH, p.length(width))
        self._property(p.PROP_HEIGHT, p.length(height))
        _set_item_constraints(
            self,
            margin=margin,
            min_width=min_width,
            min_height=min_height,
            max_width=max_width,
            max_height=max_height,
            flex_grow=flex_grow,
            flex_shrink=flex_shrink,
            flex_basis=flex_basis,
            align_self=align_self,
        )
        if on_change is not None:
            self.handlers["change"] = on_change
        if on_submit is not None:
            self.handlers["submit"] = on_submit
        if on_focus is not None:
            self.handlers["focus"] = on_focus
        if on_blur is not None:
            self.handlers["blur"] = on_blur
        if on_key is not None:
            self.handlers["key"] = on_key


class Scroll(Element):
    """Clipped scroll container with vertical, horizontal or two-axis scrolling."""

    kind = p.NodeKind.SCROLL

    def __init__(
        self,
        *children: Element | Iterable[Element],
        orientation: str = "vertical",
        width: float | str | p.Length | None = "fill",
        height: float | str | p.Length | None = "fill",
        padding: float | tuple[float, ...] | p.Insets = 0,
        background: str | p.Color | None = None,
        show_scrollbar: bool = True,
        margin: float | tuple[float, ...] | p.Insets = 0,
        min_width: float | str | p.Length | None = None,
        min_height: float | str | p.Length | None = None,
        max_width: float | str | p.Length | None = None,
        max_height: float | str | p.Length | None = None,
        flex_grow: float | None = None,
        flex_shrink: float = 1,
        flex_basis: float | str | p.Length | None = None,
        align_self: str = "auto",
    ) -> None:
        super().__init__()
        axes = {
            "vertical": p.SCROLL_VERTICAL,
            "horizontal": p.SCROLL_HORIZONTAL,
            "both": p.SCROLL_BOTH,
        }
        if orientation not in axes:
            raise ValueError("orientation must be vertical, horizontal or both")
        if len(children) == 1 and isinstance(children[0], Element):
            self.children = (children[0],)
        elif children:
            self.children = (Column(*children),)
        else:
            self.children = ()

        self._property(p.PROP_SCROLL_AXIS, axes[orientation])
        self._property(p.PROP_SHOW_SCROLLBAR, bool(show_scrollbar))
        self._property(p.PROP_WIDTH, p.length(width))
        self._property(p.PROP_HEIGHT, p.length(height))
        self._property(p.PROP_PADDING, p.insets(padding))
        if background is not None:
            self._property(p.PROP_BACKGROUND, p.color(background))
        if flex_basis is None and flex_grow is None and height == "fill":
            flex_grow = 1.0
            flex_basis = 0
        _set_item_constraints(
            self,
            margin=margin,
            min_width=min_width,
            min_height=min_height,
            max_width=max_width,
            max_height=max_height,
            flex_grow=flex_grow,
            flex_shrink=flex_shrink,
            flex_basis=flex_basis,
            align_self=align_self,
        )
