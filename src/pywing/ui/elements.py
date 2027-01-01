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


_BoolProp = bool | Signal[bool] | Binding[bool]
_TextAlign = {"left": 0, "center": 1, "right": 2}


def _color_value(value: Any) -> Any:
    if isinstance(value, (Signal, Binding)):
        return value.map(p.color)
    return p.color(value)


_PLACEMENTS = {"bottom": 0, "top": 1, "left": 2, "right": 3}
_PLACEMENT_ALIGN = {"start": 0, "center": 1, "end": 2}


_CURSORS = {
    "default": 1,
    "arrow": 1,
    "pointer": 2,
    "hand": 2,
    "text": 3,
    "resize-h": 4,
    "resize-v": 5,
}


def _length_value(value: Any) -> Any:
    if isinstance(value, (Signal, Binding)):
        return value.map(p.length)
    return p.length(value)


def _float_value(value: Any) -> Any:
    if isinstance(value, (Signal, Binding)):
        return value.map(float)
    return float(value)


_FONT_WEIGHTS = {
    "normal": 400,
    "regular": 400,
    "light": 300,
    "medium": 500,
    "semibold": 600,
    "demi_bold": 600,
    "demibold": 600,
    "bold": 700,
    "extra_bold": 800,
    "extrabold": 800,
    "black": 900,
}


def _font_weight_value(value: int | float | str | Signal | Binding) -> Any:
    if isinstance(value, (Signal, Binding)):
        return value.map(_font_weight_value)
    if isinstance(value, str):
        key = value.strip().lower().replace("-", "_")
        if key in _FONT_WEIGHTS:
            return _FONT_WEIGHTS[key]
        return max(100, min(900, int(round(float(value)))))
    return max(100, min(900, int(round(float(value)))))


def _cursor_value(value: str | int) -> int:
    if isinstance(value, str):
        if value not in _CURSORS:
            raise ValueError(f"unsupported cursor: {value!r}")
        return _CURSORS[value]
    if isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 5:
        return int(value)
    raise ValueError(f"unsupported cursor: {value!r}")
_TextVAlign = {"top": 0, "center": 1}


def _set_common_props(
    element: Element,
    enabled: _BoolProp,
    visible: _BoolProp,
    *,
    z_index: int = 0,
    overlay: bool = False,
    x: float = 0.0,
    y: float = 0.0,
    border_color: str | p.Color | None = None,
    border_width: float | None = None,
    radius: float | None = None,
    focusable: _BoolProp | None = None,
    focus_scope: bool = False,
    cursor: str | int | None = None,
    anchor: Any = None,
    placement: str = "bottom",
    placement_align: str = "start",
    placement_offset: float = 4.0,
    role: str | None = None,
    checked: Any = None,
    expanded: Any = None,
    selected: Any = None,
    numeric_value: Any = None,
    opacity: Any = None,
    shadow: bool = False,
    transition: float | None = None,
) -> None:
    element._property(p.PROP_ENABLED, enabled)
    element._property(p.PROP_VISIBLE, visible)
    element._property(p.PROP_Z_INDEX, int(z_index))
    element._property(p.PROP_OVERLAY, bool(overlay))
    element._property(p.PROP_X, float(x))
    element._property(p.PROP_Y, float(y))
    if focusable is not None:
        element._property(p.PROP_FOCUSABLE, focusable)
    if focus_scope:
        element._property(p.PROP_FOCUS_SCOPE, True)
    if cursor is not None:
        element._property(p.PROP_CURSOR, _cursor_value(cursor))
    if anchor is not None:
        if placement not in _PLACEMENTS:
            raise ValueError(f"unsupported placement: {placement!r}")
        if placement_align not in _PLACEMENT_ALIGN:
            raise ValueError(f"unsupported placement_align: {placement_align!r}")
        element._anchor_target = anchor
        element._property(p.PROP_PLACEMENT, _PLACEMENTS[placement])
        element._property(p.PROP_PLACEMENT_ALIGN, _PLACEMENT_ALIGN[placement_align])
        element._property(p.PROP_PLACEMENT_OFFSET, float(placement_offset))
    if role is not None:
        element._property(p.PROP_ROLE, str(role))
    if checked is not None:
        element._property(p.PROP_CHECKED, checked)
    if expanded is not None:
        element._property(p.PROP_EXPANDED, expanded)
    if selected is not None:
        element._property(p.PROP_SELECTED, selected)
    if numeric_value is not None:
        element._property(
            p.PROP_NUMERIC_VALUE,
            numeric_value if isinstance(numeric_value, (Signal, Binding)) else float(numeric_value),
        )
    if border_color is not None:
        element._property(p.PROP_BORDER_COLOR, _color_value(border_color))
    if border_width is not None:
        element._property(p.PROP_BORDER_WIDTH, float(border_width))
    if radius is not None:
        element._property(p.PROP_RADIUS, float(radius))
    if opacity is not None:
        element._property(p.PROP_OPACITY, _float_value(opacity))
    if shadow:
        element._property(p.PROP_SHADOW, True)
    if transition is not None:
        element._property(p.PROP_TRANSITION, float(transition))


class Element:
    kind: p.NodeKind
    children: tuple[Element, ...] = ()

    def __init__(self) -> None:
        self.properties: dict[int, Any] = {}
        self.bindings: dict[int, Binding[Any]] = {}
        self.handlers: dict[str, Callable[..., Any]] = {}
        self._anchor_target: Any = None
        self._node_id: int | None = None
        self._bounds_lookup: Callable[[int], Any] | None = None
        self._text_command: Callable[..., Any] | None = None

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
        if "pointer" in self.handlers:
            mask |= p.EVENT_POINTER
        if (
            "scroll" in self.handlers
            or getattr(self, "scroll_x_signal", None) is not None
            or getattr(self, "scroll_y_signal", None) is not None
        ):
            mask |= p.EVENT_SCROLL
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
        flex_grow: float | Signal[float] | Binding[float] | None = None,
        flex_shrink: float = 1,
        flex_basis: float | str | p.Length | None = None,
        align_self: str = "auto",
        wrap: bool | str = False,
        align_content: str = "stretch",
        on_click: Callable[[], Any] | None = None,
        on_key: Callable[[Any], Any] | None = None,
        on_pointer: Callable[[Any], Any] | None = None,
        focusable: _BoolProp | None = None,
        focus_scope: bool = False,
        cursor: str | int | None = None,
        anchor: Any = None,
        placement: str = "bottom",
        placement_align: str = "start",
        placement_offset: float = 4.0,
        role: str | None = None,
        checked: Any = None,
        expanded: Any = None,
        selected: Any = None,
        numeric_value: Any = None,
        enabled: _BoolProp = True,
        visible: _BoolProp = True,
        z_index: int = 0,
        overlay: bool = False,
        x: float = 0.0,
        y: float = 0.0,
        border_color: str | p.Color | None = None,
        border_width: float | None = None,
        radius: float | None = None,
        opacity: float | Signal | Binding | None = None,
        shadow: bool = False,
        hover_background: str | p.Color | None = None,
        active: Any = None,
        transition: float | None = None,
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

        self._property(p.PROP_WIDTH, _length_value(width))
        self._property(p.PROP_HEIGHT, _length_value(height))
        self._property(p.PROP_MIN_WIDTH, _length_value(min_width))
        self._property(p.PROP_MIN_HEIGHT, _length_value(min_height))
        self._property(p.PROP_MAX_WIDTH, _length_value(max_width))
        self._property(p.PROP_MAX_HEIGHT, _length_value(max_height))
        self._property(p.PROP_MARGIN, p.insets(margin))
        self._property(p.PROP_GAP, float(gap))
        self._property(p.PROP_PADDING, p.insets(padding))
        self._property(p.PROP_ALIGN, _ALIGN[align])
        self._property(p.PROP_ALIGN_SELF, align_self_values[align_self])
        self._property(p.PROP_JUSTIFY, _JUSTIFY[justify])
        self._property(p.PROP_ALIGN_CONTENT, align_content_values[align_content])
        self._property(p.PROP_DIRECTION, _DIRECTION[direction])
        if flex_grow is not None:
            self._property(p.PROP_FLEX_GROW, _float_value(flex_grow))
        self._property(p.PROP_FLEX_SHRINK, float(flex_shrink))
        self._property(p.PROP_FLEX_BASIS, _length_value(flex_basis))
        self._property(p.PROP_WRAP, wrap_value)
        if background is not None:
            self._property(p.PROP_BACKGROUND, _color_value(background))
        if hover_background is not None:
            self._property(p.PROP_HOVER_BACKGROUND, _color_value(hover_background))
        if active is not None:
            self._property(p.PROP_ACTIVE, active)
        _set_common_props(
            self, enabled, visible, z_index=z_index, overlay=overlay, x=x, y=y,
            border_color=border_color, border_width=border_width, radius=radius,
            focusable=focusable, focus_scope=focus_scope, cursor=cursor,
            anchor=anchor, placement=placement, placement_align=placement_align,
            placement_offset=placement_offset, role=role, checked=checked,
            expanded=expanded, selected=selected, numeric_value=numeric_value,
            opacity=opacity, shadow=shadow, transition=transition,
        )
        if on_click is not None:
            self.handlers["click"] = on_click
        if on_key is not None:
            self.handlers["key"] = on_key
        if on_pointer is not None:
            self.handlers["pointer"] = on_pointer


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
    flex_grow: float | Signal[float] | Binding[float] | None = None,
    flex_shrink: float = 1,
    flex_basis: float | str | p.Length | None = None,
    align_self: str = "auto",
) -> None:
    align_values = {**_ALIGN, "auto": p.ALIGN_AUTO}
    if align_self not in align_values:
        raise ValueError("unsupported align_self value")
    element._property(p.PROP_MARGIN, p.insets(margin))
    element._property(p.PROP_MIN_WIDTH, _length_value(min_width))
    element._property(p.PROP_MIN_HEIGHT, _length_value(min_height))
    element._property(p.PROP_MAX_WIDTH, _length_value(max_width))
    element._property(p.PROP_MAX_HEIGHT, _length_value(max_height))
    if flex_grow is not None:
        element._property(p.PROP_FLEX_GROW, _float_value(flex_grow))
    element._property(p.PROP_FLEX_SHRINK, float(flex_shrink))
    element._property(p.PROP_FLEX_BASIS, _length_value(flex_basis))
    element._property(p.PROP_ALIGN_SELF, align_values[align_self])


class Text(Element):
    kind = p.NodeKind.TEXT

    def __init__(
        self,
        text: str | Signal[str] | Binding[str],
        *,
        font_size: float = 16,
        color: str | p.Color | None = None,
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
        align: str = "left",
        valign: str = "top",
        wrap: bool = False,
        ellipsis: bool = False,
        line_height: float | None = None,
        on_pointer: Callable[[Any], Any] | None = None,
        cursor: str | int | None = None,
        enabled: _BoolProp = True,
        visible: _BoolProp = True,
        z_index: int = 0,
        overlay: bool = False,
        x: float = 0.0,
        y: float = 0.0,
        border_color: str | p.Color | None = None,
        border_width: float | None = None,
        radius: float | None = None,
        font_weight: int | float | str | Signal | Binding | None = None,
        font_family: str | None = None,
        selectable: bool = False,
        padding: float | tuple[float, ...] | p.Insets | None = None,
        transition: float | None = None,
        hover_color: str | p.Color | None = None,
    ) -> None:
        super().__init__()
        self.children: tuple[Element, ...] = ()
        _set_common_props(
            self, enabled, visible, z_index=z_index, overlay=overlay, x=x, y=y,
            border_color=border_color, border_width=border_width, radius=radius,
            cursor=cursor, transition=transition,
        )
        if font_weight is not None:
            self._property(p.PROP_FONT_WEIGHT, _font_weight_value(font_weight))
        if padding is not None:
            self._property(p.PROP_PADDING, p.insets(padding))
        if font_family is not None:
            self._property(p.PROP_FONT_FAMILY, font_family)
        if selectable:
            self._property(p.PROP_SELECTABLE, True)
        if on_pointer is not None:
            self.handlers["pointer"] = on_pointer
        if align not in _TextAlign or valign not in _TextVAlign:
            raise ValueError("Text align must be left/center/right and valign top/center")
        self._property(p.PROP_TEXT_ALIGN, _TextAlign[align])
        self._property(p.PROP_TEXT_VALIGN, _TextVAlign[valign])
        self._property(p.PROP_TEXT_WRAP, bool(wrap))
        self._property(p.PROP_ELLIPSIS, bool(ellipsis))
        if line_height is not None:
            self._property(p.PROP_LINE_HEIGHT, float(line_height))
        self._property(p.PROP_TEXT, text)
        self._property(p.PROP_FONT_SIZE, float(font_size))
        if color is not None:
            self._property(p.PROP_COLOR, _color_value(color))
        if hover_color is not None:
            self._property(p.PROP_HOVER_COLOR, _color_value(hover_color))
        self._property(p.PROP_WIDTH, _length_value(width))
        self._property(p.PROP_HEIGHT, _length_value(height))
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
        text: str | Signal[str] | Binding[str] | None = None,
        *,
        on_click: Callable[[], Any] | None = None,
        action: Any = None,
        on_focus: Callable[[], Any] | None = None,
        on_blur: Callable[[], Any] | None = None,
        on_key: Callable[[Any], Any] | None = None,
        on_pointer: Callable[[Any], Any] | None = None,
        cursor: str | int | None = None,
        focus_scope: bool = False,
        role: str | None = None,
        checked: Any = None,
        selected: Any = None,
        expanded: Any = None,
        numeric_value: Any = None,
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
        enabled: _BoolProp | None = None,
        visible: _BoolProp = True,
        z_index: int = 0,
        overlay: bool = False,
        x: float = 0.0,
        y: float = 0.0,
        border_color: str | p.Color | None = None,
        border_width: float | None = None,
        font_weight: int | float | str | None = None,
        hover_factor: float | None = None,
        pressed_factor: float | None = None,
        disabled_opacity: float | None = None,
        opacity: float | Signal | Binding | None = None,
        shadow: bool = False,
        focus_outline_offset: float | None = None,
        transition: float | None = None,
    ) -> None:
        if action is not None and not hasattr(action, "trigger"):
            raise TypeError("Button action must provide a trigger() method")
        if text is None and action is None:
            raise TypeError("Button requires text or action")
        if text is None:
            text = str(getattr(action, "label", "") or "")
        if on_click is None and action is not None:
            on_click = action.trigger
        if enabled is None:
            enabled = getattr(action, "enabled_signal", None) if action is not None else None
            if enabled is None:
                enabled = True
        super().__init__()
        self.children: tuple[Element, ...] = ()
        _set_common_props(
            self, enabled, visible, z_index=z_index, overlay=overlay, x=x, y=y,
            border_color=border_color, border_width=border_width, radius=radius,
            focus_scope=focus_scope, cursor=cursor, role=role, checked=checked,
            selected=selected, expanded=expanded, numeric_value=numeric_value,
            opacity=opacity, shadow=shadow, transition=transition,
        )
        if font_weight is not None:
            self._property(p.PROP_FONT_WEIGHT, _font_weight_value(font_weight))
        if hover_factor is not None:
            self._property(p.PROP_HOVER_FACTOR, float(hover_factor))
        if pressed_factor is not None:
            self._property(p.PROP_PRESSED_FACTOR, float(pressed_factor))
        if disabled_opacity is not None:
            self._property(p.PROP_DISABLED_OPACITY, float(disabled_opacity))
        if focus_outline_offset is not None:
            self._property(p.PROP_FOCUS_OUTLINE_OFFSET, float(focus_outline_offset))
        self._property(p.PROP_TEXT, text)
        self._property(p.PROP_FONT_SIZE, float(font_size))
        self._property(p.PROP_COLOR, _color_value(color))
        self._property(p.PROP_BACKGROUND, _color_value(background))
        self._property(p.PROP_RADIUS, float(radius))
        self._property(p.PROP_WIDTH, _length_value(width))
        self._property(p.PROP_HEIGHT, _length_value(height))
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
        if on_pointer is not None:
            self.handlers["pointer"] = on_pointer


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
        on_pointer: Callable[[Any], Any] | None = None,
        cursor: str | int | None = None,
        placeholder: str = "",
        font_size: float = 16,
        color: str | p.Color | None = None,
        background: str | p.Color | None = None,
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
        enabled: _BoolProp = True,
        visible: _BoolProp = True,
        z_index: int = 0,
        overlay: bool = False,
        x: float = 0.0,
        y: float = 0.0,
        border_color: str | p.Color | None = None,
        border_width: float | None = None,
        radius: float | None = None,
        transition: float | None = None,
    ) -> None:
        if not isinstance(value, (str, Signal)):
            raise TypeError("TextInput value must be a string or Signal[str]")
        super().__init__()
        self.children: tuple[Element, ...] = ()
        _set_common_props(
            self, enabled, visible, z_index=z_index, overlay=overlay, x=x, y=y,
            border_color=border_color,
            border_width=1.0 if border_width is None else border_width,
            radius=radius, cursor=cursor, transition=transition,
        )
        self.value_signal = value if isinstance(value, Signal) else None
        self._property(p.PROP_TEXT, value)
        self._property(p.PROP_PLACEHOLDER, placeholder)
        self._property(p.PROP_FONT_SIZE, float(font_size))
        if color is not None:
            self._property(p.PROP_COLOR, _color_value(color))
        if background is not None:
            self._property(p.PROP_BACKGROUND, _color_value(background))
        self._property(p.PROP_FOCUSABLE, True)
        self._property(p.PROP_READ_ONLY, read_only)
        self._property(p.PROP_WIDTH, _length_value(width))
        self._property(p.PROP_HEIGHT, _length_value(height))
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
        if on_pointer is not None:
            self.handlers["pointer"] = on_pointer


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
        scroll_x: float | Signal[float] = 0.0,
        scroll_y: float | Signal[float] = 0.0,
        on_scroll: Callable[[Any], Any] | None = None,
        on_pointer: Callable[[Any], Any] | None = None,
        cursor: str | int | None = None,
        margin: float | tuple[float, ...] | p.Insets = 0,
        min_width: float | str | p.Length | None = None,
        min_height: float | str | p.Length | None = None,
        max_width: float | str | p.Length | None = None,
        max_height: float | str | p.Length | None = None,
        flex_grow: float | None = None,
        flex_shrink: float = 1,
        flex_basis: float | str | p.Length | None = None,
        align_self: str = "auto",
        enabled: _BoolProp = True,
        visible: _BoolProp = True,
        z_index: int = 0,
        overlay: bool = False,
        x: float = 0.0,
        y: float = 0.0,
        border_color: str | p.Color | None = None,
        border_width: float | None = None,
        radius: float | None = None,
        transition: float | None = None,
    ) -> None:
        super().__init__()
        _set_common_props(
            self, enabled, visible, z_index=z_index, overlay=overlay, x=x, y=y,
            border_color=border_color, border_width=border_width, radius=radius,
            cursor=cursor, transition=transition,
        )
        if on_pointer is not None:
            self.handlers["pointer"] = on_pointer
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
            self.children = (Row(*children) if orientation == "horizontal" else Column(*children),)
        else:
            self.children = ()
        self.scroll_x_signal = scroll_x if isinstance(scroll_x, Signal) else None
        self.scroll_y_signal = scroll_y if isinstance(scroll_y, Signal) else None
        for offset_value in (scroll_x, scroll_y):
            if not isinstance(offset_value, (int, float, Signal)) or isinstance(offset_value, bool):
                raise TypeError("scroll_x and scroll_y must be numbers or Signal[float]")

        self._property(p.PROP_SCROLL_AXIS, axes[orientation])
        self._property(p.PROP_SHOW_SCROLLBAR, bool(show_scrollbar))
        self._property(
            p.PROP_SCROLL_X, scroll_x if isinstance(scroll_x, Signal) else float(scroll_x)
        )
        self._property(
            p.PROP_SCROLL_Y, scroll_y if isinstance(scroll_y, Signal) else float(scroll_y)
        )
        if on_scroll is not None:
            self.handlers["scroll"] = on_scroll
        self._property(p.PROP_WIDTH, _length_value(width))
        self._property(p.PROP_HEIGHT, _length_value(height))
        self._property(p.PROP_PADDING, p.insets(padding))
        if background is not None:
            self._property(p.PROP_BACKGROUND, _color_value(background))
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

class Icon(Element):
    kind = p.NodeKind.ICON

    def __init__(
        self,
        name: str,
        *,
        size: float = 16,
        color: str | p.Color | None = None,
        on_pointer: Callable[[Any], Any] | None = None,
        cursor: str | int | None = None,
        margin: float | tuple[float, ...] | p.Insets = 0,
        min_width: float | str | p.Length | None = None,
        min_height: float | str | p.Length | None = None,
        max_width: float | str | p.Length | None = None,
        max_height: float | str | p.Length | None = None,
        flex_grow: float | None = None,
        flex_shrink: float = 1,
        flex_basis: float | str | p.Length | None = None,
        align_self: str = "auto",
        enabled: _BoolProp = True,
        visible: _BoolProp = True,
        z_index: int = 0,
        overlay: bool = False,
        x: float = 0.0,
        y: float = 0.0,
        border_color: str | p.Color | None = None,
        border_width: float | None = None,
        radius: float | None = None,
        transition: float | None = None,
        hover_color: str | p.Color | None = None,
    ) -> None:
        if not isinstance(name, str) or not name:
            raise ValueError("Icon name must be a non-empty string")
        super().__init__()
        self.children: tuple[Element, ...] = ()
        _set_common_props(
            self, enabled, visible, z_index=z_index, overlay=overlay, x=x, y=y,
            border_color=border_color, border_width=border_width, radius=radius,
            cursor=cursor, transition=transition,
        )
        if on_pointer is not None:
            self.handlers["pointer"] = on_pointer
        self._property(p.PROP_ICON, name)
        self._property(p.PROP_ICON_SIZE, float(size))
        if color is not None:
            self._property(p.PROP_COLOR, _color_value(color))
        if hover_color is not None:
            self._property(p.PROP_HOVER_COLOR, _color_value(hover_color))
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


class Image(Element):
    kind = p.NodeKind.IMAGE

    def __init__(
        self,
        source: str | Signal[str] | Binding[str],
        *,
        width: float | str | p.Length | None = 64.0,
        height: float | str | p.Length | None = 64.0,
        radius: float = 0.0,
        margin: float | tuple[float, ...] | p.Insets = 0,
        min_width: float | str | p.Length | None = None,
        min_height: float | str | p.Length | None = None,
        max_width: float | str | p.Length | None = None,
        max_height: float | str | p.Length | None = None,
        flex_grow: float | None = None,
        flex_shrink: float = 1,
        flex_basis: float | str | p.Length | None = None,
        align_self: str = "auto",
        enabled: _BoolProp = True,
        visible: _BoolProp = True,
        opacity: float | Signal | Binding | None = None,
        transition: float | None = None,
    ) -> None:
        super().__init__()
        self.children: tuple[Element, ...] = ()
        _set_common_props(self, enabled, visible, opacity=opacity, transition=transition)
        if isinstance(source, (Signal, Binding)):
            self._property(p.PROP_IMAGE_SOURCE, source.map(str))
        else:
            self._property(p.PROP_IMAGE_SOURCE, str(source))
        self._property(p.PROP_WIDTH, _length_value(width))
        self._property(p.PROP_HEIGHT, _length_value(height))
        self._property(p.PROP_RADIUS, float(radius))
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


class RichText(Element):
    kind = p.NodeKind.RICH_TEXT

    def __init__(
        self,
        spans: list[dict[str, Any]] | Signal | Binding,
        *,
        font_size: float = 12.0,
        line_height: float | None = None,
        wrap: bool = True,
        color: str | p.Color | None = None,
        selectable: bool = False,
        width: float | str | p.Length | None = "fill",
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
        enabled: _BoolProp = True,
        visible: _BoolProp = True,
        transition: float | None = None,
    ) -> None:
        super().__init__()
        self.children: tuple[Element, ...] = ()
        _set_common_props(self, enabled, visible, transition=transition)
        if isinstance(spans, (Signal, Binding)):
            self._property(p.PROP_TEXT_SPANS, spans.map(p.encode_spans))
        else:
            self._property(p.PROP_TEXT_SPANS, p.encode_spans(spans))
        self._property(p.PROP_FONT_SIZE, float(font_size))
        if line_height is not None:
            self._property(p.PROP_LINE_HEIGHT, float(line_height))
        self._property(p.PROP_TEXT_WRAP, bool(wrap))
        if color is not None:
            self._property(p.PROP_COLOR, _color_value(color))
        self._property(p.PROP_SELECTABLE, bool(selectable))
        self._property(p.PROP_WIDTH, _length_value(width))
        self._property(p.PROP_HEIGHT, _length_value(height))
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


class ProgressBar(Element):
    kind = p.NodeKind.PROGRESS

    def __init__(
        self,
        value: float | Signal[float] | Binding | None = None,
        *,
        track_color: str = "#0000001a",
        fill_color: str = "#007aff",
        width: float | str | p.Length | None = "fill",
        height: float = 8.0,
        radius: float | None = None,
        margin: float | tuple[float, ...] | p.Insets = 0,
        min_width: float | str | p.Length | None = None,
        min_height: float | str | p.Length | None = None,
        max_width: float | str | p.Length | None = None,
        max_height: float | str | p.Length | None = None,
        flex_grow: float | None = None,
        flex_shrink: float = 1,
        flex_basis: float | str | p.Length | None = None,
        align_self: str = "auto",
        enabled: _BoolProp = True,
        visible: _BoolProp = True,
        transition: float | None = None,
    ) -> None:
        super().__init__()
        self.children: tuple[Element, ...] = ()
        _set_common_props(self, enabled, visible, transition=transition)
        if isinstance(value, (Signal, Binding)):
            progress_value: Any = value.map(lambda v: -1.0 if v is None else float(v))
        else:
            progress_value = -1.0 if value is None else float(value)
        self._property(p.PROP_PROGRESS, progress_value)
        self._property(p.PROP_WIDTH, _length_value(width))
        self._property(p.PROP_HEIGHT, _length_value(height))
        if radius is not None:
            resolved_radius = float(radius)
        elif isinstance(height, (int, float)) and not isinstance(height, bool):
            resolved_radius = float(height) / 2.0
        else:
            resolved_radius = 999.0
        self._property(p.PROP_RADIUS, resolved_radius)
        self._property(p.PROP_PROGRESS_TRACK, _color_value(track_color))
        self._property(p.PROP_PROGRESS_FILL, _color_value(fill_color))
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
