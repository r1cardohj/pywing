"""Automation driver shared by the Windows and macOS native UI backends."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from typing import Any

from pywing.ui.native import POINTER_DOWN, POINTER_UP
from pywing.ui.protocol import MOD_ALT, MOD_CTRL, MOD_SHIFT

_KEY_MAP = {
    "backspace": 8,
    "tab": 9,
    "enter": 13,
    "return": 13,
    "escape": 27,
    "esc": 27,
    "space": 32,
    "pageup": 33,
    "pagedown": 34,
    "end": 35,
    "home": 36,
    "left": 37,
    "up": 38,
    "right": 39,
    "down": 40,
    "delete": 46,
}


def _key_code(text: str) -> int:
    normalized = text.strip().lower()
    if normalized in _KEY_MAP:
        return _KEY_MAP[normalized]
    if len(normalized) == 1 and normalized.isalnum():
        return ord(normalized.upper())
    raise ValueError(f"unsupported native key: {text!r}")


def _key_combo(combo: str) -> tuple[int, int]:
    parts = [part.strip() for part in combo.split("+") if part.strip()]
    if not parts:
        raise ValueError("empty key combo")
    modifiers = 0
    for modifier in parts[:-1]:
        name = modifier.lower()
        if name in {"ctrl", "control", "cmd", "command", "cmdorctrl", "meta"}:
            modifiers |= MOD_CTRL
        elif name == "shift":
            modifiers |= MOD_SHIFT
        elif name in {"alt", "option"}:
            modifiers |= MOD_ALT
        else:
            raise ValueError(f"unsupported key modifier: {modifier!r}")
    return _key_code(parts[-1]), modifiers


class NativeAutomationDriver:
    kind = "native"

    def __init__(self, backend: Any, post: Callable[[Callable[[], Any]], Any]) -> None:
        self._backend = backend
        self._post = post
        self._refs_lock = threading.RLock()
        self._refs: dict[str, dict[str, int]] = {}

    @property
    def _context(self) -> Any:
        context = self._backend.context
        if context is None:
            raise RuntimeError("native window is closed")
        return context

    def _format_entries(
        self, session: str, *, interactive: bool = False, full: bool = False
    ) -> list[dict[str, Any]]:
        nodes = self._context.snapshot()
        if interactive:
            nodes = [node for node in nodes if node.get("focusable")]
        refs: dict[str, int] = {}
        entries: list[dict[str, Any]] = []
        for index, node in enumerate(nodes, 1):
            ref = f"@e{index}"
            role = str(node.get("role") or "group")
            value = str(node.get("value") or "")
            text = str(node.get("text") or "")
            placeholder = str(node.get("placeholder") or "")
            label = text or (placeholder if role == "textbox" else "")
            line = f'{ref} [{role}] {json.dumps(label, ensure_ascii=False)}'
            if role == "textbox" and value and label != value:
                line += f" value={json.dumps(value, ensure_ascii=False)}"
            if node.get("focused"):
                line += " [focused]"
            entry = {
                "ref": ref,
                "line": line,
                "indent": int(node.get("depth") or 0),
                "node": int(node["id"]),
                "role": role,
                "text": text,
                "value": value,
                "placeholder": placeholder,
                "bounds": node["bounds"],
                "enabled": bool(node.get("enabled", True)),
                "focused": bool(node.get("focused")),
            }
            if full:
                entry["parent"] = node.get("parent")
                entry["composing"] = bool(node.get("composing"))
            refs[ref] = int(node["id"])
            entries.append(entry)
        with self._refs_lock:
            self._refs[session] = refs
        return entries

    def snapshot(
        self, session: str, *, interactive: bool = False, full: bool = False
    ) -> dict[str, Any]:
        entries = self._post(
            lambda: self._format_entries(session, interactive=interactive, full=full)
        )
        return {"entries": entries, "title": "", "url": ""}

    def _find_node(self, session: str, selector: Any) -> dict[str, Any]:
        nodes = self._context.snapshot()
        node_id: int | None = None
        if isinstance(selector, dict):
            candidates = nodes
            for key, value in selector.items():
                if key == "role":
                    candidates = [n for n in candidates if n.get("role") == value]
                elif key in ("text", "value"):
                    candidates = [
                        n
                        for n in candidates
                        if str(value).lower() in str(n.get(key) or "").lower()
                    ]
            if not candidates:
                raise RuntimeError(f"native selector did not match any node: {selector!r}")
            return candidates[0]
        selector_text = str(selector or "").strip()
        if selector_text.lower().startswith(("@e", "e")) and selector_text.lstrip("@e").isdigit():
            canonical = selector_text.lower()
            if not canonical.startswith("@"):
                canonical = "@" + canonical
            with self._refs_lock:
                node_id = self._refs.get(session, {}).get(canonical)
            if node_id is None:
                raise RuntimeError(f"unknown or stale native ref {selector!r}; run snapshot again")
            for node in nodes:
                if int(node["id"]) == node_id:
                    return node
            raise RuntimeError(f"native ref {selector!r} no longer exists; run snapshot again")
        if selector_text.lower().startswith("role="):
            role = selector_text.split("=", 1)[1].strip().lower()
            for node in nodes:
                if node.get("role") == role:
                    return node
        needle = selector_text[5:] if selector_text.lower().startswith("text=") else selector_text
        for node in nodes:
            haystacks = (node.get("text"), node.get("value"), node.get("placeholder"))
            if needle and any(str(value or "").lower() == needle.lower() for value in haystacks):
                return node
        for node in nodes:
            haystacks = (node.get("text"), node.get("value"), node.get("placeholder"))
            if needle and any(needle.lower() in str(value or "").lower() for value in haystacks):
                return node
        raise RuntimeError(f"native selector did not match any node: {selector!r}")

    def _click_node(self, node_id: int) -> None:
        bounds = self._context.node_bounds(node_id)
        x = bounds["x"] + bounds["width"] / 2
        y = bounds["y"] + bounds["height"] / 2
        self._context.pointer(POINTER_DOWN, x, y, 1)
        self._context.pointer(POINTER_UP, x, y, 1)
        self._backend.drain_events()

    def _key(self, key: int, modifiers: int) -> None:
        self._context.key(key, modifiers, down=True)
        self._context.key(key, modifiers, down=False)
        self._backend.drain_events()

    def _perform(self, action: str, session: str, params: dict[str, Any]) -> dict[str, Any]:
        selector = params.get("selector")
        if action == "type":
            text = params.get("text") if "text" in params else params.get("value")
            self._context.text(str(text or ""))
            self._backend.drain_events()
            return {}
        if action == "eval":
            raise RuntimeError("eval is only supported for WebView windows")
        if action == "key" and not selector:
            self._send_keys(params.get("keys"))
            return {}

        node = self._find_node(session, selector)
        node_id = int(node["id"])
        if action in ("click", "press"):
            self._click_node(node_id)
        elif action == "fill":
            if node.get("role") != "textbox":
                raise RuntimeError(f"cannot fill non-textbox native node {node_id}")
            self._click_node(node_id)
            self._key(ord("A"), MOD_CTRL)
            self._context.text(str(params.get("value") or ""))
            self._backend.drain_events()
        elif action == "key":
            self._click_node(node_id)
            self._send_keys(params.get("keys"))
        elif action == "text":
            return {"value": node.get("value") if node.get("role") == "textbox" else node.get("text", "")}
        else:
            raise RuntimeError(f"unsupported native automation action: {action}")

        self._context.frame()
        self._backend.drain_events()
        return {}

    def _send_keys(self, keys: Any) -> None:
        key_list = [keys] if isinstance(keys, str) else list(keys or [])
        for combo in key_list:
            key, modifiers = _key_combo(str(combo))
            self._key(key, modifiers)
        self._context.frame()

    def _wait_for_idle(self, session: str, interactive: bool, full: bool) -> list[dict[str, Any]]:
        deadline = time.monotonic() + 8.0
        previous: str | None = None
        time.sleep(0.05)
        while time.monotonic() < deadline:
            signature, settled = self._post(self._snapshot_state)
            if signature == previous and settled:
                return self._post(
                    lambda: self._format_entries(session, interactive=interactive, full=full)
                )
            previous = signature
            time.sleep(0.05)
        return self._post(
            lambda: self._format_entries(session, interactive=interactive, full=full)
        )

    def _snapshot_state(self) -> tuple[str, bool]:
        nodes = self._context.snapshot()
        settled = not any(node.get("composing") for node in nodes)
        return json.dumps(nodes, sort_keys=True), settled

    def action(self, action: str, *, session: str, params: dict[str, Any]) -> dict[str, Any]:
        interactive = bool(params.get("interactive", False))
        full = bool(params.get("full", False))
        result = self._post(lambda: self._perform(action, session, params))
        if action == "text":
            return result
        if params.get("settle"):
            entries = self._wait_for_idle(session, interactive, full)
            return {"entries": entries, "settled": True}
        return result

    def screenshot(self, path: str) -> None:
        self._post(lambda: self._context.capture_png(path))
