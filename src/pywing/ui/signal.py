from __future__ import annotations

import itertools
import logging
import threading
from collections.abc import Callable
from typing import Any, Generic, TypeVar

from pywing.ui.dispatch import get_ui_dispatcher, is_ui_thread

logger = logging.getLogger("pywing.ui.signal")

T = TypeVar("T")
U = TypeVar("U")


class Binding(Generic[U]):
    def __init__(self, signal: Signal[Any], transform: Callable[[Any], U]) -> None:
        self._signal = signal
        self._transform = transform

    @property
    def value(self) -> U:
        return self._transform(self._signal.value)

    def subscribe(self, callback: Callable[[U], None]) -> Callable[[], None]:
        return self._signal._subscribe(lambda _value: callback(self.value))

    def map(self, transform: Callable[[U], Any]) -> Binding[Any]:
        return Binding(self._signal, lambda value: transform(self._transform(value)))


class Signal(Generic[T]):
    """A small reactive value; native UI property bindings follow it."""

    def __init__(self, value: T) -> None:
        self._value = value
        self._lock = threading.RLock()
        self._ids = itertools.count(1)
        self._listeners: dict[int, Callable[[T], None]] = {}
        self._notify_pending = False

    @property
    def value(self) -> T:
        with self._lock:
            return self._value

    @value.setter
    def value(self, value: T) -> None:
        self.set(value)

    def get(self) -> T:
        return self.value

    def _deliver(self, value: T, listeners: list[Callable[[T], None]]) -> None:
        for listener in listeners:
            listener(value)

    def _notify(self, value: T) -> None:
        dispatcher = get_ui_dispatcher()
        if dispatcher is None or is_ui_thread():
            with self._lock:
                listeners = list(self._listeners.values())
            self._deliver(value, listeners)
            return
        with self._lock:
            if self._notify_pending:
                return
            self._notify_pending = True

        def flush() -> None:
            with self._lock:
                self._notify_pending = False
                latest = self._value
                listeners = list(self._listeners.values())
            for listener in listeners:
                try:
                    listener(latest)
                except Exception:  # noqa: BLE001 — isolate listeners on UI loop
                    logger.exception("Signal listener failed during UI flush")

        try:
            dispatcher(flush)
        except Exception:  # noqa: BLE001 — avoid losing notification if queue rejects
            with self._lock:
                self._notify_pending = False
            logger.debug("UI dispatcher rejected Signal flush", exc_info=True)

    def set(self, value: T) -> None:
        with self._lock:
            if value == self._value:
                return
            self._value = value
        self._notify(value)

    def update(self, updater: Callable[[T], T]) -> T:
        with self._lock:
            value = updater(self._value)
            if value == self._value:
                return self._value
            self._value = value
        self._notify(value)
        return value

    def map(self, transform: Callable[[T], U]) -> Binding[U]:
        return Binding(self, transform)

    def _subscribe(self, listener: Callable[[T], None]) -> Callable[[], None]:
        with self._lock:
            listener_id = next(self._ids)
            self._listeners[listener_id] = listener

        def unsubscribe() -> None:
            with self._lock:
                self._listeners.pop(listener_id, None)

        return unsubscribe


def as_binding(value: T | Signal[T] | Binding[T]) -> Binding[T] | None:
    if isinstance(value, Binding):
        return value
    if isinstance(value, Signal):
        return Binding(value, lambda item: item)
    return None


class CombinedBinding(Binding[U]):
    """A Binding derived from multiple Signals or Bindings."""

    def __init__(self, sources: list[Any], transform: Callable[..., U]) -> None:
        self._sources = tuple(sources)
        self._transform = transform

    @property
    def value(self) -> U:
        return self._transform(*(source.value for source in self._sources))

    def subscribe(self, callback: Callable[[U], None]) -> Callable[[], None]:
        unsubscribes = [
            source.subscribe(lambda _value: callback(self.value))
            for source in self._sources
        ]

        def unsubscribe() -> None:
            for unsub in unsubscribes:
                unsub()

        return unsubscribe

    def map(self, transform: Callable[[U], Any]) -> Binding[Any]:
        return CombinedBinding([self], lambda value: transform(value))


def combine(
    first: Signal[Any] | Binding[Any],
    second: Signal[Any] | Binding[Any],
    transform: Callable[[Any, Any], U],
) -> Binding[U]:
    left = as_binding(first) or Signal(first)
    right = as_binding(second) or Signal(second)
    return CombinedBinding([left, right], lambda a, b: transform(a, b))
