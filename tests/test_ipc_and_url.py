from __future__ import annotations

from pathlib import Path

from pywing.commands import CommandRegistry, call_command, command, get_global_registry
from pywing.ipc import IpcRouter
from pywing.protocol import resolve_url


def test_resolve_http_passthrough() -> None:
    assert resolve_url("https://example.com/x", Path.cwd()) == "https://example.com/x"


def test_resolve_local_file(tmp_path: Path) -> None:
    html = tmp_path / "index.html"
    html.write_text("<html></html>", encoding="utf-8")
    uri = resolve_url("index.html", tmp_path, asset_root=tmp_path)
    assert uri == "pywing://localhost/index.html"


def test_command_and_router() -> None:
    registry = CommandRegistry()

    def greet(name: str = "world") -> str:
        return f"Hi {name}"

    registry.register("greet", greet)
    router = IpcRouter(registry)
    response = router.handle_message(
        {"id": "1", "cmd": "greet", "args": {"name": "Ada"}}
    )
    assert response == {"id": "1", "ok": True, "result": "Hi Ada"}


def test_unknown_command() -> None:
    router = IpcRouter(CommandRegistry())
    response = router.handle_message({"id": "2", "cmd": "nope", "args": {}})
    assert response["ok"] is False
    assert response["id"] == "2"


def test_global_command_decorator() -> None:
    # Use a unique name to avoid colliding with example imports.
    @command(name="_test_ping_only")
    def _ping() -> str:
        return "pong"

    assert call_command(get_global_registry(), "_test_ping_only", {}) == "pong"
