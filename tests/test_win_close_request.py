from __future__ import annotations

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows-only")


def test_host_controller_close_and_interception(monkeypatch) -> None:
    import pywing.host.window_ops as ops
    from pywing.window import WindowNotFoundError

    monkeypatch.setattr(ops, "_IsWindow", lambda hwnd: True)
    posted: list[tuple[int, int, int, int]] = []
    monkeypatch.setattr(
        ops,
        "_PostMessageW",
        lambda hwnd, msg, wp, lp: posted.append((hwnd, msg, wp, lp)) or True,
    )

    controller = ops.HostWindowController(hwnd=4242, label="main")
    controller.close()
    controller.close(window=4242, force=True)
    assert posted == [(4242, ops.WM_CLOSE, 0, 0), (4242, ops.WM_CLOSE, 1, 0)]

    with pytest.raises(WindowNotFoundError):
        controller.close(window="missing")
    assert controller.resolve_window() == 4242
    assert controller.resolve_window("main") == 4242
    controller.set_close_interception(True, window=4242)
    assert controller.close_requests.is_js_enabled(4242)
    controller.close_requests.begin(4242)
    req_id = next(iter(controller.close_requests._pending.values()))
    count_before = len(posted)
    controller.resolve_close(req_id, False, window=4242)
    assert len(posted) == count_before
    controller.close_requests.begin(4242)
    req_id2 = next(iter(controller.close_requests._pending.values()))
    controller.resolve_close(req_id2, True, window=4242)
    assert posted[-1] == (4242, ops.WM_CLOSE, 1, 0)


def test_host_controller_multi_window_routing(monkeypatch) -> None:
    import pywing.host.window_ops as ops

    monkeypatch.setattr(ops, "_IsWindow", lambda hwnd: hwnd in (1001, 2002))
    posted: list[tuple[int, int, int, int]] = []
    monkeypatch.setattr(
        ops,
        "_PostMessageW",
        lambda hwnd, msg, wp, lp: posted.append((hwnd, msg, wp, lp)) or True,
    )

    class _FakeWebview:
        def __init__(self) -> None:
            self.scripts: list[str] = []

        def execute_script(self, script: str) -> None:
            self.scripts.append(script)

    class _FakeDll:
        def __init__(self) -> None:
            self.calls: list[tuple[int, int]] = []

        def pn_host_set_close_interception(self, host_ptr: int, enabled: int):
            self.calls.append((host_ptr, enabled))
            return 0

    primary_wv = _FakeWebview()
    child_wv = _FakeWebview()
    fake_dll = _FakeDll()
    controller = ops.HostWindowController(
        hwnd=1001, label="main", host_ptr=11, dll=fake_dll, webview=primary_wv
    )
    controller.window_states[2002] = {
        "label": "child",
        "host_ptr": 22,
        "webview": child_wv,
    }

    assert controller.resolve_window("child") == 2002
    assert controller.get_label(window="child") == "child"
    assert [w["id"] for w in controller.list_windows()] == [1001, 2002]
    controller.execute_js("1+1", window="child")
    assert child_wv.scripts == ["1+1"]
    assert primary_wv.scripts == []

    controller.set_close_interception(True, window="child")
    assert fake_dll.calls[-1] == (22, 1)
    req_id = controller.close_requests.begin(2002)
    assert req_id is not None
    controller.resolve_close(req_id, True, window="child")
    assert posted[-1] == (2002, ops.WM_CLOSE, 1, 0)
    assert all(p[0] != 1001 for p in posted)
