from __future__ import annotations

from pywing.close_request import CloseRequestRegistry


def test_close_request_registry_opt_in_and_lifecycle() -> None:
    registry = CloseRequestRegistry()
    assert registry.is_js_enabled(1) is False

    registry.set_js_enabled(1, True)
    registry.set_js_enabled(1, True)
    assert registry.is_js_enabled(1) is True
    assert registry.is_js_enabled(2) is False

    first = registry.begin(1)
    assert first
    assert registry.begin(1) is None

    # Disabling future interception does not strand an already emitted request.
    registry.set_js_enabled(1, False)
    assert registry.is_js_enabled(1) is False
    assert registry.resolve(1, "stale-token", True) is None
    assert registry.resolve(1, first, True) is True
    assert registry.resolve(1, first, True) is None

    second = registry.begin(1)
    assert second and second != first
    assert registry.resolve(1, second, False) is False
    assert registry.begin(1) != second


def test_close_request_registry_isolates_windows_and_clears() -> None:
    registry = CloseRequestRegistry()
    registry.set_js_enabled(1, True)
    registry.set_js_enabled(2, True)
    token1 = registry.begin(1)
    token2 = registry.begin(2)
    assert token1 and token2 and token1 != token2

    assert registry.resolve(2, token1, True) is None
    assert registry.resolve(1, token1, True) is True

    registry.clear(2)
    assert registry.is_js_enabled(2) is False
    assert registry.resolve(2, token2, True) is None
