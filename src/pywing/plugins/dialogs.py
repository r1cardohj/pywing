"""File dialog plugin."""

from __future__ import annotations

from typing import Any

from pywing.platforms.capabilities import DialogService, NotSupportedError
from pywing.plugins.base import Plugin


def _normalize_filters(filters: Any) -> list[dict[str, Any]] | None:
    if filters is None:
        return None
    if not isinstance(filters, (list, tuple)):
        raise TypeError("filters must be a list of {name, extensions}")
    result: list[dict[str, Any]] = []
    for item in filters:
        if not isinstance(item, dict):
            raise TypeError("each filter must be a dict with name and extensions")
        name = str(item.get("name") or "Files")
        raw_extensions = item.get("extensions") or []
        if isinstance(raw_extensions, str):
            raw_extensions = [raw_extensions]
        extensions = [
            str(ext).strip().lstrip("*.") for ext in raw_extensions if str(ext).strip()
        ]
        result.append({"name": name, "extensions": extensions})
    return result


class DialogPlugin(Plugin):
    name = "dialogs"

    def commands(self) -> dict[str, Any]:
        return {
            "open_file": self.open_file,
            "open_files": self.open_files,
            "save_file": self.save_file,
            "pick_directory": self.pick_directory,
        }

    def _service(self) -> DialogService:
        service = self.services.dialogs
        if service is None:
            raise NotSupportedError("file dialogs are not supported on this platform")
        return service

    def open_file(
        self,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
        filters: Any = None,
    ) -> str | None:
        return self._service().open_file(
            window=window,
            title=title,
            default_path=default_path,
            filters=_normalize_filters(filters),
        )

    def open_files(
        self,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
        filters: Any = None,
    ) -> list[str]:
        return self._service().open_files(
            window=window,
            title=title,
            default_path=default_path,
            filters=_normalize_filters(filters),
        )

    def save_file(
        self,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
        filters: Any = None,
    ) -> str | None:
        return self._service().save_file(
            window=window,
            title=title,
            default_path=default_path,
            filters=_normalize_filters(filters),
        )

    def pick_directory(
        self,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
    ) -> str | None:
        return self._service().pick_directory(
            window=window, title=title, default_path=default_path
        )


def dialogs() -> DialogPlugin:
    """Create a file-dialog plugin instance for ``App(plugins=[...])``."""
    return DialogPlugin()
