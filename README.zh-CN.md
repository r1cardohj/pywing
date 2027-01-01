# pywing

[![PyPI](https://img.shields.io/pypi/v/pywing.svg)](https://pypi.org/project/pywing/)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-blue.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[English](README.md) | 中文

pywing 是一个用于 **Windows 和 macOS** 的纯原生 Python 桌面 UI 框架。界面和逻辑都用 Python 编写（`NativeView`、`Signal` 和原生组件），由 C++ 宿主与自绘原生 UI 引擎渲染窗口——没有 WebView、HTML 或 JS 构建链。不支持 Linux（`pywing.platforms.linux` 仅为占位目录）。

## 快速开始

```bash
pip install pywing
pyw new myapp
cd myapp
pyw dev
```

也可以直接写 Python：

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

执行 `pyw build` 可打包为独立应用。

## 文档

所有概念、组件、插件、`pywing.toml` 配置、打包、测试与自动化说明都见文档站：

- [中文用户指南](docs/zh/index.md) · [中文 API](docs/zh/api.md) · [English Guide](docs/index.md) · [English API](docs/api.md)
- [示例项目](examples/)
- [更新日志](CHANGELOG.md)

## 许可证

MIT — 见 [LICENSE](LICENSE)。
