from __future__ import annotations

import time

from pywing.plugins.updater_native import (
    UpdaterNativeController,
    build_updater_view,
    parse_inline,
    parse_note_blocks,
)

STRINGS = {
    "title": "Software Update",
    "checking": "Checking for updates…",
    "cancel": "Cancel",
    "ok": "OK",
    "up_to_date": "You’re up to date!",
    "up_to_date_message": "{app} {version} is currently the newest version available.",
    "unavailable": "Updates Unavailable",
    "unavailable_message": "{app} cannot update itself where it is installed.",
    "development_build": "Development builds do not update themselves.",
    "error": "Update Error!",
    "check_error": "An error occurred while checking for updates. Please try again later.",
    "install_error": "An error occurred while installing the update. Please try again later.",
    "available": "A new version of {app} is available!",
    "available_message": "{app} {version} is now available—you have {current}. Would you like to install it now?",
    "release_notes": "Release Notes:",
    "automatic_downloads": "Automatically download and install updates in the future",
    "skip": "Skip This Version",
    "remind_later": "Remind Me Later",
    "install": "Install Update",
    "downloading": "Downloading update…",
    "progress": "{done} of {total}",
    "installing": "Installing update…",
    "ready": "Ready to Relaunch",
    "ready_message": "{app} {version} is ready to install.",
    "later": "Later",
    "relaunch": "Relaunch Now",
    "menu_item": "Check for Updates…",
}


def test_parse_inline_bold_and_code() -> None:
    spans = parse_inline("before **bold** and `code.py` end")
    assert [(s.text, s.weight, s.family, s.size) for s in spans] == [
        ("before ", 0, "", 0.0),
        ("bold", 700, "", 0.0),
        (" and ", 0, "", 0.0),
        ("code.py", 0, "Consolas", 11.5),
        (" end", 0, "", 0.0),
    ]


def test_note_blocks_css_cascade_and_collapsed_margins() -> None:
    md = "\n".join(
        [
            "# Title",
            "para after heading",
            "```",
            "x = 1",
            "y = 2",
            "```",
            "> quoted **bold**",
            "- first",
            "1. second",
            "---",
            "tail paragraph",
        ]
    )
    blocks = parse_note_blocks(md)
    assert [b.kind for b in blocks] == ["heading", "p", "code", "quote", "list", "rule", "p"]
    # First child margin-top 0 !important
    assert blocks[0].top_margin == 0.0
    # .md-p overrides blockGap to margin: 0 (NOT 6px after-heading)
    assert blocks[1].top_margin == 0.0
    # code after p uses blockGap = 10
    assert blocks[2].top_margin == 10.0
    assert blocks[2].text == "x = 1\ny = 2"
    # quote after code uses blockGap = 10
    assert blocks[3].top_margin == 10.0
    # .md-list overrides margin-top to 0
    assert blocks[4].top_margin == 0.0
    assert len(blocks[4].items) == 2
    assert blocks[4].items[0][0] == "•"
    assert blocks[4].items[1][0] == "1."
    # hr margin-top 8 and margin-bottom 8 collapse with following p margin 0 -> 8
    assert blocks[5].top_margin == 8.0
    assert blocks[6].top_margin == 8.0


def test_note_blocks_heading_blank_line_and_list_item_gaps() -> None:
    md = "## H2\n\n> quote after blank\n\n- a\n- b\n- c\n\n# H1"
    blocks = parse_note_blocks(md)
    assert [b.kind for b in blocks] == ["heading", "quote", "list", "heading"]
    assert blocks[0].level == 2
    assert blocks[1].top_margin == 6.0  # prev_kind stays heading across blank line
    assert blocks[2].top_margin == 0.0
    assert blocks[3].top_margin == 14.0  # heading before-heading
    assert blocks[2].top_margin == 0.0


def test_build_updater_view_states() -> None:
    s = {
        "appName": "Demo",
        "version": "1.0.0",
        "availableVersion": "1.1.0",
        "automaticDownloads": True,
        "strings": STRINGS,
    }
    checking = build_updater_view({**s, "state": "checking"}, STRINGS)
    assert checking["bar"] is True and checking["progress"] == -1.0
    assert checking["buttons"][0]["action"] == "cancel"

    avail = build_updater_view(
        {**s, "state": "available", "canInstall": True, "notes": "## Notes\nbody"},
        STRINGS,
    )
    assert avail["release"] is True and avail["checkbox"] is True
    assert [b["action"] for b in avail["buttons"]] == ["skip", "later", "install"]
    assert avail["buttons"][0]["aside"] is True and avail["buttons"][2]["default"] is True

    unavail = build_updater_view(
        {**s, "state": "available", "canInstall": False, "devBuild": True}, STRINGS
    )
    assert unavail["title"] == STRINGS["unavailable"]
    assert unavail["message"] == STRINGS["development_build"]

    dl = build_updater_view(
        {
            **s,
            "state": "downloading",
            "progress": 0.5,
            "downloadedBytes": 5 * 1024 * 1024,
            "totalBytes": 10 * 1024 * 1024,
            "speedBytesPerSec": 2 * 1024 * 1024,
        },
        STRINGS,
    )
    assert dl["message"] == "5.0 MB of 10.0 MB"
    assert dl["detail"] == "2.0 MB/s" and dl["progress"] == 0.5

    installing = build_updater_view({**s, "state": "installing"}, STRINGS)
    assert installing["buttons"][0]["disabled"] is True

    err = build_updater_view(
        {**s, "state": "error", "operation": "install", "error": "boom"}, STRINGS
    )
    assert err["message"] == STRINGS["install_error"] and err["detail"] == "boom"


class _FakePlugin:
    def __init__(self) -> None:
        self.cancelled = 0
        self.skipped = 0
        self.auto_calls: list[bool] = []
        self.checks: list[bool] = []
        self.installs = 0
        self._base = None

    def cancel_download(self) -> bool:
        self.cancelled += 1
        return True

    def skip_version(self) -> dict:
        self.skipped += 1
        return {"state": "idle"}

    def set_automatic_downloads(self, enabled: bool = True) -> dict:
        self.auto_calls.append(bool(enabled))
        return {"state": "available"}

    def install(self) -> dict:
        self.installs += 1
        return {"state": "installing"}

    def check(self, user_initiated: bool = True) -> dict:
        self.checks.append(bool(user_initiated))
        return {"state": "up-to-date"}

    def _data_root(self):
        import tempfile
        from pathlib import Path

        return Path(tempfile.gettempdir())


def test_native_controller_signal_dedup_and_keyboard_flow() -> None:
    plugin = _FakePlugin()
    ctrl = UpdaterNativeController(plugin)
    closed: list[str] = []
    ctrl.close = lambda: closed.append("close")  # type: ignore[method-assign]

    btn_events: list[bool] = []
    ctrl.btn_sigs["cancel"][0]._subscribe(lambda v: btn_events.append(bool(v)))
    ctrl.progress_sig.set(0.0)
    ctrl.apply_snapshot({"state": "downloading", "progress": 0.1, "totalBytes": 10, "strings": STRINGS})
    ctrl.apply_snapshot({"state": "downloading", "progress": 0.5, "totalBytes": 10, "strings": STRINGS})
    # Buttons identical across progress ticks -> no re-emission, progress signal still updates.
    assert len(btn_events) <= 1
    assert ctrl.btn_sigs["cancel"][0].value is True
    assert ctrl.progress_sig.value == 0.5

    # Escape on downloading triggers cancel flow and closes.
    ctrl._on_key(type("E", (), {"key": 27})())
    assert plugin.cancelled == 1 and closed == ["close"]
    closed.clear()

    # Enter with no focused button triggers default (install on available -> background thread).
    plugin2 = _FakePlugin()
    plugin2.download = lambda: {"state": "downloaded"}  # type: ignore[attr-defined]
    ctrl2 = UpdaterNativeController(plugin2)
    ctrl2.close = lambda: closed.append("close2")  # type: ignore[method-assign]
    ctrl2.apply_snapshot(
        {"state": "available", "canInstall": True, "automaticDownloads": True, "strings": STRINGS}
    )
    assert ctrl2._on_key(type("E", (), {"key": 13})()) is True
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and plugin2.installs == 0:
        time.sleep(0.01)
    assert plugin2.installs == 1
    # While a button is focused, root handler defers to button's own Enter handling.
    ctrl2._focused_action = "skip"
    assert ctrl2._on_key(type("E", (), {"key": 13})()) is False

    # Installing Escape is ignored because cancel button disabled.
    ctrl2.apply_snapshot({"state": "installing", "strings": STRINGS})
    assert ctrl2._on_key(type("E", (), {"key": 27})()) is False
    ctrl2._on_checkbox_change(False)
    assert plugin2.auto_calls == [False]


def test_open_window_native_branch_calls_info_and_check(monkeypatch) -> None:
    from unittest.mock import MagicMock

    from pywing.plugins.updater import updater
    from pywing.update_manifest import generate_keypair
    from pywing.window_api import install_window_controller, reset_window_controller

    ctrl_win = MagicMock()
    ctrl_win.open.return_value = 77
    ctrl_win.get_info.return_value = {"id": 77}
    install_window_controller(ctrl_win)
    _priv, pub = generate_keypair()
    plugin = updater(public_key=pub, url="https://example.com/manifest.json")
    monkeypatch.setattr(plugin, "_use_native_window", lambda: True)
    monkeypatch.setattr(plugin, "_strings", STRINGS)
    monkeypatch.setattr(plugin, "info", MagicMock(return_value={"state": "idle", "strings": STRINGS}))
    monkeypatch.setattr(
        plugin, "check", MagicMock(return_value={"state": "up-to-date", "strings": STRINGS})
    )
    try:
        wid = plugin.open_window(auto_check=True)
        assert wid == 77
        kwargs = ctrl_win.open.call_args.kwargs
        assert "url" not in kwargs
        assert kwargs["label"] == "pywing-updater"
        assert kwargs["title"] == STRINGS["title"]
        assert kwargs["resizable"] is False
        from pywing.ui.view import NativeView

        assert isinstance(kwargs["content"], NativeView)
        plugin.info.assert_called()
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and not plugin.check.called:
            time.sleep(0.01)
        plugin.check.assert_called_with(user_initiated=True)
        # Reuse existing open window path focuses instead of opening again.
        plugin.info.reset_mock()
        assert plugin.open_window(auto_check=False) == 77
        ctrl_win.focus.assert_called_with(window=77)
        assert ctrl_win.open.call_count == 1
    finally:
        reset_window_controller()


def test_native_controller_cancel_and_skip_actions() -> None:
    plugin = _FakePlugin()
    ctrl = UpdaterNativeController(plugin)
    closed: list[str] = []
    ctrl.close = lambda: closed.append("close")  # type: ignore[method-assign]

    ctrl.apply_snapshot({"state": "downloading", "progress": 0.3, "strings": STRINGS})
    ctrl.respond("cancel")
    assert plugin.cancelled == 1 and closed == ["close"]

    closed.clear()
    ctrl.apply_snapshot({"state": "available", "canInstall": True, "strings": STRINGS})
    ctrl.respond("skip")
    assert plugin.skipped == 1 and closed == ["close"]

    closed.clear()
    ctrl.apply_snapshot({"state": "available", "canInstall": True, "strings": STRINGS})
    ctrl.respond("later")
    assert closed == ["close"] and plugin.cancelled == 1
