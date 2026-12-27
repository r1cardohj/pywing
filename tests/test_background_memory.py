from __future__ import annotations

import pytest

from pywing import App
from pywing.platforms.win.native import Native, NativeError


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
    def __init__(self, *, has_background_exports: bool) -> None:
        self.has_background_exports = has_background_exports
        self.functions: dict[str, _FakeFunction] = {}

    def __getattr__(self, name: str) -> _FakeFunction:
        if name in {"pn_set_background_mode", "pn_env_destroy"} and not (
            self.has_background_exports
        ):
            raise AttributeError(name)
        if name not in self.functions:
            self.functions[name] = _FakeFunction()
        return self.functions[name]


def _bound_native(*, has_background_exports: bool) -> tuple[Native, _FakeDll]:
    native = Native.__new__(Native)
    native.dll = _FakeDll(has_background_exports=has_background_exports)
    native._callbacks = {}
    native._declare()
    return native, native.dll


def test_app_background_destroy_delay_defaults_to_suspend(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("PYWING_DEV_URL", raising=False)
    app = App(base_dir=tmp_path)
    assert app.background_destroy_after is None

    app = App(base_dir=tmp_path, background_destroy_after=0.05)
    assert app.background_destroy_after == 0.05


@pytest.mark.parametrize("delay", [-1, float("inf"), float("nan")])
def test_app_rejects_invalid_background_destroy_delay(
    tmp_path, monkeypatch, delay: float
) -> None:
    monkeypatch.delenv("PYWING_DEV_URL", raising=False)
    with pytest.raises(ValueError, match="background_destroy_after"):
        App(base_dir=tmp_path, background_destroy_after=delay)


def test_native_binding_forwards_background_mode_and_environment_teardown() -> None:
    native, dll = _bound_native(has_background_exports=True)

    assert native.set_background_mode(123, True) is True
    assert native.set_background_mode(123, False) is True
    assert native.destroy_environment() is True

    assert dll.functions["pn_set_background_mode"].calls == [(123, 1), (123, 0)]
    assert dll.functions["pn_env_destroy"].calls == [()]


def test_native_binding_falls_back_to_visibility_with_old_shim() -> None:
    native, dll = _bound_native(has_background_exports=False)

    assert native.set_background_mode(123, True) is False
    assert native.set_background_mode(123, False) is False
    assert native.destroy_environment() is False

    assert dll.functions["pn_set_visible"].calls == [(123, 0), (123, 1)]
    assert "pn_set_background_mode" not in dll.functions
    assert "pn_env_destroy" not in dll.functions


def test_native_binding_surfaces_background_mode_errors() -> None:
    native, dll = _bound_native(has_background_exports=True)
    dll.functions["pn_set_background_mode"].result = -1

    with pytest.raises(NativeError, match="background mode"):
        native.set_background_mode(123, True)
