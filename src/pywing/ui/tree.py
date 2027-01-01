"""Hierarchical tree view backed by native virtualized rows."""

from __future__ import annotations

import time
from collections.abc import Callable, Hashable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pywing.ui.elements import Column, Element, Icon, Row, Text
from pywing.ui.signal import Signal, combine
from pywing.ui.structure import VirtualList
from pywing.ui.theme import current_theme, is_dark_theme, themed

_KEY_LEFT = 37
_KEY_UP = 38
_KEY_RIGHT = 39
_KEY_DOWN = 40
_DOUBLE_CLICK_SECONDS = 0.45


class TreeNode:
    """A tree node with a label, stable key, children, and arbitrary user data."""

    def __init__(
        self,
        label: str,
        *,
        key: Hashable | None = None,
        children: Sequence[TreeNode | Mapping[str, Any]] = (),
        data: Any = None,
        expanded: bool = False,
    ) -> None:
        self.label = str(label)
        self.key = key
        self.data = data
        self.expanded = bool(expanded)
        self.children: list[TreeNode] = [
            child if isinstance(child, TreeNode) else TreeNode.from_value(child)
            for child in children
        ]

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> TreeNode:
        data = value["data"] if "data" in value else value
        return cls(
            str(value.get("label", "")),
            key=value.get("key"),
            children=value.get("children") or (),
            data=data,
            expanded=bool(value.get("expanded", False)),
        )

    @classmethod
    def from_value(cls, value: TreeNode | Mapping[str, Any]) -> TreeNode:
        if isinstance(value, TreeNode):
            return value
        if isinstance(value, Mapping):
            return cls.from_dict(value)
        raise TypeError("TreeNode must be a TreeNode or Mapping")

    def __repr__(self) -> str:
        return f"TreeNode(label={self.label!r}, key={self.key!r})"


@dataclass(frozen=True)
class TreeViewRow:
    node: TreeNode
    depth: int
    has_children: bool
    expanded: bool

    @property
    def key(self) -> Hashable | None:
        return self.node.key


class TreeView(Column):
    """Qt-like tree view with expandable rows, selection, and keyboard navigation."""

    def __init__(
        self,
        nodes: Sequence[TreeNode | Mapping[str, Any]],
        *,
        row_height: float = 32.0,
        indent: float = 20.0,
        height: Any = 300.0,
        width: Any = "fill",
        expand_all: bool = True,
        on_select: Callable[[TreeNode], Any] | None = None,
        on_activate: Callable[[TreeNode], Any] | None = None,
        selected_key: Signal | Hashable | None = None,
        overscan: int = 4,
        enabled: Any = True,
        visible: Any = True,
        padding: Any = 0,
        background: Any = None,
    ) -> None:
        if row_height <= 0 or indent < 0:
            raise ValueError("TreeView row_height must be > 0 and indent must be >= 0")
        self.row_height = float(row_height)
        self._row_height = self.row_height
        self.indent = float(indent)
        self.expand_all_on_init = bool(expand_all)
        self._on_select = on_select
        self._on_activate = on_activate
        self._last_click: dict[Hashable, float] = {}
        self.nodes: list[TreeNode] = [
            TreeNode.from_value(node) for node in (nodes or ())
        ]

        initial_expanded: set[Hashable] = set()
        self._node_by_key: dict[Hashable, TreeNode] = {}
        self._parent_by_key: dict[Hashable, Hashable | None] = {}
        self._index_tree(self.nodes, parent_key=None, prefix="", expanded=initial_expanded)
        self.expanded_keys: Signal[set[Hashable]] = Signal(initial_expanded)
        self.selected_key: Signal[Hashable | None] = (
            selected_key if isinstance(selected_key, Signal) else Signal(selected_key)
        )
        self._flat_signal: Signal[list[TreeViewRow]] = Signal(self._compute_flat())
        self.list = VirtualList(
            items=self._flat_signal,
            item_height=self._row_height,
            child=self._render_row,
            item_gap=0.0,
            overscan=int(overscan),
            width="fill",
            height="fill",
            flex_grow=1.0,
            role="tree",
        )
        super().__init__(
            self.list,
            width=width,
            height=height,
            padding=padding,
            gap=0,
            background=background if background is not None else themed("#ffffff", "#0f172a"),
            enabled=enabled,
            visible=visible,
            on_key=self._on_tree_key,
        )
        self._expanded_unsub = self.expanded_keys._subscribe(
            lambda _keys: self._refresh_flat()
        )
        self._selected_unsub = self.selected_key._subscribe(self._notify_selection)

    def _index_tree(
        self,
        nodes: list[TreeNode],
        *,
        parent_key: Hashable | None,
        prefix: str,
        expanded: set[Hashable],
        depth: int = 0,
    ) -> None:
        for index, node in enumerate(nodes):
            path = f"{prefix}/{index}" if prefix else str(index)
            if node.key is None:
                node.key = path
            key = node.key
            if key not in self._node_by_key:
                self._node_by_key[key] = node
                self._parent_by_key[key] = parent_key
            if node.children and (self.expand_all_on_init or node.expanded):
                expanded.add(key)
            self._index_tree(
                node.children,
                parent_key=key,
                prefix=path,
                expanded=expanded,
                depth=depth + 1,
            )

    def _compute_flat(self) -> list[TreeViewRow]:
        expanded = self.expanded_keys.value
        flat: list[TreeViewRow] = []

        def walk(nodes: list[TreeNode], depth: int) -> None:
            for node in nodes:
                has_children = bool(node.children)
                is_expanded = has_children and node.key in expanded
                flat.append(TreeViewRow(node, depth, has_children, is_expanded))
                if is_expanded:
                    walk(node.children, depth + 1)

        walk(self.nodes, 0)
        return flat

    def _refresh_flat(self) -> None:
        self._flat_signal.set(self._compute_flat())

    def _find_node(self, key: Hashable) -> TreeNode | None:
        found = self._node_by_key.get(key)
        if found is not None:
            return found
        for node in self._walk_all():
            if node.key == key:
                return node
        return None

    def _walk_all(self) -> list[TreeNode]:
        result: list[TreeNode] = []

        def walk(nodes: list[TreeNode]) -> None:
            for node in nodes:
                result.append(node)
                walk(node.children)

        walk(self.nodes)
        return result

    @property
    def visible_count(self) -> int:
        return len(self._flat_signal.value)

    @property
    def visible_nodes(self) -> list[TreeNode]:
        return [item.node for item in self._flat_signal.value]

    @property
    def selected_node(self) -> TreeNode | None:
        key = self.selected_key.value
        return None if key is None else self._find_node(key)

    def set_selected(self, key: Hashable | None) -> None:
        if key is not None and self._find_node(key) is None:
            return
        self.selected_key.set(key)

    def toggle(self, key: Hashable) -> None:
        node = self._find_node(key)
        if node is None or not node.children:
            return
        updated = set(self.expanded_keys.value)
        if key in updated:
            updated.discard(key)
        else:
            updated.add(key)
        self.expanded_keys.set(updated)

    def expand(self, key: Hashable) -> None:
        node = self._find_node(key)
        if node is None or not node.children:
            return
        updated = set(self.expanded_keys.value)
        if key not in updated:
            updated.add(key)
            self.expanded_keys.set(updated)

    def collapse(self, key: Hashable) -> None:
        updated = set(self.expanded_keys.value)
        if key in updated:
            updated.discard(key)
            self.expanded_keys.set(updated)

    def expand_all(self) -> None:
        self.expanded_keys.set({
            node.key for node in self._walk_all() if node.children
        })

    def collapse_all(self) -> None:
        self.expanded_keys.set(set())

    def activate(self, key: Hashable) -> None:
        node = self._find_node(key)
        if node is None:
            return
        self.set_selected(node.key)
        if node.children:
            self.toggle(node.key)
        if self._on_activate is not None:
            self._on_activate(node)

    def _notify_selection(self, key: Hashable | None) -> None:
        if self._on_select is None or key is None:
            return
        node = self._find_node(key)
        if node is not None:
            self._on_select(node)

    def _on_tree_key(self, event: Any) -> bool:
        key = int(getattr(event, "key", 0) or 0)
        flat = self._flat_signal.value
        if not flat:
            return False
        selected = self.selected_key.value
        position = next(
            (i for i, item in enumerate(flat) if item.node.key == selected),
            -1,
        )
        if key in (_KEY_UP, _KEY_DOWN):
            if position < 0:
                target = 0 if key == _KEY_DOWN else len(flat) - 1
            else:
                target = min(len(flat) - 1, max(0, position + (1 if key == _KEY_DOWN else -1)))
            self.set_selected(flat[target].node.key)
            return True
        if position < 0:
            return False
        current = flat[position]
        if key == _KEY_LEFT:
            if current.expanded:
                self.collapse(current.node.key)
            else:
                parent_key = self._parent_by_key.get(current.node.key)
                if parent_key is not None:
                    self.set_selected(parent_key)
            return True
        if key == _KEY_RIGHT:
            if current.has_children and not current.expanded:
                self.expand(current.node.key)
            elif current.has_children:
                self.set_selected(current.node.children[0].key)
            return True
        return False

    def _on_row_pointer(self, node: TreeNode, event: Any) -> bool:
        if getattr(event, "phase", None) != "down":
            return False
        if getattr(event, "button", 1) not in (0, 1):
            return False
        self.set_selected(node.key)
        return False

    def _on_label_pointer(self, node: TreeNode, event: Any) -> bool:
        if getattr(event, "phase", None) != "down":
            return False
        key = node.key
        if key is None:
            return False
        now = time.monotonic()
        last = self._last_click.get(key)
        self._last_click[key] = now
        if last is not None and now - last <= _DOUBLE_CLICK_SECONDS:
            self._last_click.pop(key, None)
            self.activate(key)
        return False

    def _render_row(self, item: TreeViewRow) -> Row:
        node = item.node
        key = node.key

        def row_bg(selected: Any, theme: Any, k: Any = key) -> str:
            dark = is_dark_theme(theme)
            if selected == k:
                return "#1e3a8a" if dark else "#dbeafe"
            return "#0f172a" if dark else "#ffffff"

        bg = combine(self.selected_key, current_theme, row_bg)
        toggle_content: Element
        if item.has_children:
            toggle_content = Icon(
                "chevron-down" if item.expanded else "chevron-right",
                size=12,
                color=themed("#475569", "#94a3b8"),
            )
        else:
            toggle_content = Text("", font_size=12, width=12)
        toggle_box = Column(
            toggle_content,
            width=26.0,
            height=self._row_height,
            flex_grow=0.0,
            flex_shrink=0.0,
            align="center",
            justify="center",
            role="tree-toggle",
            on_click=(lambda k=key: self.toggle(k)) if item.has_children else None,
        )
        label = Text(
            node.label,
            font_size=14,
            width="fill",
            flex_grow=1.0,
            wrap=False,
            valign="center",
            color=themed("#0f172a", "#e2e8f0"),
            on_pointer=lambda event, n=node: self._on_label_pointer(n, event),
        )
        return Row(
            [
                Column(
                    width=float(item.depth * self.indent),
                    height=self._row_height,
                    flex_grow=0.0,
                    flex_shrink=0.0,
                ),
                toggle_box,
                label,
            ],
            width="fill",
            height=self._row_height,
            align="center",
            gap=0,
            padding=0,
            background=bg,
            role="treeitem",
            focusable=True,
            on_pointer=lambda event, n=node: self._on_row_pointer(n, event),
        )
