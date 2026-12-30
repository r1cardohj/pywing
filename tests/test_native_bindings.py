"""Native shim presence/load checks (no window is created)."""

from __future__ import annotations

import sys

import pytest

from pywing.platforms.win.native import DLL_PATH, Native

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or not DLL_PATH.is_file(),
    reason="native shim is Windows-only; build it with scripts/build_native.bat",
)


def test_native_dll_loads() -> None:
    native = Native()
    # Loading must not require the CLR or create any WebView2 state.
    assert native.dll.pn_env_create is not None
    assert native.dll.pn_webview_create is not None
    assert native.dll.pn_respond_file is not None
    assert native.dll.pn_on_navigation_starting is not None
    assert native.dll.pn_on_new_window is not None
    assert native.dll.pn_document_uri is not None
    assert native._pn_browser_accelerator_keys is not None
    assert native._pn_background_mode is not None
    assert native._pn_env_destroy is not None
    assert native.dll.pn_ui_get_abi_major() == 1
    assert native.dll.pn_ui_create is not None
    assert native.dll.pn_ui_apply is not None
    assert native.dll.pn_ui_input is not None
    assert native.dll.pn_ui_frame is not None
    assert native.dll.pn_ui_get_focused_node is not None
    assert native.dll.pn_ui_get_caret_rect is not None


def test_native_error_on_bad_hresult() -> None:
    native = Native()
    with pytest.raises(Exception, match="HRESULT"):
        native._check(-1, "unit test")
    native._check(0, "unit test")  # S_OK must not raise
