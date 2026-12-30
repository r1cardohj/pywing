"""Grouped sidebar navigation with search, icon badges and selection binding."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

import pywing.ui.protocol as p
from pywing.ui.elements import Column, Element, Icon, Row, Scroll, Text
from pywing.ui.search import SearchField
from pywing.ui.signal import Signal, combine
from pywing.ui.structure import For
from pywing.ui.theme import themed

_KEY_UP = 38
_KEY_DOWN = 40
_KEY_HOME = 36
_KEY_END = 35

_KNOWN_ICONS = {
    "check", "chevron-down", "chevron-up", "chevron-left", "chevron-right", "close", "circle", "dot",
    "radio", "search", "wifi", "bluetooth", "globe", "network", "battery", "gear",
    "general", "settings", "sun", "brightness", "moon", "focus", "display", "sound",
    "speaker", "bell", "notifications", "lock", "person", "user", "menu", "list",
    "wallpaper", "image", "accessibility", "hourglass", "time", "info", "drive", "storage",
}


def _normalize_item(item: Any) -> dict[str, Any]:
    if isinstance(item, dict):
        key = item["key"] if "key" in item else item["value"]
        return {
            "key": key,
            "label": str(item.get("label", key)),
            "icon": item.get("icon"),
            "color": item.get("color", item.get("icon_color", "#8e8e93")),
            "group": item.get("group", item.get("section")),
            "enabled": bool(item.get("enabled", True)),
            "badge": item.get("badge"),
            "trailing": item.get("trailing"),
            "chevron": bool(item.get("chevron", False)),
        }
    if isinstance(item, (tuple, list)):
        if len(item) < 2:
            raise ValueError("sidebar item tuple must be (key, label[, icon[, group]])")
        return {
            "key": item[0],
            "label": str(item[1]),
            "icon": item[2] if len(item) > 2 else None,
            "color": "#8e8e93",
            "group": item[3] if len(item) > 3 else None,
            "enabled": True,
            "badge": None,
            "trailing": None,
            "chevron": False,
        }
    return {
        "key": item,
        "label": str(item),
        "icon": None,
        "color": "#8e8e93",
        "group": None,
        "enabled": True,
        "badge": None,
        "trailing": None,
        "chevron": False,
    }


class Sidebar(Column):
    """macOS System Settings-style sidebar with optional search and group headers."""

    def __init__(
        self,
        items: Iterable[Any],
        value: Signal[Any] | Any = None,
        *,
        on_change: Callable[[Any], Any] | None = None,
        searchable: bool = False,
        search_placeholder: str = "搜索",
        placeholder: str | None = None,
        header: Element | None = None,
        footer: Element | None = None,
        width: float = 232.0,
        height: Any = "fill",
        accent: str = "#007aff",
        font_size: float = 13.0,
        item_height: float = 32.0,
        item_spacing: float = 1.5,
        badge_size: float = 20.0,
        icon_badges: bool = True,
        top_padding: float = 48.0,
        padding: Any = None,
        background: Any = None,
        enabled: Any = True,
    ) -> None:
        self._items = [_normalize_item(it) for it in items]
        enabled_keys = [it["key"] for it in self._items if it["enabled"]]
        initial = value if isinstance(value, Signal) else Signal(
            (enabled_keys[0] if enabled_keys else None) if value is None else value
        )
        self.value_signal = initial
        self._on_change = on_change
        self._accent = accent
        self._item_height = float(item_height)
        self._item_spacing = float(item_spacing)
        self._badge_size = float(badge_size)
        self._icon_badges = bool(icon_badges)
        self._font_size = float(font_size)
        self.query_signal = Signal("")
        self._placeholder = placeholder if placeholder is not None else search_placeholder

        self.search: SearchField | None = (
            SearchField(
                self.query_signal,
                placeholder=self._placeholder,
                height=28.0,
                width="fill",
            )
            if searchable
            else None
        )

        self._filtered_binding = self.query_signal.map(self._entries_for_query)
        self.list_for = For(
            self._filtered_binding,
            key=lambda entry: entry["_id"],
            child=self._render_entry,
        )
        self.list_scroll = Scroll(
            self.list_for,
            width="fill",
            height="fill",
            flex_grow=1,
            show_scrollbar=True,
        )

        resolved_pad = (
            padding
            if padding is not None
            else p.Insets(10.0, float(top_padding), 10.0, 12.0)
        )
        children: list[Element] = []
        if self.search is not None:
            children.append(self.search)
        if header is not None:
            children.append(header)
        children.append(self.list_scroll)
        if footer is not None:
            children.append(footer)

        super().__init__(
            *children,
            width=width,
            height=height,
            padding=resolved_pad,
            gap=0.0,
            align="stretch",
            background=background,
            role="sidebar",
            enabled=enabled,
        )
        self._property(p.PROP_ROLE, "list")
        self._property(p.PROP_TEXT, "")

        self._enabled_indices = [i for i, it in enumerate(self._items) if it["enabled"]]

    def _entries_for_query(self, query: str) -> list[dict[str, Any]]:
        q = str(query or "").strip().lower()
        entries: list[dict[str, Any]] = []
        last_group = object()
        for it in self._items:
            if q and q not in it["label"].lower():
                continue
            group = it["group"]
            if group is not None and group != last_group:
                entries.append({"_kind": "header", "_id": ("header", group), "text": str(group)})
            last_group = group
            item_entry = dict(it)
            item_entry["_kind"] = "item"
            item_entry["_id"] = ("item", it["key"])
            entries.append(item_entry)
        return entries

    def _select_item(self, key: Any) -> bool:
        changed = self.value_signal.value != key
        self.value_signal.set(key)
        if changed and self._on_change is not None:
            self._on_change(key)
        return True

    def _handle_key(self, event: Any) -> bool:
        key = int(getattr(event, "key", 0) or 0)
        if key not in (_KEY_UP, _KEY_DOWN, _KEY_HOME, _KEY_END):
            return False
        q = self.query_signal.value
        visible_enabled = [
            it["key"]
            for it in self._items
            if it["enabled"] and (not q or q in it["label"].lower())
        ]
        if not visible_enabled:
            return False
        cur = self.value_signal.value
        if key == _KEY_HOME:
            next_key = visible_enabled[0]
        elif key == _KEY_END:
            next_key = visible_enabled[-1]
        else:
            pos = visible_enabled.index(cur) if cur in visible_enabled else -1
            next_pos = (pos + (1 if key == _KEY_DOWN else -1)) % len(visible_enabled)
            next_key = visible_enabled[next_pos]
        return self._select_item(next_key)

    def _build_badge(self, icon: Any, color: str) -> Element | None:
        if isinstance(icon, Element):
            return icon
        if icon is None:
            return None
        icon_str = str(icon)
        size = self._badge_size
        inner: Element
        if icon_str in _KNOWN_ICONS:
            inner = Icon(icon_str, size=size * 0.64, color="#ffffff", flex_shrink=0)
        else:
            inner = Text(
                icon_str[:1],
                font_size=size * 0.58,
                font_weight=600,
                color="#ffffff",
                wrap=False,
            )
        return Column(
            inner,
            width=size,
            height=size,
            radius=size * 0.26,
            background=color,
            align="center",
            justify="center",
            flex_shrink=0,
        )

    def _render_entry(self, entry: dict[str, Any]) -> Element:
        if entry["_kind"] == "header":
            return Text(
                entry["text"],
                font_size=11.0,
                font_weight=600,
                color=themed("#6e6e73", "#9a9aa2"),
                wrap=False,
                margin=(8, 12, 0, 4),
            )

        key = entry["key"]
        item_enabled = bool(entry["enabled"])
        selected_binding = self.value_signal.map(lambda v, k=key: v == k)
        bg_binding = selected_binding.map(
            lambda on: self._accent if on else "#00000000"
        )
        hover_binding = selected_binding.map(
            lambda on: self._accent if on else "#0000000d"
        )

        label = Text(
            entry["label"],
            font_size=self._font_size,
            font_weight=selected_binding.map(lambda on: 600 if on else 400),
            color=combine(selected_binding, themed("#1d1d1f", "#f5f5f7"), lambda on, tc: "#ffffff" if on else tc),
            wrap=False,
            ellipsis=True,
            flex_grow=1,
        )

        right_children: list[Element] = []
        if entry.get("badge") is not None:
            right_children.append(
                Column(
                    Text(str(entry["badge"]), font_size=11.0, font_weight=600, color="#ffffff", wrap=False),
                    background="#ff3b30",
                    radius=9.0,
                    height=18.0,
                    padding=(6, 0),
                    align="center",
                    justify="center",
                    flex_shrink=0,
                )
            )
        elif entry.get("trailing") is not None:
            trailing = entry["trailing"]
            right_children.append(
                trailing if isinstance(trailing, Element) else Text(
                    str(trailing), font_size=12.0, color="#86868b", wrap=False, flex_shrink=0
                )
            )
        if entry.get("chevron"):
            right_children.append(
                Icon("chevron-right", size=11.0, color="#86868b", flex_shrink=0)
            )

        row_children: list[Element] = []
        badge = self._build_badge(entry.get("icon"), str(entry.get("color", "#8e8e93")))
        if badge is not None and self._icon_badges:
            row_children.append(badge)
        row_children.append(label)
        row_children.extend(right_children)

        text_col = label

        def choose(k: Any = key) -> bool:
            return self._select_item(k)

        row = Row(
            *row_children,
            width="fill",
            height=self._item_height,
            padding=(9, 0),
            gap=8.0 if badge is not None and self._icon_badges else 0.0,
            align="center",
            justify="space-between" if right_children else "start",
            radius=8.0,
            background=bg_binding,
            hover_background=hover_binding,
            cursor="pointer" if item_enabled else "default",
            focusable=True,
            role="option",
            selected=selected_binding,
            enabled=item_enabled,
            on_click=choose,
            on_key=self._handle_key,
        )
        row._property(p.PROP_MARGIN, p.Insets(0.0, 0.0, 0.0, self._item_spacing))
        row._property(p.PROP_TEXT, entry["label"])
        row.sidebar_key = key
        row.sidebar_label_text = text_col
        return row
