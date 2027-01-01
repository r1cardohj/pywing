from __future__ import annotations

import re
import sys
from collections.abc import Callable
from typing import Any

from pywing.ui import protocol as p
from pywing.ui.elements import TextInput
from pywing.ui.signal import Signal

CMD_UNDO = 1
CMD_REDO = 2
CMD_SELECT_ALL = 3
CMD_SET_SELECTION = 4
CMD_INSERT_OR_REPLACE = 5
CMD_SET_TEXT = 6
CMD_REPLACE_RANGE = 7
CMD_GET_CARET = 8
CMD_GET_ANCHOR = 9


class TextArea(TextInput):
    """Multiline native text editor with selection, undo and find/replace APIs."""

    def __init__(
        self,
        value: str | Signal[str] = "",
        *,
        placeholder: str = "",
        on_change: Callable[[str], Any] | None = None,
        on_submit: Callable[[], Any] | None = None,
        on_focus: Callable[[], Any] | None = None,
        on_blur: Callable[[], Any] | None = None,
        on_key: Callable[[Any], Any] | None = None,
        on_pointer: Callable[[Any], Any] | None = None,
        read_only: bool = False,
        word_wrap: bool = True,
        tab_indent: bool = True,
        tab_width: int = 4,
        font_size: float = 14.0,
        font_family: str | None = None,
        line_height: float | None = None,
        color: Any = None,
        background: Any = None,
        width: Any = "fill",
        height: Any = 140.0,
        min_width: Any = None,
        min_height: Any = 72.0,
        max_width: Any = None,
        max_height: Any = None,
        margin: Any = 0,
        flex_grow: float | None = None,
        flex_shrink: float = 1,
        flex_basis: Any = None,
        align_self: str = "auto",
        enabled: Any = True,
        visible: Any = True,
        border_color: Any = None,
        border_width: float | None = None,
        radius: float | None = None,
        transition: float | None = None,
        role: str | None = None,
    ) -> None:
        if not isinstance(tab_width, int) or isinstance(tab_width, bool) or not 1 <= tab_width <= 32:
            raise ValueError("tab_width must be an integer between 1 and 32")
        if not isinstance(value, (str, Signal)):
            raise TypeError("TextArea value must be a string or Signal[str]")
        self.value_signal = value if isinstance(value, Signal) else Signal(value)
        super().__init__(
            self.value_signal,
            on_change=on_change,
            on_submit=on_submit,
            on_focus=on_focus,
            on_blur=on_blur,
            on_key=on_key,
            on_pointer=on_pointer,
            placeholder=placeholder,
            font_size=font_size,
            color=color,
            background=background,
            width=width,
            height=height,
            read_only=read_only,
            margin=margin,
            min_width=min_width,
            min_height=min_height,
            max_width=max_width,
            max_height=max_height,
            flex_grow=flex_grow,
            flex_shrink=flex_shrink,
            flex_basis=flex_basis,
            align_self=align_self,
            enabled=enabled,
            visible=visible,
            border_color=border_color,
            border_width=border_width,
            radius=radius,
            transition=transition,
        )
        self._property(p.PROP_MULTILINE, True)
        self._property(p.PROP_TEXT_WRAP, bool(word_wrap))
        self._property(p.PROP_TAB_INDENT, bool(tab_indent))
        self._property(p.PROP_TAB_WIDTH, int(tab_width))
        if font_family is not None:
            self._property(p.PROP_FONT_FAMILY, font_family)
        if line_height is not None:
            self._property(p.PROP_LINE_HEIGHT, float(line_height))
        if role is not None:
            self._property(p.PROP_ROLE, str(role))

    @property
    def text(self) -> str:
        return str(self.value_signal.value or "")

    @text.setter
    def text(self, value: str) -> None:
        self.set_text(value)

    @property
    def value(self) -> str:
        return str(self.value_signal.value or "")

    @value.setter
    def value(self, new_value: str) -> None:
        self.value_signal.set(str(new_value or ""))

    def set_text(self, value: str) -> None:
        self.value_signal.set(str(value or ""))

    def _cmd(self, command: int, a: int = 0, b: int = 0, text: str = "") -> int:
        if self._text_command is None or self._node_id is None:
            raise RuntimeError("TextArea text commands require a running native view")
        return int(self._text_command(int(self._node_id), int(command), int(a), int(b), str(text)))

    def undo(self) -> bool:
        return bool(self._cmd(CMD_UNDO))

    def redo(self) -> bool:
        return bool(self._cmd(CMD_REDO))

    def select_all(self) -> None:
        self._cmd(CMD_SELECT_ALL)

    def set_selection(self, start: int, end: int | None = None) -> None:
        a = max(0, int(start))
        b = max(0, int(start if end is None else end))
        self._cmd(CMD_SET_SELECTION, a=a, b=b)

    def selection(self) -> tuple[int, int]:
        caret = int(self._cmd(CMD_GET_CARET))
        anchor = int(self._cmd(CMD_GET_ANCHOR))
        return (min(caret, anchor), max(caret, anchor))

    @property
    def caret_position(self) -> int:
        return int(self._cmd(CMD_GET_CARET))

    @property
    def anchor_position(self) -> int:
        return int(self._cmd(CMD_GET_ANCHOR))

    def selected_text(self) -> str:
        start, end = self.selection()
        content = self.text
        return content[max(0, start) : max(0, end)]

    def insert_text(self, text: str) -> bool:
        return bool(self._cmd(CMD_INSERT_OR_REPLACE, text=str(text)))

    def replace_selection(self, text: str) -> bool:
        return self.insert_text(text)

    def replace_range(self, start: int, end: int, replacement: str) -> bool:
        self.set_selection(start, end)
        return self.insert_text(replacement)

    def replace_all(self, query: str, replacement: str, *, case_sensitive: bool = False) -> int:
        if not query:
            return 0
        content = self.text
        if case_sensitive:
            count = content.count(query)
            if count == 0:
                return 0
            updated = content.replace(query, replacement)
        else:
            pattern = re.compile(re.escape(query), re.IGNORECASE)
            matches = list(pattern.finditer(content))
            count = len(matches)
            if count == 0:
                return 0
            updated = pattern.sub(lambda _m: replacement, content)
        self._cmd(CMD_SET_TEXT, text=updated)
        return count

    def find(
        self,
        query: str,
        *,
        start: int | None = None,
        case_sensitive: bool = False,
        wrap: bool = True,
    ) -> int | None:
        if not query:
            return None
        content = self.text
        origin = max(0, int(start)) if start is not None else 0
        if start is None and self._text_command is not None and self._node_id is not None:
            origin = max(0, self.caret_position)
        origin = min(origin, len(content))
        haystack = content if case_sensitive else content.lower()
        needle = query if case_sensitive else query.lower()
        idx = haystack.find(needle, origin)
        if idx < 0 and wrap and origin > 0:
            idx = haystack.find(needle, 0, origin)
        if idx < 0:
            return None
        self.set_selection(idx, idx + len(query))
        return idx


class CodeEditor(TextArea):
    """Lightweight monospace code editing preset built on ``TextArea``.

    Provides monospace font, tab indentation, soft-wrap opt-in and native editing
    commands. It does not include syntax highlighting or language services.
    """

    def __init__(
        self,
        value: str | Signal[str] = "",
        *,
        indent_width: int = 4,
        word_wrap: bool = False,
        line_height: float | None = None,
        font_family: str | None = None,
        font_size: float = 13.0,
        height: Any = 200.0,
        **kwargs: Any,
    ) -> None:
        if font_family is None:
            font_family = "Menlo" if sys.platform == "darwin" else "Consolas"
        tab_width = kwargs.pop("tab_width", indent_width)
        tab_indent = kwargs.pop("tab_indent", True)
        super().__init__(
            value,
            font_family=font_family,
            font_size=font_size,
            tab_width=tab_width,
            tab_indent=tab_indent,
            word_wrap=word_wrap,
            line_height=line_height,
            height=height,
            **kwargs,
        )
