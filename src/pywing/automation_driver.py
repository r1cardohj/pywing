from __future__ import annotations

import threading
from typing import Any

_lock = threading.RLock()
_drivers: dict[int, Any] = {}


def register_automation_driver(window_id: int, driver: Any) -> None:
    with _lock:
        _drivers[int(window_id)] = driver


def unregister_automation_driver(window_id: int, driver: Any | None = None) -> None:
    with _lock:
        if driver is None or _drivers.get(int(window_id)) is driver:
            _drivers.pop(int(window_id), None)


def get_automation_driver(window_id: int) -> Any | None:
    with _lock:
        return _drivers.get(int(window_id))


def clear_automation_drivers() -> None:
    with _lock:
        _drivers.clear()
