from __future__ import annotations

import itertools
from collections.abc import Callable, Hashable
from dataclasses import dataclass
from typing import Any

from pywing.ui import protocol as p
from pywing.ui.elements import Element
from pywing.ui.events import KeyEvent, ScrollEvent, UiEvent
from pywing.ui.native import FEEDBACK_NEEDS_FRAME
from pywing.ui.protocol import Transaction
from pywing.ui.signal import as_binding
from pywing.ui.structure import Branch, For, Show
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
        self._property_subscriptions: dict[tuple[int, int], Callable[[], None]] = {}
        self._structure_subscriptions: dict[int, Callable[[], None]] = {}
        self._pending_subscriptions: list[Callable[[], None]] = []
        self._closed = False
        self._theme_subscription: Any = None

    def set_theme(self, theme: Any) -> None:
        setter = getattr(self._native, "set_theme", None)
        if callable(setter):
            setter(theme)
            self._changed()

    def attach(self, view: NativeView) -> None:
        set_theme = getattr(self._native, "set_theme", None)
        if view.theme is not None and callable(set_theme):
            binding = as_binding(view.theme)
            if binding is not None:
                set_theme(binding.value)
                self._theme_subscription = binding.subscribe(
                    lambda _value: self._post(
                        lambda: self.set_theme(binding.value)
                    )
                )
            else:
                set_theme(view.theme)
        transaction = Transaction()
        root = self._build(view.build(), transaction)
        transaction.set_root_child(root)
        self._commit(transaction)

    def _build(self, element: Element, transaction: Transaction) -> int:
        node = next(self._ids)
        self._elements[node] = element
        self._child_nodes[node] = []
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

        if isinstance(element, Show):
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
            self._post(lambda: self._update_binding(node, prop, binding))

        self._property_subscriptions[node, prop] = binding.subscribe(changed)

    def _unsubscribe_property(self, node: int, prop: int) -> None:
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

    @staticmethod
    def _compatible(old: Element, new: Element) -> bool:
        if isinstance(old, (Show, For)) or isinstance(new, (Show, For)):
            return False
        return type(old) is type(new)

    def _reconcile(
        self, node: int, element: Element, transaction: Transaction
    ) -> list[int]:
        old = self._elements[node]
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
        self._elements.pop(node, None)

    def dispatch(self, event: UiEvent) -> None:
        if self._closed:
            return
        element = self._elements.get(event.node)
        if element is None:
            return
        if event.type == p.EventType.CLICK:
            handler = element.handlers.get("click")
            if handler is not None:
                handler()
        elif event.type == p.EventType.CHANGE:
            value = str(event.value or "")
            value_signal = getattr(element, "value_signal", None)
            if value_signal is not None:
                value_signal.set(value)
            handler = element.handlers.get("change")
            if handler is not None:
                handler(value)
        elif event.type == p.EventType.SUBMIT:
            handler = element.handlers.get("submit")
            if handler is not None:
                handler()
        elif event.type == p.EventType.FOCUS_CHANGED:
            handler = element.handlers.get("focus" if event.detail else "blur")
            if handler is not None:
                handler()
        elif event.type == p.EventType.KEY:
            handler = element.handlers.get("key")
            if handler is not None:
                raw = int(event.value or 0)
                handler(
                    KeyEvent(
                        key=event.detail,
                        modifiers=raw & ~p.MOD_REPEAT,
                        repeat=bool(raw & p.MOD_REPEAT),
                    )
                )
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
                handler(ScrollEvent(x, y))

    def close(self) -> None:
        self._closed = True
        if self._theme_subscription is not None:
            self._theme_subscription()
            self._theme_subscription = None
        for unsubscribe in self._property_subscriptions.values():
            unsubscribe()
        for unsubscribe in self._structure_subscriptions.values():
            unsubscribe()
        self._property_subscriptions.clear()
        self._structure_subscriptions.clear()
        self._pending_subscriptions.clear()
        self._structures.clear()
        self._child_nodes.clear()
        self._elements.clear()
