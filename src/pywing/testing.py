"""Real-window native UI testing helpers.

Use :func:`launch` to start a pywing native app in its own process and drive its
``NativeView`` widgets via the native automation driver and socket bridge.
"""

from __future__ import annotations

from pywing.e2e import E2ESession, E2ETimeoutError, launch

__all__ = ["E2ESession", "E2ETimeoutError", "launch"]
