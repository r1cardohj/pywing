"""Lightweight stack-based page router for native view trees."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pywing.ui.protocol as p
from pywing.ui.elements import Column, Element
from pywing.ui.events import KeyEvent
from pywing.ui.signal import Signal
from pywing.ui.structure import For

_KEY_LEFT = 37


class Router(Column):
    """A page container driven by a stack of ``(page_name, params)`` entries.

    Page factories are registered as ``{name: factory}`` where each factory is
    called as ``factory(params)`` and returns an Element. Navigation swaps the
    single keyed child of an internal ``For`` so the previous page subtree is
    destroyed and its Signal subscriptions disposed by the normal reconciler.
    Factories typically close over the router variable to navigate.
    """

    def __init__(
        self,
        routes: dict[str, Callable[[dict[str, Any]], Element]],
        *,
        initial: str | tuple[str, dict[str, Any]],
        initial_params: dict[str, Any] | None = None,
        on_route_change: Callable[[str, dict[str, Any]], Any] | None = None,
        on_root_back: Callable[[], Any] | None = None,
        width: float | str = "fill",
        height: float | str = "fill",
        background: str | None = None,
        **kwargs: Any,
    ) -> None:
        if not routes:
            raise ValueError("Router requires at least one named route factory")
        if isinstance(initial, tuple):
            start_name, start_params = initial[0], dict(initial[1])
        else:
            start_name, start_params = str(initial), dict(initial_params or {})
        if start_name not in routes:
            raise ValueError(f"unknown initial route: {start_name!r}")

        self._routes = dict(routes)
        self._on_route_change = on_route_change
        self._on_root_back = on_root_back
        self._uid_counter = 0
        self._stack: list[dict[str, Any]] = [self._make_entry(start_name, start_params)]
        self._list_signal: Signal[list[dict[str, Any]]] = Signal([self._stack[0]])
        self.current: Signal[dict[str, Any]] = Signal(dict(self._stack[0]))

        for_view = For(
            self._list_signal,
            key=lambda item: item["uid"],
            child=self._render_page,
        )
        super().__init__(
            for_view,
            width=width,
            height=height,
            background=background,
            gap=0,
            on_key=self._handle_key,
            **kwargs,
        )

    def _make_entry(self, name: str, params: dict[str, Any]) -> dict[str, Any]:
        if name not in self._routes:
            raise ValueError(f"unknown route: {name!r}")
        self._uid_counter += 1
        return {
            "name": name,
            "params": dict(params),
            "uid": self._uid_counter,
        }

    @staticmethod
    def _merge_params(params: dict[str, Any] | None, kwargs: dict[str, Any]) -> dict[str, Any]:
        merged = dict(params or {})
        merged.update(kwargs)
        return merged

    def _render_page(self, item: dict[str, Any]) -> Element:
        factory = self._routes[item["name"]]
        element = factory(dict(item["params"]))
        if not isinstance(element, Element):
            raise TypeError(f"route {item['name']!r} factory must return an Element")
        return element

    def _sync(self) -> None:
        top = self._stack[-1]
        self.current.set(dict(top))
        self._list_signal.set([top])
        if self._on_route_change is not None:
            self._on_route_change(top["name"], dict(top["params"]))

    @property
    def can_back(self) -> bool:
        return len(self._stack) > 1

    @property
    def depth(self) -> int:
        return len(self._stack)

    def push(
        self,
        name: str,
        params: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> Router:
        entry = self._make_entry(name, self._merge_params(params, kwargs))
        self._stack.append(entry)
        self._sync()
        return self

    def replace(
        self,
        name: str,
        params: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> Router:
        entry = self._make_entry(name, self._merge_params(params, kwargs))
        self._stack[-1] = entry
        self._sync()
        return self

    def back(self) -> bool:
        if not self.can_back:
            if self._on_root_back is not None:
                self._on_root_back()
            return False
        self._stack.pop()
        self._sync()
        return True

    def _handle_key(self, event: KeyEvent) -> bool:
        if event.key == _KEY_LEFT and (event.modifiers & p.MOD_ALT):
            return self.back()
        return False
