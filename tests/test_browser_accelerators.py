"""Tests for browser accelerator defaults and native binding fallback."""

from __future__ import annotations

from dataclasses import replace

import pytest

from pywing import App
from pywing.platforms.win.native import Native, NativeError
from pywing.window import WindowOptions


class _FakeFunction:
    def __init__(self, result: int = 0) -> None:
        self.result = result
        self.calls: list[tuple] = []
        self.argtypes = None
        self.restype = None

    def __call__(self, *args):
        self.calls.append(args)
        return self.result


class _FakeDll:
    def __init__(self, *, has_optional: bool) -> None:
        self.has_optional = has_optional
        self.functions: dict[str, _FakeFunction] = {}

    def __getattr__(self, name: str) -> _FakeFunction:
        if name == "pn_set_browser_accelerator_keys" and not self.has_optional:
            raise AttributeError(name)
        if name not in self.functions:
            self.functions[name] = _FakeFunction()
        return self.functions[name]


def _bound_native(*, has_optional: bool) -> tuple[Native, _FakeDll]:
    native = Native.__new__(Native)
    native.dll = _FakeDll(has_optional=has_optional)
    native._callbacks = {}
    native._declare()
    return native, native.dll


def test_window_options_browser_accelerators_default_off() -> None:
    assert WindowOptions().browser_accelerator_keys is False
    assert WindowOptions(browser_accelerator_keys=True).browser_accelerator_keys is True


def test_app_window_options_default_off_and_can_opt_in(tmp_path) -> None:
    app = App(base_dir=tmp_path, url="pywing://localhost/")
    assert app.options.browser_accelerator_keys is False
    app.options = replace(app.options, browser_accelerator_keys=True)
    assert app.options.browser_accelerator_keys is True


def test_native_binding_forwards_browser_accelerator_setting() -> None:
    native, dll = _bound_native(has_optional=True)
    assert native.set_browser_accelerator_keys(123, False) is True
    assert dll.functions["pn_set_browser_accelerator_keys"].calls == [(123, 0)]
    assert native.set_browser_accelerator_keys(123, True) is True
    assert dll.functions["pn_set_browser_accelerator_keys"].calls[-1] == (123, 1)
    # Existing pn_settings signature is unchanged.
    native.settings(123, devtools=True, context_menus=False)
    assert dll.functions["pn_settings"].calls == [(123, 1, 0)]


def test_native_binding_tolerates_shim_without_new_export() -> None:
    native, dll = _bound_native(has_optional=False)
    assert native.set_browser_accelerator_keys(123, False) is False
    assert "pn_set_browser_accelerator_keys" not in dll.functions
    # Existing settings calls still work with the older DLL.
    native.settings(7, devtools=False, context_menus=False)
    assert dll.functions["pn_settings"].calls == [(7, 0, 0)]


def test_native_binding_surfaces_com_errors_for_present_export() -> None:
    native, dll = _bound_native(has_optional=True)
    dll.functions["pn_set_browser_accelerator_keys"].result = -1
    with pytest.raises(NativeError, match="browser accelerator key setting"):
        native.set_browser_accelerator_keys(123, False)
