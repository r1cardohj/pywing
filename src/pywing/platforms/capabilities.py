"""Platform-neutral capability protocols used by built-in plugins."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol


class NotSupportedError(RuntimeError):
    """The current platform backend cannot provide this capability."""


class DialogService(Protocol):
    def open_file(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
        filters: list[dict[str, Any]] | None = None,
    ) -> str | None: ...

    def open_files(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
        filters: list[dict[str, Any]] | None = None,
    ) -> list[str]: ...

    def save_file(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
        filters: list[dict[str, Any]] | None = None,
    ) -> str | None: ...

    def pick_directory(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
    ) -> str | None: ...


class ClipboardService(Protocol):
    def read_text(self) -> str: ...

    def write_text(self, text: str) -> None: ...


class NotificationService(Protocol):
    def send(self, title: str, body: str = "") -> None: ...


SecondInstanceCallback = Callable[[dict[str, Any]], None]


class SingleInstanceService(Protocol):
    def acquire(
        self, app_id: str, on_second_instance: SecondInstanceCallback
    ) -> bool: ...

    def release(self) -> None: ...


GlobalShortcutCallback = Callable[[str], None]  # state: "Pressed" | "Released"


class GlobalShortcutService(Protocol):
    def register(
        self, shortcut_id: str, accelerator: str, callback: GlobalShortcutCallback
    ) -> None: ...

    def unregister(self, shortcut_id: str) -> bool: ...

    def unregister_all(self) -> None: ...


@dataclass
class PlatformServices:
    """Capability implementations provided by the active platform host."""

    dialogs: DialogService | None = None
    clipboard: ClipboardService | None = None
    notifications: NotificationService | None = None
    single_instance: SingleInstanceService | None = None
    global_shortcut: GlobalShortcutService | None = None
