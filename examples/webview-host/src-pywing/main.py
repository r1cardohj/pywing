from __future__ import annotations

from pathlib import Path

from pywing import App, Menu, MenuItem, command

ROOT = Path(__file__).resolve().parents[1]


@command
def greet(name: str = "world") -> str:
    return f"Hello, {name}!"


@command
def add(a: int, b: int) -> int:
    return int(a) + int(b)


app = App(
    url="pywing://localhost/",
    base_dir=ROOT,
    menu=Menu(
        (
            MenuItem(
                "app",
                "App",
                submenu=Menu(
                    (MenuItem("quit", "Quit", action="quit"),)
                ),
            ),
        )
    ),
)

if __name__ == "__main__":
    app.run()
