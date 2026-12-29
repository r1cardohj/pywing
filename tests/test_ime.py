from __future__ import annotations

import ctypes
import sys
from types import SimpleNamespace

import pytest

if sys.platform == "win32":
    from pywing.platforms.win import ime
    from pywing.platforms.win.ime import WindowsIme

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="IME is Windows-only")


@pytest.fixture
def fake_imm(monkeypatch):
    calls: list[tuple] = []
    composition = "测试".encode("utf-16-le")

    def get_context(_hwnd):
        return 123

    def set_composition(himc, form):
        value = form._obj
        calls.append(("composition", himc, value.ptCurrentPos.x, value.ptCurrentPos.y, value.dwStyle))
        return 1

    def set_candidate(himc, form):
        value = form._obj
        calls.append(("candidate", himc, value.ptCurrentPos.x, value.ptCurrentPos.y, value.dwStyle))
        return 1

    def composition_string(himc, kind, buffer, size):
        if kind == 0x0020:
            return 1
        data = b"c\x00h\x00i\x00" if kind == ime.GCS_COMPSTR else composition
        if buffer is None:
            return len(data)
        ctypes.memmove(buffer, data, len(data))
        return len(data)

    fake = SimpleNamespace(
        ImmGetContext=get_context,
        ImmSetCompositionWindow=set_composition,
        ImmSetCandidateWindow=set_candidate,
        ImmGetCompositionStringW=composition_string,
    )
    monkeypatch.setattr(ime, "_imm32", fake)
    return calls


class FakeContext:
    def focused_node(self) -> int:
        return 42

    def caret_rect(self, node: int) -> dict[str, float]:
        assert node == 42
        return {"x": 40, "y": 80, "width": 2, "height": 20}


def test_candidate_position_uses_caret_and_dpi(fake_imm) -> None:
    ime_controller = WindowsIme(7, FakeContext(), scale=2.0)
    assert ime_controller.position()
    assert ime_controller.last_position == (80, 204)
    candidate = next(call for call in fake_imm if call[0] == "candidate")
    composition = next(call for call in fake_imm if call[0] == "composition")
    assert candidate[2:4] == (80, 204)
    assert composition[2:4] == (80, 160)
    assert candidate[4] == ime.CFS_CANDIDATEPOS


def test_ime_result_string_is_inserted_once(fake_imm) -> None:
    ime_controller = WindowsIme(7, FakeContext(), scale=1.0)
    inserted: list[str] = []
    assert ime_controller.handle_message(
        ime.WM_IME_COMPOSITION, 0, ime.GCS_RESULTSTR, inserted.append, lambda _t, _c: None
    )
    assert inserted == ["测试"]
    assert ime_controller.last_position == (40, 104)


def test_composition_updates_preedit_and_result_commits_once(fake_imm) -> None:
    ime_controller = WindowsIme(7, FakeContext(), scale=1.0)
    order: list[tuple] = []

    def on_composition(text: str, cursor: int) -> None:
        order.append(("preedit", text, cursor))

    def on_text(text: str) -> None:
        order.append(("result", text))

    assert ime_controller.handle_message(
        ime.WM_IME_COMPOSITION, 0, ime.GCS_COMPSTR, on_text, on_composition
    )
    assert order == [("preedit", "chi", 1)]

    assert ime_controller.handle_message(
        ime.WM_IME_COMPOSITION, 0, ime.GCS_RESULTSTR, on_text, on_composition
    )
    assert order[1:] == [("preedit", "", 0), ("result", "测试")]


def test_ime_char_message_inserts_character(fake_imm) -> None:
    ime_controller = WindowsIme(7, FakeContext(), scale=1.0)
    inserted: list[str] = []
    assert ime_controller.handle_message(
        ime.WM_IME_CHAR, ord("中"), 0, inserted.append, lambda _t, _c: None
    )
    assert inserted == ["中"]


def test_non_text_focus_does_not_set_candidate_position(fake_imm) -> None:
    class EmptyContext:
        def focused_node(self) -> int:
            return 0

    ime_controller = WindowsIme(7, EmptyContext(), scale=1.0)
    assert not ime_controller.position()
    assert fake_imm == []


def test_button_focus_caret_rect_error_does_not_escape(fake_imm) -> None:
    from pywing.ui.native import NativeUiError

    class ButtonContext:
        def focused_node(self) -> int:
            return 42

        def caret_rect(self, node: int) -> dict[str, float]:
            raise NativeUiError("UI caret rect failed: node is not a text input")

    ime_controller = WindowsIme(7, ButtonContext(), scale=1.0)
    assert not ime_controller.position()
    assert ime_controller.last_position is None
    assert fake_imm == []
    assert not ime_controller.handle_message(
        ime.WM_IME_STARTCOMPOSITION,
        0,
        0,
        lambda _text: None,
        lambda _text, _cursor: None,
    )
