from __future__ import annotations

import itertools
import re
from collections.abc import Callable
from typing import Any

from pywing.ui.async_bridge import schedule_awaitable
from pywing.ui.signal import Signal

_BUILTIN_ACTIONS = ("show", "hide", "quit")
_AUTO_IDS = itertools.count(1)


class Action:
    """Reusable command with reactive enabled/checked state and optional shortcut."""

    def __init__(
        self,
        label: str = "",
        *,
        shortcut: str | None = None,
        on_trigger: Callable[[], Any] | None = None,
        action: str | Callable[[], Any] | None = None,
        icon: str | None = None,
        id: str | None = None,
        enabled: bool | Signal[bool] = True,
        checked: bool | Signal[bool] | None = None,
        visible: bool = True,
    ) -> None:
        if on_trigger is not None and action is not None:
            raise ValueError("pass either on_trigger or action, not both")
        if action is not None and not callable(action) and action not in _BUILTIN_ACTIONS:
            raise ValueError(f"unsupported action: {action!r}")
        if on_trigger is not None and not callable(on_trigger):
            raise TypeError("on_trigger must be callable")

        self._label = str(label or "")
        slug = re.sub(r"[^a-z0-9]+", "-", self._label.lower()).strip("-")
        self._id = str(id) if id else (f"action-{slug}-{next(_AUTO_IDS)}" if slug else f"action-{next(_AUTO_IDS)}")
        self.shortcut = str(shortcut).strip() if shortcut else None
        self.icon = icon
        self._action = on_trigger if on_trigger is not None else action
        self.enabled_signal = enabled if isinstance(enabled, Signal) else Signal(bool(enabled))
        if isinstance(checked, Signal):
            self.checked_signal: Signal[bool] | None = checked
        elif checked is not None:
            self.checked_signal = Signal(bool(checked))
        else:
            self.checked_signal = None
        self.visible = bool(visible)

    @property
    def id(self) -> str:
        return self._id

    @property
    def label(self) -> str:
        return self._label

    @property
    def submenu(self) -> None:
        return None

    @property
    def enabled(self) -> bool:
        return bool(self.enabled_signal.value)

    @property
    def checked(self) -> bool:
        return bool(self.checked_signal.value) if self.checked_signal is not None else False

    @property
    def accelerator(self) -> str | None:
        return self.shortcut

    def trigger(self, window_ref: Any = None) -> Any:
        if not self.visible or not self.enabled_signal.value:
            return False
        if callable(self._action):
            result = self._action()
            if schedule_awaitable(result):
                return True
            return result
        if isinstance(self._action, str):
            from pywing.window_api import get_window

            win = get_window()
            if self._action == "quit":
                win.quit()
            elif window_ref is not None:
                getattr(win, self._action)(window=window_ref)
            else:
                getattr(win, self._action)()
            return True
        if self.checked_signal is not None:
            self.checked_signal.set(not self.checked_signal.value)
            return True
        return False

    def set_enabled(self, value: bool) -> None:
        self.enabled_signal.set(bool(value))

    def set_checked(self, value: bool) -> None:
        if self.checked_signal is None:
            self.checked_signal = Signal(bool(value))
        else:
            self.checked_signal.set(bool(value))


class Shortcut(Action):
    """Action specialized for a non-menu keyboard shortcut binding."""

    def __init__(
        self,
        shortcut: str,
        on_trigger: Callable[[], Any],
        *,
        enabled: bool | Signal[bool] = True,
        label: str = "",
    ) -> None:
        clean = str(shortcut or "").strip()
        if not clean:
            raise ValueError("Shortcut requires a non-empty shortcut string")
        if not callable(on_trigger):
            raise TypeError("Shortcut requires a callable on_trigger")
        super().__init__(label, shortcut=clean, on_trigger=on_trigger, enabled=enabled)


__all__ = ["Action", "Shortcut"]
