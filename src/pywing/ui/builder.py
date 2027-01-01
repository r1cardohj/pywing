from __future__ import annotations

import itertools
import threading
from collections.abc import Callable, Hashable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from pywing.ui import protocol as p
from pywing.ui.async_bridge import schedule_awaitable
from pywing.ui.elements import Element
from pywing.ui.events import KeyEvent, PointerEvent, ScrollEvent, UiEvent
from pywing.ui.native import FEEDBACK_NEEDS_FRAME
from pywing.ui.protocol import Transaction
from pywing.ui.shortcuts import ShortcutRouter
from pywing.ui.signal import as_binding
from pywing.ui.structure import Branch, For, Show, VirtualList
from pywing.ui.view import NativeView


@dataclass
class _ShowState:
    element: Show
    child: int | None = None
    branch: bool = False


@dataclass
class _ForState:
    element: For[Any]
    rows: dict[Hashable, int]
    items: dict[Hashable, Any]


@dataclass
class _VirtualState:
    element: VirtualList[Any]
    items: tuple[Any, ...]
    rows: dict[int, int]
    item_values: dict[int, Any]
    start: int = 0
    end: int = 0


def _pass_through_key_handler(_event: Any) -> bool:
    return False


class UiBuilder:
    """Connects declarative elements and signals to a native UI context."""

    def __init__(
        self,
        native: Any,
        *,
        post: Callable[[Callable[[], Any]], Any],
        changed: Callable[[], None],
    ) -> None:
        self._native = native
        self._post = post
        self._changed = changed
        self._ids = itertools.count(p.ROOT_ID + 1)
        self._elements: dict[int, Element] = {}
        self._child_nodes: dict[int, list[int]] = {}
        self._structures: dict[int, _ShowState | _ForState] = {}
        self._virtuals: dict[int, _VirtualState] = {}
        self._anchor_targets: dict[int, Any] = {}
        self._anchor_ids: dict[int, int] = {}
        self._property_subscriptions: dict[tuple[int, int], Callable[[], None]] = {}
        self._subscribed_bindings: dict[tuple[int, int], Any] = {}
        self._structure_subscriptions: dict[int, Callable[[], None]] = {}
        self._pending_subscriptions: list[Callable[[], None]] = []
        self._closed = False
        self._in_engine_value_change = False
        self._engine_change_node: int | None = None
        self._batch_lock = threading.RLock()
        self._batch_depth = 0
        self._pending_binding_updates: dict[tuple[int, int], Any] = {}
        self._binding_flush_scheduled = False
        self._theme_subscription: Any = None
        self.shortcuts = ShortcutRouter(on_change=self._on_shortcuts_changed)
        self._key_filters: list[Callable[[KeyEvent], bool]] = []
        self._needs_root_key_mask = False
        self._root_node: int | None = None
        self._root_element: Element | None = None
        self._root_injected_key_handler = False
        self._last_key_filter_sequence: int | None = None
        self._last_key_filter_handled = False

    @contextmanager
    def batch(self) -> Iterator[None]:
        with self._batch_lock:
            self._batch_depth += 1
        try:
            yield
        finally:
            should_flush = False
            with self._batch_lock:
                self._batch_depth -= 1
                if (
                    self._batch_depth == 0
                    and self._pending_binding_updates
                    and not self._binding_flush_scheduled
                    and not self._closed
                ):
                    self._binding_flush_scheduled = True
                    should_flush = True
            if should_flush:
                self._schedule_binding_flush()

    def _schedule_binding_flush(self) -> None:
        try:
            self._post(self._flush_binding_updates)
        except Exception:
            with self._batch_lock:
                self._binding_flush_scheduled = False
            raise

    def set_theme(self, theme: Any) -> None:
        from pywing.ui.theme import set_current_theme

        with self.batch():
            post_theme = getattr(self._native, "post_theme", None)
            if callable(post_theme):
                post_theme(theme)
            else:
                setter = getattr(self._native, "set_theme", None)
                if callable(setter):
                    setter(theme)
            set_current_theme(theme)

    def attach(self, view: NativeView) -> None:
        set_theme = getattr(self._native, "set_theme", None)
        post_theme = getattr(self._native, "post_theme", None)
        if view.theme is not None and (callable(set_theme) or callable(post_theme)):
            binding = as_binding(view.theme)
            if binding is not None:
                self.set_theme(binding.value)
                self._theme_subscription = binding.subscribe(
                    lambda _value: self._post(
                        lambda: self.set_theme(binding.value)
                    )
                )
            else:
                self.set_theme(view.theme)
        transaction = Transaction()
        self._root_element = view.build()
        self._root_node = None
        self._sync_root_key_mask()
        root = self._build(self._root_element, transaction)
        self._root_node = root
        transaction.set_root_child(root)
        self._commit(transaction)

    def add_key_filter(self, callback: Callable[[KeyEvent], bool]) -> Callable[[], None]:
        if not callable(callback):
            raise TypeError("key filter must be callable")
        self._key_filters.append(callback)
        self._sync_root_key_mask()

        def unsubscribe() -> None:
            for index, item in enumerate(self._key_filters):
                if item is callback:
                    del self._key_filters[index]
                    self._sync_root_key_mask()
                    break

        return unsubscribe

    def _root_key_mask_required(self) -> bool:
        return len(self.shortcuts) > 0 or bool(self._key_filters)

    def _on_shortcuts_changed(self) -> None:
        if not self._closed:
            self._sync_root_key_mask()

    def _sync_root_key_mask(self) -> None:
        self._needs_root_key_mask = self._root_key_mask_required()
        element = self._root_element
        if element is None:
            return
        if self._needs_root_key_mask and "key" not in element.handlers:
            element.handlers["key"] = _pass_through_key_handler
            self._root_injected_key_handler = True
        elif (
            not self._needs_root_key_mask
            and self._root_injected_key_handler
            and element.handlers.get("key") is _pass_through_key_handler
        ):
            del element.handlers["key"]
            self._root_injected_key_handler = False
        if self._root_node is not None and not self._closed:
            transaction = Transaction()
            transaction.set_event_mask(self._root_node, element.event_mask)
            self._commit(transaction)

    def _build(self, element: Element, transaction: Transaction) -> int:
        node = next(self._ids)
        element._node_id = node
        element._text_command = getattr(self._native, "text_command", None)
        bounds_lookup = getattr(self._native, "node_bounds", None)
        if callable(bounds_lookup):
            element._bounds_lookup = bounds_lookup
        self._elements[node] = element
        self._child_nodes[node] = []
        if getattr(element, "_anchor_target", None) is not None:
            self._anchor_targets[node] = element._anchor_target
        transaction.create_node(node, element.kind)
        for prop, value in element.properties.items():
            transaction.set_property(node, prop, value)
        if element.event_mask:
            transaction.set_event_mask(node, element.event_mask)
        for prop, binding in element.bindings.items():
            self._pending_subscriptions.append(
                lambda node=node, prop=prop, binding=binding: self._subscribe_property(
                    node, prop, binding
                )
            )

        if isinstance(element, VirtualList):
            values = element.values
            state = _VirtualState(element=element, items=values, rows={}, item_values={})
            self._virtuals[node] = state
            height_prop = element.properties.get(p.PROP_HEIGHT)
            if getattr(height_prop, "kind", None) == p.LengthKind.POINTS:
                est = int(height_prop.value // element.item_height) + element.overscan + 2
            else:
                est = 24
            initial_end = min(len(values), max(1, est)) if values else 0
            row_nodes, _ = self._materialize_virtual(node, state, 0, initial_end, transaction)
            self._child_nodes[node] = row_nodes
            transaction.set_children(node, row_nodes)
            if element.items is not None:
                self._pending_subscriptions.append(
                    lambda node=node, binding=element.items: self._subscribe_virtual_items(node, binding)
                )
        elif isinstance(element, Show):
            state = _ShowState(element, branch=bool(element.visible))
            self._structures[node] = state
            branch = self._show_branch(element)
            if branch is not None:
                state.child = self._build(branch, transaction)
                self._child_nodes[node] = [state.child]
                transaction.set_children(node, [state.child])
            self._pending_subscriptions.append(lambda node=node: self._subscribe_structure(node))
        elif isinstance(element, For):
            rows: dict[Hashable, int] = {}
            row_items: dict[Hashable, Any] = {}
            children: list[int] = []
            for key, item, child in self._for_specs(element):
                child_node = self._build(child, transaction)
                rows[key] = child_node
                row_items[key] = item
                children.append(child_node)
            self._structures[node] = _ForState(element, rows, row_items)
            self._child_nodes[node] = children
            if children:
                transaction.set_children(node, children)
            self._pending_subscriptions.append(lambda node=node: self._subscribe_structure(node))
        else:
            children = [self._build(child, transaction) for child in element.children]
            self._child_nodes[node] = children
            if children:
                transaction.set_children(node, children)
        return node

    @staticmethod
    def _show_branch(element: Show) -> Element | None:
        branch = element.when_true if element.visible else element.when_false
        return UiBuilder._resolve_branch(branch)

    @staticmethod
    def _resolve_branch(branch: Branch) -> Element | None:
        value = branch() if callable(branch) and not isinstance(branch, Element) else branch
        if value is not None and not isinstance(value, Element):
            raise TypeError("Show branches must return an Element or None")
        return value

    @staticmethod
    def _for_specs(element: For[Any]) -> list[tuple[Hashable, Any, Element]]:
        specs: list[tuple[Hashable, Any, Element]] = []
        seen: set[Hashable] = set()
        for item in element.values:
            key = element.key(item)
            if key in seen:
                raise ValueError(f"duplicate For key: {key!r}")
            seen.add(key)
            child = element.child(item)
            if not isinstance(child, Element):
                raise TypeError("For child must return an Element")
            specs.append((key, item, child))
        return specs

    def _subscribe_property(self, node: int, prop: int, binding: Any) -> None:
        if self._closed or node not in self._elements:
            return
        self._unsubscribe_property(node, prop)

        def changed(_value: Any) -> None:
            if (
                self._in_engine_value_change
                and node == self._engine_change_node
                and prop in (
                    p.PROP_TEXT,
                    p.PROP_SLIDER_VALUE,
                    p.PROP_NUMERIC_VALUE,
                )
            ):
                if node in self._elements:
                    self._elements[node].properties[prop] = binding.value
                return
            should_flush = False
            with self._batch_lock:
                if self._closed:
                    return
                self._pending_binding_updates[(node, prop)] = binding
                if self._batch_depth > 0 or self._binding_flush_scheduled:
                    return
                self._binding_flush_scheduled = True
                should_flush = True
            if should_flush:
                self._schedule_binding_flush()

        self._subscribed_bindings[node, prop] = binding
        self._property_subscriptions[node, prop] = binding.subscribe(changed)

    def _flush_binding_updates(self) -> None:
        with self._batch_lock:
            self._binding_flush_scheduled = False
            pending = self._pending_binding_updates
            self._pending_binding_updates = {}
        if self._closed or not pending:
            return
        sentinel = object()
        transaction = Transaction()
        count = 0
        for (node, prop), binding in pending.items():
            if self._closed:
                break
            element = self._elements.get(node)
            if element is None:
                continue
            if self._subscribed_bindings.get((node, prop)) is not binding:
                continue
            value = binding.value
            current = element.properties.get(prop, sentinel)
            if current is not sentinel and current == value:
                continue
            transaction.set_property(node, prop, value)
            element.properties[prop] = value
            count += 1
        if count:
            self._commit(transaction)

    def _unsubscribe_property(self, node: int, prop: int) -> None:
        self._subscribed_bindings.pop((node, prop), None)
        unsubscribe = self._property_subscriptions.pop((node, prop), None)
        if unsubscribe is not None:
            unsubscribe()

    def _subscribe_structure(self, node: int) -> None:
        if self._closed:
            return
        state = self._structures.get(node)
        if state is None:
            return
        if isinstance(state, _ShowState):
            binding = state.element.condition
            update = self._update_show
        else:
            binding = state.element.items
            update = self._update_for
        if binding is None:
            return

        def changed(_value: Any) -> None:
            self._post(lambda: update(node))

        self._structure_subscriptions[node] = binding.subscribe(changed)

    def _update_binding(self, node: int, prop: int, binding: Any) -> None:
        if self._closed or node not in self._elements:
            return
        transaction = Transaction()
        transaction.set_property(node, prop, binding.value)
        self._commit(transaction)
        element = self._elements.get(node)
        if element is not None:
            element.properties[prop] = binding.value

    def _update_show(self, node: int) -> None:
        if self._closed:
            return
        state = self._structures.get(node)
        if not isinstance(state, _ShowState):
            return
        branch_now = bool(state.element.visible)
        if branch_now == state.branch:
            return
        state.branch = branch_now
        transaction = Transaction()
        disposed: list[int] = []
        if state.child is not None:
            transaction.destroy_node(state.child)
            disposed.append(state.child)
        branch = self._show_branch(state.element)
        state.child = self._build(branch, transaction) if branch is not None else None
        children = [state.child] if state.child is not None else []
        self._child_nodes[node] = children
        transaction.set_children(node, children)
        self._commit(transaction, disposed)

    def _update_for(self, node: int) -> None:
        if self._closed:
            return
        state = self._structures.get(node)
        if not isinstance(state, _ForState):
            return
        specs = self._for_specs(state.element)
        transaction = Transaction()
        disposed: list[int] = []
        old_rows = state.rows
        old_items = state.items
        new_rows: dict[Hashable, int] = {}
        new_items: dict[Hashable, Any] = {}
        children: list[int] = []
        for key, item, child in specs:
            old_node = old_rows.get(key)
            old_element = self._elements.get(old_node) if old_node is not None else None
            if old_node is not None and key in old_items and old_items[key] == item:
                child_node = old_node
            elif old_node is not None and old_element is not None and self._compatible(
                old_element, child
            ):
                disposed.extend(self._reconcile(old_node, child, transaction))
                child_node = old_node
            else:
                if old_node is not None:
                    transaction.destroy_node(old_node)
                    disposed.append(old_node)
                child_node = self._build(child, transaction)
            new_rows[key] = child_node
            new_items[key] = item
            children.append(child_node)
        new_keys = set(new_rows)
        for key, old_node in old_rows.items():
            if key not in new_keys:
                transaction.destroy_node(old_node)
                disposed.append(old_node)
        state.rows = new_rows
        state.items = new_items
        self._child_nodes[node] = children
        transaction.set_children(node, children)
        self._commit(transaction, disposed)

    def _subscribe_virtual_items(self, node: int, binding: Any) -> None:
        if self._closed:
            return
        self._structure_subscriptions[node] = binding.subscribe(
            lambda _value: self._post(lambda: self._refresh_virtual_items(node))
        )

    def _refresh_virtual_items(self, node: int) -> None:
        state = self._virtuals.get(node)
        if state is None or self._closed:
            return
        state.items = state.element.values
        self._update_virtual_range(node, state.start, state.end, refresh_items=True)

    def _materialize_virtual(
        self,
        node: int,
        state: _VirtualState,
        start: int,
        end: int,
        transaction: Transaction,
        *,
        refresh_items: bool = False,
    ) -> tuple[list[int], list[int]]:
        start = max(0, start)
        end = min(len(state.items), max(start, end))
        old_rows = dict(state.rows)
        new_rows: dict[int, int] = {}
        new_item_values: dict[int, Any] = {}
        row_nodes: list[int] = []
        disposed: list[int] = []
        for index in range(start, end):
            item_value = state.items[index]
            new_item_values[index] = item_value
            old_node = old_rows.get(index)
            item_changed = index not in state.item_values or state.item_values[index] != item_value
            if old_node is not None and old_node in self._elements and (not refresh_items or not item_changed):
                child_node = old_node
            else:
                child = state.element.child(item_value)
                if not isinstance(child, Element):
                    raise TypeError("VirtualList child must return an Element")
                old_element = self._elements.get(old_node) if old_node is not None else None
                if (
                    old_node is not None
                    and old_element is not None
                    and self._compatible(old_element, child)
                ):
                    child_node = old_node
                    disposed.extend(self._reconcile(child_node, child, transaction))
                else:
                    child_node = self._build(child, transaction)
            new_rows[index] = child_node
            if self._elements[child_node].properties.get(p.PROP_ITEM_INDEX) != index:
                transaction.set_property(child_node, p.PROP_ITEM_INDEX, index)
                self._elements[child_node].properties[p.PROP_ITEM_INDEX] = index
            row_nodes.append(child_node)
        reused = set(new_rows.values())
        for old_node in old_rows.values():
            if old_node not in reused and old_node in self._elements:
                transaction.destroy_node(old_node)
                disposed.append(old_node)
        state.rows = new_rows
        state.item_values = new_item_values
        state.start, state.end = start, end
        self._child_nodes[node] = row_nodes
        return row_nodes, disposed

    def _update_virtual_range(
        self, node: int, start: int, end: int, *, refresh_items: bool = False
    ) -> None:
        if self._closed:
            return
        state = self._virtuals.get(node)
        if state is None:
            return
        transaction = Transaction()
        row_nodes, disposed = self._materialize_virtual(
            node, state, start, end, transaction, refresh_items=refresh_items
        )
        transaction.set_children(node, row_nodes)
        self._commit(transaction, disposed)

    @staticmethod
    def _compatible(old: Element, new: Element) -> bool:
        if isinstance(old, (Show, For, VirtualList)) or isinstance(
            new, (Show, For, VirtualList)
        ):
            return False
        return type(old) is type(new)

    def _reconcile(
        self, node: int, element: Element, transaction: Transaction
    ) -> list[int]:
        old = self._elements[node]
        element._node_id = node
        element._bounds_lookup = old._bounds_lookup
        element._text_command = getattr(self._native, "text_command", None)
        for prop in old.properties.keys() - element.properties.keys():
            transaction.clear_property(node, prop)
        for prop, value in element.properties.items():
            if prop not in old.properties or old.properties[prop] != value:
                transaction.set_property(node, prop, value)
        for prop in old.bindings.keys() | element.bindings.keys():
            old_binding = old.bindings.get(prop)
            new_binding = element.bindings.get(prop)
            if old_binding is new_binding:
                continue
            self._pending_subscriptions.append(
                lambda node=node, prop=prop, binding=new_binding: self._replace_binding(
                    node, prop, binding
                )
            )
        if old.event_mask != element.event_mask:
            transaction.set_event_mask(node, element.event_mask)

        disposed: list[int] = []
        old_children = self._child_nodes[node]
        children: list[int] = []
        for index, child in enumerate(element.children):
            old_node = old_children[index] if index < len(old_children) else None
            old_element = self._elements.get(old_node) if old_node is not None else None
            if old_node is not None and old_element is not None and self._compatible(
                old_element, child
            ):
                disposed.extend(self._reconcile(old_node, child, transaction))
                child_node = old_node
            else:
                if old_node is not None:
                    transaction.destroy_node(old_node)
                    disposed.append(old_node)
                child_node = self._build(child, transaction)
            children.append(child_node)
        for old_node in old_children[len(element.children) :]:
            transaction.destroy_node(old_node)
            disposed.append(old_node)
        if children != old_children:
            transaction.set_children(node, children)
        self._child_nodes[node] = children
        self._elements[node] = element
        return disposed

    def _replace_binding(self, node: int, prop: int, binding: Any) -> None:
        self._unsubscribe_property(node, prop)
        if binding is not None:
            self._subscribe_property(node, prop, binding)

    def _commit(self, transaction: Transaction, disposed: list[int] | None = None) -> None:
        for overlay_node in list(self._anchor_targets):
            if overlay_node not in self._elements:
                self._anchor_targets.pop(overlay_node, None)
                self._anchor_ids.pop(overlay_node, None)
                continue
            target = self._anchor_targets[overlay_node]
            anchor_id = 0
            if isinstance(target, int) and not isinstance(target, bool):
                anchor_id = target
            elif target is not None:
                for nid, el in self._elements.items():
                    if el is target:
                        anchor_id = nid
                        break
            if self._anchor_ids.get(overlay_node) != anchor_id:
                transaction.set_property(overlay_node, p.PROP_ANCHOR, anchor_id)
                self._anchor_ids[overlay_node] = anchor_id
        result = self._native.apply(transaction.finish())
        for node in disposed or ():
            self._dispose_node(node)
        pending = self._pending_subscriptions
        self._pending_subscriptions = []
        for subscribe in pending:
            subscribe()
        change_flags = getattr(result, "change_flags", None)
        if change_flags is None or (change_flags & FEEDBACK_NEEDS_FRAME):
            self._changed()

    def _dispose_node(self, node: int) -> None:
        for child in self._child_nodes.pop(node, []):
            self._dispose_node(child)
        for subscription_node, prop in list(self._property_subscriptions):
            if subscription_node == node:
                self._unsubscribe_property(node, prop)
        unsubscribe = self._structure_subscriptions.pop(node, None)
        if unsubscribe is not None:
            unsubscribe()
        self._structures.pop(node, None)
        self._virtuals.pop(node, None)
        self._anchor_targets.pop(node, None)
        self._anchor_ids.pop(node, None)
        self._elements.pop(node, None)

    def node_id(self, element: Element) -> int:
        for node, item in self._elements.items():
            if item is element:
                return node
        raise KeyError("element is not attached to this builder")

    def focus(self, target: int | Element) -> None:
        node = target if isinstance(target, int) else self.node_id(target)
        focus_node = getattr(self._native, "focus_node", None)
        if callable(focus_node):
            focus_node(node)

    def dispatch(self, event: UiEvent) -> bool:
        """Deliver an event; return True when the handler stops further bubbling."""
        if self._closed:
            return False
        element = self._elements.get(event.node)
        if element is None:
            return False
        if event.type == p.EventType.VIRTUAL_RANGE:
            self._update_virtual_range(event.node, int(event.detail or 0), int(event.value or 0))
            return False
        if event.type == p.EventType.CLICK:
            handler = element.handlers.get("click")
            if handler is not None:
                result = handler()
                if schedule_awaitable(result):
                    return True
                return bool(result)
            return False
        if event.type == p.EventType.CHANGE:
            is_slider = getattr(element, "kind", None) == p.NodeKind.SLIDER
            if is_slider:
                value: Any = float(event.value or 0.0)
            else:
                value = str(event.value or "")
            value_signal = getattr(element, "value_signal", None)
            if value_signal is not None:
                prev_flag = self._in_engine_value_change
                prev_node = self._engine_change_node
                self._in_engine_value_change = True
                self._engine_change_node = event.node
                try:
                    value_signal.set(value)
                finally:
                    self._in_engine_value_change = prev_flag
                    self._engine_change_node = prev_node
            handler = element.handlers.get("change")
            if handler is not None:
                schedule_awaitable(handler(value))
        elif event.type == p.EventType.SUBMIT:
            handler = element.handlers.get("submit")
            if handler is not None:
                schedule_awaitable(handler())
        elif event.type == p.EventType.FOCUS_CHANGED:
            handler = element.handlers.get("focus" if event.detail else "blur")
            if handler is not None:
                schedule_awaitable(handler())
        elif event.type == p.EventType.KEY:
            raw = int(event.value or 0)
            key_event = KeyEvent(
                key=event.detail,
                modifiers=raw & ~p.MOD_REPEAT,
                repeat=bool(raw & p.MOD_REPEAT),
            )
            # Bubbling delivers one UiEvent per chain node with a shared sequence;
            # evaluate global filters once per physical key press.
            if event.sequence != self._last_key_filter_sequence:
                self._last_key_filter_sequence = event.sequence
                handled = self.shortcuts.handle_key(key_event)
                if not handled:
                    for key_filter in list(self._key_filters):
                        if key_filter(key_event):
                            handled = True
                            break
                self._last_key_filter_handled = handled
            if self._last_key_filter_handled:
                return True
            handler = element.handlers.get("key")
            if handler is not None:
                result = handler(key_event)
                if schedule_awaitable(result):
                    return False
                return bool(result)
        elif event.type == p.EventType.POINTER:
            handler = element.handlers.get("pointer")
            if handler is not None:
                raw = int(event.detail or 0)
                phase = {1: "down", 2: "move", 3: "up", 4: "cancel"}.get(raw & 0xFF, "move")
                pos = event.value
                x = float(getattr(pos, "x", 0.0))
                y = float(getattr(pos, "y", 0.0))
                button = (raw >> 8) & 0xFF
                modifiers = (raw >> 16) & 0xFFFF
                result = handler(PointerEvent(x, y, button, modifiers, phase))
                if schedule_awaitable(result):
                    return False
                return bool(result)
        elif event.type == p.EventType.SCROLL:
            raw = event.value
            x = float(getattr(raw, "x", 0.0))
            y = float(getattr(raw, "y", 0.0))
            scroll_x_signal = getattr(element, "scroll_x_signal", None)
            scroll_y_signal = getattr(element, "scroll_y_signal", None)
            if scroll_x_signal is not None:
                scroll_x_signal.set(x)
            if scroll_y_signal is not None:
                scroll_y_signal.set(y)
            handler = element.handlers.get("scroll")
            if handler is not None:
                schedule_awaitable(handler(ScrollEvent(x, y)))
        return False

    def close(self) -> None:
        self._closed = True
        with self._batch_lock:
            self._pending_binding_updates.clear()
            self._binding_flush_scheduled = False
        self.shortcuts.clear()
        self._key_filters.clear()
        self._root_node = None
        self._root_element = None
        if self._theme_subscription is not None:
            self._theme_subscription()
            self._theme_subscription = None
        for unsubscribe in self._property_subscriptions.values():
            unsubscribe()
        for unsubscribe in self._structure_subscriptions.values():
            unsubscribe()
        self._property_subscriptions.clear()
        self._subscribed_bindings.clear()
        self._structure_subscriptions.clear()
        self._pending_subscriptions.clear()
        self._structures.clear()
        self._virtuals.clear()
        self._anchor_targets.clear()
        self._anchor_ids.clear()
        self._child_nodes.clear()
        self._elements.clear()
