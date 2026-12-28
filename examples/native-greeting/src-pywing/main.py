from __future__ import annotations

from pywing import App, Button, Column, NativeView, Row, Signal, Text, TextInput

name = Signal("")
greeting = Signal("Hello!")


def update_greeting() -> None:
    value = name.value.strip()
    greeting.set(f"Hello, {value}!" if value else "Hello, friend!")


def clear() -> None:
    name.set("")
    greeting.set("Hello!")


def greeting_view():
    return Column(
        Text("Say hello", font_size=28),
        Text(greeting, font_size=32, color="#2563eb"),
        TextInput(
            name,
            placeholder="Enter your name",
            on_submit=update_greeting,
            width="fill",
            height=42,
            font_size=18,
        ),
        Row(
            Button(
                "Greet",
                on_click=update_greeting,
                height=40,
                flex_grow=1,
            ),
            Button(
                "Clear",
                on_click=clear,
                width=100,
                height=40,
                flex_shrink=0,
                background="#475569",
            ),
            gap=12,
            width="fill",
        ),
        gap=18,
        padding=28,
        width="fill",
        height="fill",
        background="#f8fafc",
    )


if __name__ == "__main__":
    App(
        title="pywing native greeting",
        width=520,
        height=300,
        content=NativeView(greeting_view),
        splash=False,
    ).run()
