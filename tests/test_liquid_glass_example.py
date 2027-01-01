from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import pywing.ui.protocol as p
from pywing.ui.protocol import Insets

_MODULE_PATH = (
    Path(__file__).resolve().parents[1]
    / "examples"
    / "liquid-glass"
    / "src-pywing"
    / "main.py"
)


def _load_module():
    spec = importlib.util.spec_from_file_location("liquid_glass_main_test", _MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _all_texts(node) -> list[str]:
    texts = []
    value = node.properties.get(p.PROP_TEXT)
    if isinstance(value, str):
        texts.append(value)
    for child in node.children:
        texts.extend(_all_texts(child))
    return texts


@pytest.fixture
def fake_window(monkeypatch):
    calls: list[str] = []
    state = SimpleNamespace(_material="glass")

    def set_material(value: str) -> None:
        calls.append(value)
        state._material = value

    state.set_material = set_material
    monkeypatch.setattr("pywing.window_api._controller", state)
    return SimpleNamespace(state=state, calls=calls)


def test_mac_sidebar_padding_tracks_material(monkeypatch, fake_window) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    module = _load_module()

    assert module.sidebar_top_inset("glass") == 56.0
    assert module.sidebar_top_inset("glass-clear") == 56.0
    assert module.sidebar_top_inset("vibrancy") == 56.0
    assert module.sidebar_top_inset("none") == 12.0

    root = module.build_page()
    sidebar = root.children[0]
    assert sidebar.properties[p.PROP_PADDING] == Insets(10.0, 56.0, 10.0, 12.0)
    assert p.PROP_PADDING in sidebar.bindings
    assert "Glass material" in _all_texts(root)

    assert module.apply_material("none") is True
    assert fake_window.state._material == "none"
    assert sidebar.bindings[p.PROP_PADDING].value == Insets(10.0, 12.0, 10.0, 12.0)

    assert module.apply_material("vibrancy") is True
    assert fake_window.state._material == "vibrancy"
    assert sidebar.bindings[p.PROP_PADDING].value == Insets(10.0, 56.0, 10.0, 12.0)


def test_mac_initial_material_follows_window_controller(monkeypatch, fake_window) -> None:
    fake_window.state._material = None
    monkeypatch.setattr(sys, "platform", "darwin")
    module = _load_module()

    root = module.build_page()
    assert module.material_choice.value == "none"
    assert root.children[0].properties[p.PROP_PADDING] == Insets(10.0, 12.0, 10.0, 12.0)


def test_windows_uses_compact_inset_and_material_control(monkeypatch, fake_window) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    module = _load_module()

    assert module.supports_window_material() is True
    assert module.sidebar_top_inset("glass") == 12.0

    root = module.build_page()
    sidebar = root.children[0]
    assert module.material_choice.value == "glass"
    assert sidebar.properties[p.PROP_PADDING] == Insets(10.0, 12.0, 10.0, 12.0)
    assert "Glass material" in _all_texts(root)

    assert module.apply_material("vibrancy") is True
    assert fake_window.calls[-1] == "vibrancy"
    assert module.material_choice.value == "vibrancy"
    assert sidebar.bindings[p.PROP_PADDING].value == Insets(10.0, 12.0, 10.0, 12.0)
