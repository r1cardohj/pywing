from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from pywing.ui.elements import Element


@dataclass(frozen=True)
class NativeView:
    """A window content factory backed by the C++ native UI engine."""

    factory: Callable[[], Element] | Element

    def build(self) -> Element:
        if isinstance(self.factory, Element):
            return self.factory
        root = self.factory()
        if not isinstance(root, Element):
            raise TypeError("NativeView factory must return an Element")
        return root
