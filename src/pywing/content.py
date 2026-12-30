from __future__ import annotations

from dataclasses import dataclass
from typing import TypeAlias

from pywing.ui.view import NativeView


@dataclass(frozen=True)
class WebView:
    url: str


Content: TypeAlias = WebView | NativeView
