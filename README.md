# pywing

[![PyPI](https://img.shields.io/pypi/v/pywing.svg)](https://pypi.org/project/pywing/)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-blue.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

English | [中文](README.zh-CN.md)

pywing is a pure native Python desktop UI framework for **Windows and macOS**. You write UI and logic in Python with `NativeView`, `Signal`, and native widgets; a C++ host with a self-drawn native UI engine renders the window — no WebView, HTML, or JS build chain. Linux is not supported (`pywing.platforms.linux` is only an unsupported placeholder).

## Quickstart

```bash
pip install pywing
pyw new myapp
cd myapp
pyw dev
```

Or write it directly:

```python
from pywing import App, Button, Column, NativeView, Signal, Text

count = Signal(0)


def build():
    return Column(
        Text(count.map(lambda n: f"Count: {n}"), font_size=24),
        Button("Increment", on_click=lambda: count.update(lambda n: n + 1)),
        gap=12,
        padding=24,
    )


App(title="Counter", content=NativeView(build)).run()
```

Package a standalone bundle with `pyw build`.

## Documentation

All concepts, widgets, plugins, `pywing.toml` options, packaging, testing, and automation live in the docs:

- [User guide](docs/index.md) · [API reference](docs/api.md) · [中文文档](docs/zh/index.md) · [中文 API](docs/zh/api.md)
- [Examples](examples/)
- [Changelog](CHANGELOG.md)

## License

MIT — see [LICENSE](LICENSE).
