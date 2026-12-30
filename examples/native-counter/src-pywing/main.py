from __future__ import annotations

from pywing import App, Button, Column, NativeView, Row, Signal, Text

count = Signal(0)


def counter():
    return Column(
        Row(
            Text("Flex Counter", font_size=24),
            Text(count.map(lambda value: f"Count {value}"), color="#2563eb"),
            justify="space-between",
            align="center",
            width="fill",
        ),
        Row(
            Column(
                Text("Content", color="#64748b"),
                Text(count.map(str), font_size=56),
                Text("flex_grow=1 · min_width=220", color="#64748b"),
                flex_grow=1,
                min_width=220,
                padding=24,
                gap=12,
                background="#ffffff",
                align="start",
                justify="center",
            ),
            Column(
                Text("Controls · basis 180", color="#64748b"),
                Button(
                    "Increment",
                    on_click=lambda: count.update(lambda value: value + 1),
                    width="fill",
                    height=40,
                ),
                Button(
                    "Reset",
                    on_click=lambda: count.set(0),
                    width="fill",
                    height=40,
                    background="#475569",
                ),
                flex_basis=180,
                flex_shrink=0,
                padding=20,
                gap=12,
                background="#e2e8f0",
                align="stretch",
                justify="center",
            ),
            gap=16,
            flex_grow=1,
            wrap=True,
            align="stretch",
            align_content="stretch",
            width="fill",
        ),
        gap=20,
        padding=24,
        width="fill",
        height="fill",
        background="#f1f5f9",
    )


if __name__ == "__main__":
    App(
        title="pywing flex counter",
        width=640,
        height=360,
        content=NativeView(counter),
        splash=False,
    ).run()
