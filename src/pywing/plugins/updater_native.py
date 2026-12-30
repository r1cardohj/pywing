"""NativeView implementation of the updater window matching updater.html 1:1."""

from __future__ import annotations

import base64
import hashlib
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MONO_FAMILY = "Consolas"
_HEADING_SIZE = {1: 16.0, 2: 14.0, 3: 13.0}

# (slot_id, respond_action, label_key, is_primary) — order matches visible slot order.
_BUTTON_SLOTS: tuple[tuple[str, str, str, bool], ...] = (
    ("skip", "skip", "skip", False),
    ("later_remind", "later", "remind_later", False),
    ("later", "later", "later", False),
    ("install", "install", "install", True),
    ("relaunch", "relaunch", "relaunch", True),
    ("ok", "ok", "ok", True),
    ("cancel", "cancel", "cancel", False),
    ("check", "check", "menu_item", True),
)
_SLOT_BY_ID = {s[0]: s for s in _BUTTON_SLOTS}
_RIGHT_SLOT_IDS = [s[0] for s in _BUTTON_SLOTS if s[0] != "skip"]


@dataclass(frozen=True)
class UpdaterPalette:
    win_bg: str
    text: str
    muted: str
    accent: str
    border: str
    panel: str
    track: str
    btn_bg: str
    btn_text: str
    code_bg: str
    shadow: bool

    @classmethod
    def light(cls) -> UpdaterPalette:
        return cls(
            win_bg="#ffffff",
            text="#1d1d1f",
            muted="#6e6e73",
            accent="#007aff",
            border="#00000026",
            panel="#ffffff",
            track="#0000001a",
            btn_bg="#ffffff",
            btn_text="#1d1d1f",
            code_bg="#00000012",
            shadow=True,
        )

    @classmethod
    def dark(cls) -> UpdaterPalette:
        return cls(
            win_bg="#1e1e1e",
            text="#f5f5f7",
            muted="#98989d",
            accent="#0a84ff",
            border="#ffffff26",
            panel="#141414",
            track="#ffffff1f",
            btn_bg="#5b5b5f",
            btn_text="#f5f5f7",
            code_bg="#ffffff1f",
            shadow=False,
        )


def system_dark_mode(theme: str | None = None) -> bool:
    pref = (theme or "system").strip().lower()
    if pref in {"dark", "light"}:
        return pref == "dark"
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _kind = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(value) == 0
    except Exception:
        return False


def make_theme(dark: bool) -> Any:
    from pywing.ui import Theme

    p = UpdaterPalette.dark() if dark else UpdaterPalette.light()
    return Theme(
        window_background=p.win_bg,
        surface_background=p.panel,
        input_background=p.panel,
        text_primary=p.text,
        text_secondary=p.muted,
        accent=p.accent,
        border=p.border,
    )


def format_mb(bytes_value: Any) -> str:
    try:
        mb = float(bytes_value or 0) / (1024 * 1024)
    except (TypeError, ValueError):
        mb = 0.0
    return f"{mb:.1f} MB"


def build_updater_view(s: dict[str, Any], strings: dict[str, str]) -> dict[str, Any]:
    """Mirror updater.js buildView(s) + t(key, vars) output shape."""

    def tr(key: str, vars: dict[str, Any] | None = None) -> str:
        text = strings.get(key) or key
        for name, value in (vars or {}).items():
            text = text.replace("{" + name + "}", str(value if value is not None else ""))
        return text

    app = s.get("appName") or "App"
    current = s.get("version") or ""
    remote = s.get("availableVersion") or ""
    has_notes = bool(s.get("notes") and str(s.get("notes")).strip())
    st = s.get("state") or "idle"

    def btn(action: str, label: str, **flags: Any) -> dict[str, Any]:
        return {
            "action": action,
            "slot": flags.get("slot") or action,
            "label": label,
            "aside": bool(flags.get("aside")),
            "default": bool(flags.get("default")),
            "cancel": bool(flags.get("cancel")),
            "disabled": bool(flags.get("disabled")),
        }

    base = {
        "state": st,
        "release": False,
        "title": strings.get("title") or "",
        "message": "",
        "bar": False,
        "progress": -1.0,
        "detail": "",
        "notes": "",
        "checkbox": False,
        "checked": False,
        "buttons": [],
    }

    if st == "checking":
        base.update(
            title=tr("checking"),
            bar=True,
            progress=-1.0,
            buttons=[btn("cancel", tr("cancel"), cancel=True)],
        )
        return base
    if st == "up-to-date":
        base.update(
            title=tr("up_to_date"),
            message=tr("up_to_date_message", {"app": app, "version": current}),
            buttons=[btn("ok", tr("ok"), default=True, cancel=True)],
        )
        return base
    if st == "error":
        msg_key = "install_error" if s.get("operation") == "install" else "check_error"
        base.update(
            title=tr("error"),
            message=tr(msg_key),
            detail=s.get("error") or "",
            buttons=[btn("ok", tr("ok"), default=True, cancel=True)],
        )
        return base
    if st == "available":
        if s.get("canInstall") is False:
            msg = (
                tr("development_build")
                if s.get("devBuild")
                else tr("unavailable_message", {"app": app})
            )
            base.update(
                title=tr("unavailable"),
                message=msg,
                buttons=[btn("ok", tr("ok"), default=True, cancel=True)],
            )
            return base
        base.update(
            release=has_notes,
            title=tr("available", {"app": app}),
            message=tr(
                "available_message", {"app": app, "version": remote, "current": current}
            ),
            notes=s.get("notes") or "",
            checkbox=True,
            checked=bool(s.get("automaticDownloads")),
            buttons=[
                btn("skip", tr("skip"), aside=True),
                btn("later", tr("remind_later"), cancel=True, slot="later_remind"),
                btn("install", tr("install"), default=True),
            ],
        )
        return base
    if st == "downloading":
        total = s.get("totalBytes") or 0
        raw_progress = s.get("progress")
        pct = -1.0 if (raw_progress is None or not total) else float(raw_progress)
        speed = float(s.get("speedBytesPerSec") or 0)
        speed_text = f"{format_mb(speed)}/s" if speed > 1024 * 512 else ""
        done = format_mb(s.get("downloadedBytes") or 0)
        base.update(
            title=tr("downloading"),
            message=tr("progress", {"done": done, "total": format_mb(total)}) if total else "",
            bar=True,
            progress=pct,
            detail=speed_text,
            buttons=[btn("cancel", tr("cancel"), cancel=True)],
        )
        return base
    if st == "installing":
        base.update(
            title=tr("installing"),
            bar=True,
            progress=-1.0,
            buttons=[btn("cancel", tr("cancel"), cancel=True, disabled=True)],
        )
        return base
    if st == "downloaded":
        base.update(
            title=tr("ready"),
            message=tr("ready_message", {"app": app, "version": remote or current}),
            buttons=[
                btn("later", tr("later"), cancel=True),
                btn("relaunch", tr("relaunch"), default=True),
            ],
        )
        return base
    if st == "cancelled":
        base.update(
            title=strings.get("title") or "",
            message=tr("cancel"),
            buttons=[btn("ok", tr("ok"), default=True, cancel=True)],
        )
        return base
    base.update(
        buttons=[btn("check", strings.get("menu_item") or tr("menu_item"), default=True)]
    )
    return base


@dataclass(frozen=True)
class InlineSpan:
    text: str
    weight: int = 0
    family: str = ""
    size: float = 0.0

    def to_dict(self, *, base_weight: int = 400, base_size: float = 12.0) -> dict[str, Any]:
        d: dict[str, Any] = {
            "text": self.text,
            "weight": self.weight or base_weight,
            "size": self.size or base_size,
        }
        if self.family:
            d["family"] = self.family
        return d


def parse_inline(text: str) -> list[InlineSpan]:
    parts = re.split(r"(\*\*[^*]+\*\*|`[^`]+`)", text)
    out: list[InlineSpan] = []
    for part in parts:
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            out.append(InlineSpan(part[2:-2], weight=700))
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            out.append(InlineSpan(part[1:-1], family=MONO_FAMILY, size=11.5))
        else:
            out.append(InlineSpan(part))
    return out


@dataclass(frozen=True)
class NoteBlock:
    kind: str
    top_margin: float
    level: int = 0
    text: str = ""
    spans: tuple[InlineSpan, ...] = ()
    items: tuple[tuple[str, tuple[InlineSpan, ...]], ...] = ()


def _raw_gap_class(prev_kind: str, is_heading: bool) -> str:
    if prev_kind == "none":
        return "none"
    if is_heading:
        return "before-heading"
    if prev_kind == "heading":
        return "after-heading"
    return "block"


def parse_note_blocks(markdown_text: str) -> list[NoteBlock]:
    """Parse markdown mirroring updater.js renderNotes block grouping and CSS margins.

    CSS cascade in updater.css: .md-p and .md-list set margin:0 after .md-block;
    .md-rule sets margin:8px 0 after them; h3/code/quote keep blockGap margin-top.
    Top-level siblings in .notes-body are block-flow so vertical margins collapse
    (max of adjacent margins); li items inside flex .md-list do not collapse
    (3px + 3px = 6px between adjacent items, 0 outer top/bottom).
    """
    lines = re.split(r"\r?\n", str(markdown_text or ""))
    raw: list[dict[str, Any]] = []
    prev_kind = "none"
    list_items: list[Any] | None = None
    i = 0
    while i < len(lines):
        raw_line = lines[i]
        line = raw_line.strip()
        if line.startswith("```"):
            code_lines: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            raw.append(
                {
                    "kind": "code",
                    "gap": _raw_gap_class(prev_kind, False),
                    "text": "\n".join(code_lines),
                }
            )
            prev_kind = "code"
            list_items = None
            i += 1
            continue
        if not line:
            list_items = None
            i += 1
            continue
        if re.fullmatch(r"(-{3,}|\*{3,})", line):
            raw.append({"kind": "rule", "gap": _raw_gap_class(prev_kind, False)})
            prev_kind = "rule"
            list_items = None
            i += 1
            continue
        heading = re.match(r"^(#{1,6})\s+(.+)$", line)
        if heading:
            level = min(len(heading.group(1)), 3)
            raw.append(
                {
                    "kind": "heading",
                    "gap": _raw_gap_class(prev_kind, True),
                    "level": level,
                    "spans": tuple(parse_inline(heading.group(2))),
                }
            )
            prev_kind = "heading"
            list_items = None
            i += 1
            continue
        bullet = re.match(r"^\s*([-*•]|\d+\.)\s+(.+)$", raw_line)
        if bullet:
            if list_items is None:
                raw.append(
                    {
                        "kind": "list",
                        "gap": _raw_gap_class(prev_kind, False),
                        "items": [],
                    }
                )
                list_items = raw[-1]["items"]
                prev_kind = "list"
            marker = bullet.group(1)
            mark_text = marker if marker.endswith(".") else "•"
            list_items.append((mark_text, tuple(parse_inline(bullet.group(2)))))
            i += 1
            continue
        if line.startswith(">"):
            text_part = re.sub(r"^>\s*", "", line)
            raw.append(
                {
                    "kind": "quote",
                    "gap": _raw_gap_class(prev_kind, False),
                    "spans": tuple(parse_inline(text_part)),
                }
            )
            prev_kind = "quote"
            list_items = None
            i += 1
            continue
        raw.append(
            {
                "kind": "p",
                "gap": _raw_gap_class(prev_kind, False),
                "spans": tuple(parse_inline(line)),
            }
        )
        prev_kind = "p"
        list_items = None
        i += 1

    blocks: list[NoteBlock] = []
    prev_bottom = 0.0
    for index, item in enumerate(raw):
        kind = item["kind"]
        gap = item["gap"]
        if kind in {"p", "list"}:
            cur_top = 0.0
        elif kind == "rule":
            cur_top = 8.0
        else:
            cur_top = {
                "none": 0.0,
                "before-heading": 14.0,
                "after-heading": 6.0,
                "block": 10.0,
            }[gap]
        cur_bottom = 8.0 if kind == "rule" else 0.0
        collapsed_top = 0.0 if index == 0 else max(prev_bottom, cur_top)
        prev_bottom = cur_bottom
        blocks.append(
            NoteBlock(
                kind=kind,
                top_margin=collapsed_top,
                level=int(item.get("level") or 0),
                text=item.get("text", ""),
                spans=tuple(item.get("spans") or ()),
                items=tuple(item.get("items") or ()),
            )
        )
    return blocks


def default_icon_file() -> str:
    p = Path(__file__).resolve().parent.parent / "assets" / "updater" / "icon.png"
    return str(p)


def resolve_icon_source(plugin: Any, snapshot: dict[str, Any]) -> str:
    data_url = snapshot.get("iconDataUrl") or ""
    if isinstance(data_url, str) and data_url.startswith("data:image/") and ";base64," in data_url:
        try:
            raw_b64 = data_url.split(",", 1)[1]
            payload = base64.b64decode(raw_b64)
            digest = hashlib.sha1(payload).hexdigest()[:12]
            root = plugin._data_root() / "icons"
            root.mkdir(parents=True, exist_ok=True)
            out = root / f"icon-{digest}.png"
            if not out.is_file():
                out.write_bytes(payload)
            return str(out)
        except Exception:
            pass
    icon_path = getattr(plugin, "icon", None)
    if icon_path and Path(str(icon_path)).is_file():
        return str(icon_path)
    return default_icon_file()


def _decode_spans(encoded: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for rec in encoded.split("\x1e"):
        if not rec:
            continue
        fields = rec.split("\x1f")
        while len(fields) < 5:
            fields.append("")
        d: dict[str, Any] = {"text": fields[0]}
        if fields[1] and fields[1] != "0":
            d["size"] = float(fields[1])
        if fields[2] and fields[2] != "0":
            d["weight"] = int(float(fields[2]))
        if fields[3]:
            d["family"] = fields[3]
        if fields[4]:
            d["color"] = fields[4]
        out.append(d)
    return out


class UpdaterNativeController:
    """Owns signals and action flow for one native updater window instance."""

    def __init__(self, plugin: Any, *, theme: str = "system") -> None:
        from pywing.ui import Signal

        self.plugin = plugin
        self.window_id: int | None = None
        self._busy = False
        self.current_state = "idle"
        self.strings: dict[str, str] = {}
        self.current_buttons: list[dict[str, Any]] = []
        self._focused_action: str | None = None
        self.dark = system_dark_mode(theme)
        self.palette = UpdaterPalette.dark() if self.dark else UpdaterPalette.light()

        self.theme_sig = Signal(make_theme(self.dark))
        self.title_sig = Signal("")
        self.message_sig = Signal("")
        self.has_message_sig = self.message_sig.map(lambda s: bool(s))
        self.bar_sig = Signal(False)
        self.progress_sig = Signal(-1.0)
        self.detail_sig = Signal("")
        self.has_detail_sig = self.detail_sig.map(lambda s: bool(s))
        self.notes_sig = Signal(False)
        self.notes_label_sig = Signal("")
        self.notes_blocks_sig: Signal[list[dict[str, Any]]] = Signal([])
        self.checkbox_vis_sig = Signal(False)
        self.checked_sig = Signal(True)
        self.auto_label_sig = Signal("")
        self.icon_source_sig = Signal(default_icon_file())
        self.btn_sigs: dict[str, tuple[Any, Any, Any]] = {
            s[0]: (Signal(False), Signal(True), Signal("")) for s in _BUTTON_SLOTS
        }

    def native_view(self) -> Any:
        from pywing.ui import NativeView

        return NativeView(factory=self._build_root, theme=self.theme_sig)

    def close(self) -> None:
        if self.window_id is None:
            return
        try:
            from pywing.window_api import get_window

            get_window().close(window=self.window_id)
        except Exception:
            pass

    def apply_snapshot(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        if not snapshot:
            return snapshot
        strings = dict(self.strings)
        if isinstance(snapshot.get("strings"), dict):
            strings.update(snapshot["strings"])
        self.strings = strings
        view = build_updater_view(snapshot, strings)
        self.current_state = str(view.get("state") or "idle")
        self.current_buttons = list(view.get("buttons") or [])
        has_notes = bool(view.get("notes"))

        self.title_sig.set(str(view.get("title") or ""))
        self.message_sig.set(str(view.get("message") or ""))
        self.bar_sig.set(bool(view.get("bar")))
        prog = view.get("progress", -1)
        self.progress_sig.set(-1.0 if prog is None else float(prog))
        self.detail_sig.set(str(view.get("detail") or ""))
        self.notes_sig.set(has_notes)
        self.notes_label_sig.set(strings.get("release_notes") or "")
        self.checkbox_vis_sig.set(bool(view.get("checkbox")))
        self.checked_sig.set(bool(view.get("checked", False)))
        self.auto_label_sig.set(strings.get("automatic_downloads") or "")
        self.icon_source_sig.set(resolve_icon_source(self.plugin, snapshot))

        if has_notes:
            self.notes_blocks_sig.set(self._encode_blocks(str(view.get("notes") or "")))
        else:
            self.notes_blocks_sig.set([])

        seen_slots: set[str] = set()
        for b in self.current_buttons:
            slot_id = str(b.get("slot") or b["action"])
            if slot_id not in self.btn_sigs:
                continue
            seen_slots.add(slot_id)
            vis_sig, en_sig, label_sig = self.btn_sigs[slot_id]
            vis_sig.set(True)
            en_sig.set(not bool(b.get("disabled")))
            label_sig.set(str(b.get("label") or ""))
        for slot_id, (vis_sig, _en_sig, _label_sig) in self.btn_sigs.items():
            if slot_id not in seen_slots:
                vis_sig.set(False)
        return snapshot

    def _encode_blocks(self, markdown_text: str) -> list[dict[str, Any]]:
        from pywing.ui.protocol import encode_spans

        out: list[dict[str, Any]] = []
        for idx, block in enumerate(parse_note_blocks(markdown_text)):
            if block.kind == "list":
                items_payload = []
                for j, (mark_text, content_spans) in enumerate(block.items):
                    body_d = [s.to_dict(base_weight=400, base_size=12.0) for s in content_spans]
                    items_payload.append(
                        {
                            "top": 0.0 if j == 0 else 6.0,
                            "mark_text": mark_text,
                            "body_spans": encode_spans(body_d),
                        }
                    )
                out.append(
                    {
                        "idx": idx,
                        "kind": "list",
                        "top": block.top_margin,
                        "items": items_payload,
                    }
                )
            elif block.kind == "code":
                out.append(
                    {
                        "idx": idx,
                        "kind": "code",
                        "top": block.top_margin,
                        "text": block.text,
                    }
                )
            elif block.kind == "rule":
                out.append({"idx": idx, "kind": "rule", "top": block.top_margin})
            else:
                base_w = 700 if block.kind == "heading" else 400
                base_s = (
                    _HEADING_SIZE.get(block.level, 12.0)
                    if block.kind == "heading"
                    else 12.0
                )
                span_dicts = [
                    s.to_dict(base_weight=base_w, base_size=base_s) for s in block.spans
                ]
                out.append(
                    {
                        "idx": idx,
                        "kind": block.kind,
                        "top": block.top_margin,
                        "size": base_s,
                        "spans": encode_spans(span_dicts),
                    }
                )
        return out

    def respond(self, action: str) -> None:
        if action in {"ok", "later"}:
            self.close()
            return
        if action == "cancel":
            if self.current_state == "downloading":
                try:
                    self.plugin.cancel_download()
                except Exception:
                    pass
            self.close()
            return
        if action == "skip":
            try:
                self.plugin.skip_version()
            except Exception:
                pass
            self.close()
            return
        if action == "install":
            if self._busy:
                return
            self._busy = True

            def run_install_flow() -> None:
                try:
                    dl = self.plugin.download()
                    self.apply_snapshot(dl)
                    if dl and dl.get("state") == "downloaded":
                        res = self.plugin.install()
                        self.apply_snapshot(res)
                except Exception as exc:
                    self.apply_snapshot(
                        {
                            "state": "error",
                            "error": str(getattr(exc, "message", "") or exc),
                            "strings": self.strings,
                        }
                    )
                finally:
                    self._busy = False

            threading.Thread(
                target=run_install_flow, name="pywing-updater-install", daemon=True
            ).start()
            return
        if action == "relaunch":

            def run_relaunch() -> None:
                try:
                    res = self.plugin.install()
                    self.apply_snapshot(res)
                except Exception as exc:
                    self.apply_snapshot(
                        {
                            "state": "error",
                            "error": str(getattr(exc, "message", "") or exc),
                            "strings": self.strings,
                        }
                    )

            threading.Thread(
                target=run_relaunch, name="pywing-updater-relaunch", daemon=True
            ).start()
            return
        if action == "check":

            def run_check() -> None:
                try:
                    res = self.plugin.check(user_initiated=True)
                    self.apply_snapshot(res)
                except Exception as exc:
                    self.apply_snapshot(
                        {
                            "state": "error",
                            "error": str(getattr(exc, "message", "") or exc),
                            "strings": self.strings,
                        }
                    )

            threading.Thread(
                target=run_check, name="pywing-updater-check", daemon=True
            ).start()
            return

    def _on_checkbox_change(self, value: bool) -> None:
        self.checked_sig.set(bool(value))
        try:
            self.plugin.set_automatic_downloads(enabled=bool(value))
        except Exception:
            pass

    def _on_key(self, event: Any) -> bool:
        key = int(getattr(event, "key", 0))
        if key == 27:
            target = next(
                (
                    b
                    for b in self.current_buttons
                    if b.get("cancel") and not b.get("disabled")
                ),
                None,
            )
            if target is not None:
                self.respond(str(target["action"]))
                return True
            return False
        if key == 13:
            if self._focused_action is not None:
                return False
            target = next(
                (b for b in self.current_buttons if b.get("default") and not b.get("disabled")),
                None,
            )
            if target is not None:
                self.respond(str(target["action"]))
                return True
        return False

    def _render_block(self, block: dict[str, Any]) -> Any:
        from pywing.ui import RichText, Text

        p = self.palette
        kind = block["kind"]
        top = float(block["top"])
        if kind == "code":
            from pywing.ui import Column

            return Column(
                Text(
                    block["text"],
                    font_size=12.0,
                    font_family=MONO_FAMILY,
                    line_height=19.2,
                    wrap=True,
                    color=p.text,
                    selectable=True,
                    width="fill",
                ),
                background=p.code_bg,
                radius=3.0,
                padding=(8.0, 6.0, 8.0, 6.0),
                width="fill",
                margin=(0.0, top, 0.0, 0.0),
            )
        if kind == "rule":
            from pywing.ui import Column

            return Column(
                width="fill",
                height=1.0,
                background=p.border,
                margin=(0.0, top, 0.0, 0.0),
            )
        if kind == "list":
            from pywing.ui import Column, Row

            rows = []
            for item in block["items"]:
                rows.append(
                    Row(
                        Column(
                            Text(
                                item["mark_text"],
                                font_size=12.0,
                                line_height=19.2,
                                wrap=False,
                                color=p.text,
                                align="right",
                                width="fill",
                            ),
                            width=20.0,
                            min_width=20.0,
                            flex_shrink=0.0,
                            padding=(0.0, 0.0, 6.0, 0.0),
                        ),
                        RichText(
                            _decode_spans(item["body_spans"]),
                            font_size=12.0,
                            line_height=19.2,
                            wrap=True,
                            color=p.text,
                            selectable=True,
                            width="fill",
                            flex_grow=1.0,
                            flex_shrink=1.0,
                        ),
                        width="fill",
                        align="start",
                        margin=(0.0, float(item["top"]), 0.0, 0.0),
                    )
                )
            return Column(*rows, width="fill", margin=(0.0, top, 0.0, 0.0))

        size = float(block.get("size") or 12.0)
        color = p.muted if kind == "quote" else p.text
        rich_margin = (0.0, 0.0, 0.0, 0.0) if kind == "quote" else (0.0, top, 0.0, 0.0)
        rich = RichText(
            _decode_spans(block.get("spans") or ""),
            font_size=size,
            line_height=size * 1.6,
            wrap=True,
            color=color,
            selectable=True,
            width="fill",
            margin=rich_margin,
        )
        if kind == "quote":
            from pywing.ui import Column, Row

            return Row(
                Column(
                    width=3.0,
                    height="fill",
                    background=p.border,
                    radius=1.0,
                    flex_shrink=0.0,
                ),
                rich,
                gap=10.0,
                align="stretch",
                width="fill",
                margin=(0.0, top, 0.0, 0.0),
            )
        return rich

    def _build_root(self) -> Any:
        from pywing.ui import (
            Button,
            Checkbox,
            Column,
            For,
            Image,
            ProgressBar,
            Row,
            Scroll,
            Text,
        )

        p = self.palette

        def make_slot_button(slot_id: str) -> Any:
            _sid, respond_action, _label_key, primary = _SLOT_BY_ID[slot_id]
            vis_sig, en_sig, label_sig = self.btn_sigs[slot_id]
            return Button(
                label_sig,
                on_click=lambda a=respond_action: self.respond(a),
                on_focus=lambda a=respond_action: setattr(self, "_focused_action", a),
                on_blur=lambda a=respond_action: setattr(
                    self,
                    "_focused_action",
                    None if self._focused_action == a else self._focused_action,
                ),
                font_size=13.0,
                font_weight=400,
                color="#ffffff" if primary else p.btn_text,
                background=p.accent if primary else p.btn_bg,
                radius=6.0,
                width=None,
                height=28.0,
                min_width=88.0,
                flex_shrink=0.0,
                enabled=en_sig,
                visible=vis_sig,
                border_color="#00000000" if primary else p.border,
                border_width=1.0,
                hover_factor=0.92 if primary else 0.97,
                pressed_factor=0.93,
                disabled_opacity=0.5,
                opacity=None,
                shadow=p.shadow,
                focus_outline_offset=2.0,
            )

        body = Column(
            Text(
                self.title_sig,
                font_size=14.0,
                font_weight=700,
                line_height=14.0 * 1.4,
                wrap=True,
                color=p.text,
                width="fill",
                margin=(0.0, 0.0, 0.0, 6.0),
            ),
            Text(
                self.message_sig,
                font_size=13.0,
                line_height=13.0 * 1.5,
                wrap=True,
                color=p.text,
                selectable=True,
                width="fill",
                visible=self.has_message_sig,
                margin=(0.0, 0.0, 0.0, 8.0),
            ),
            Column(
                ProgressBar(
                    self.progress_sig,
                    track_color=p.track,
                    fill_color=p.accent,
                    width="fill",
                    height=8.0,
                    radius=4.0,
                ),
                padding=(0.0, 8.0, 0.0, 4.0),
                width="fill",
                visible=self.bar_sig,
            ),
            Text(
                self.detail_sig,
                font_size=11.0,
                line_height=11.0 * 1.4,
                wrap=True,
                color=p.muted,
                selectable=True,
                width="fill",
                visible=self.has_detail_sig,
            ),
            Column(
                Text(
                    self.notes_label_sig,
                    font_size=12.0,
                    font_weight=700,
                    line_height=12.0 * 1.45,
                    color=p.text,
                    width="fill",
                    flex_shrink=0.0,
                    margin=(0.0, 0.0, 0.0, 6.0),
                ),
                Scroll(
                    Column(
                        For(
                            self.notes_blocks_sig,
                            key=lambda b: int(b["idx"]),
                            child=self._render_block,
                        ),
                        width="fill",
                        gap=0.0,
                    ),
                    orientation="vertical",
                    width="fill",
                    height="fill",
                    flex_grow=1.0,
                    flex_shrink=1.0,
                    flex_basis=0.0,
                    min_height=0.0,
                    background=p.panel,
                    border_color=p.border,
                    border_width=1.0,
                    radius=6.0,
                    padding=(14.0, 10.0, 14.0, 10.0),
                ),
                padding=(0.0, 8.0, 0.0, 0.0),
                visible=self.notes_sig,
                flex_grow=1.0,
                flex_shrink=1.0,
                flex_basis=0.0,
                min_height=0.0,
                width="fill",
            ),
            Column(
                Checkbox(
                    self.checked_sig,
                    label=self.auto_label_sig,
                    on_change=self._on_checkbox_change,
                    color=p.accent,
                    text_color=p.text,
                    font_size=13.0,
                    gap=8.0,
                ),
                padding=(0.0, 12.0, 0.0, 0.0),
                visible=self.checkbox_vis_sig,
                width="fill",
                flex_shrink=0.0,
            ),
            flex_grow=1.0,
            flex_shrink=1.0,
            height="fill",
            min_height=0.0,
            min_width=0.0,
            width="fill",
            gap=0.0,
        )

        return Column(
            Row(
                Image(
                    self.icon_source_sig,
                    width=64.0,
                    height=64.0,
                    radius=12.0,
                    flex_shrink=0.0,
                ),
                body,
                gap=20.0,
                align="stretch",
                flex_grow=1.0,
                flex_shrink=1.0,
                flex_basis=0.0,
                min_height=0.0,
                width="fill",
            ),
            Row(
                make_slot_button("skip"),
                Column(width="fill", height=1.0, flex_grow=1.0),
                *[make_slot_button(sid) for sid in _RIGHT_SLOT_IDS],
                gap=10.0,
                align="center",
                padding=(0.0, 2.0, 0.0, 0.0),
                flex_shrink=0.0,
                width="fill",
            ),
            gap=14.0,
            padding=(24.0, 20.0, 24.0, 22.0),
            background=p.win_bg,
            width="fill",
            height="fill",
            on_key=self._on_key,
        )

    def start_boot(self, *, auto_check: bool) -> None:
        try:
            initial = self.plugin.info()
            self.apply_snapshot(initial)
            state = initial.get("state")
            if auto_check and state not in {"installing", "downloading"}:

                def run_check() -> None:
                    try:
                        res = self.plugin.check(user_initiated=True)
                        self.apply_snapshot(res)
                    except Exception as exc:
                        self.apply_snapshot(
                            {
                                "state": "error",
                                "error": str(getattr(exc, "message", "") or exc),
                                "strings": self.strings,
                            }
                        )

                threading.Thread(
                    target=run_check, name="pywing-updater-boot-check", daemon=True
                ).start()
        except Exception as exc:
            self.apply_snapshot(
                {
                    "state": "error",
                    "error": str(getattr(exc, "message", "") or exc),
                    "strings": self.strings,
                }
            )
