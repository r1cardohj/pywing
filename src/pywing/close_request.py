"""Platform-neutral window close interception state.

Callers serialize access on the host UI thread. ``allow=None`` results from
``resolve`` indicate a stale or mismatched ``request_id`` that must be ignored.
"""

from __future__ import annotations

from uuid import uuid4


class CloseRequestRegistry:
    def __init__(self) -> None:
        self._enabled: set[int] = set()
        self._pending: dict[int, str] = {}

    def set_enabled(self, window: int, enabled: bool) -> None:
        if enabled:
            self._enabled.add(window)
        else:
            self._enabled.discard(window)

    def is_enabled(self, window: int) -> bool:
        return window in self._enabled

    def begin(self, window: int) -> str | None:
        if window in self._pending:
            return None
        request_id = uuid4().hex
        self._pending[window] = request_id
        return request_id

    def resolve(self, window: int, request_id: str, allow: bool) -> bool | None:
        if not request_id or self._pending.get(window) != request_id:
            return None
        del self._pending[window]
        return bool(allow)

    def clear(self, window: int) -> None:
        self._enabled.discard(window)
        self._pending.pop(window, None)
