"""Django Polls 快速上手风格的 pywing 原生 UI 示例入口。

演示组件：RadioGroup、Router、TextField、Signal/For/Show/ProgressBar，以及
通过 pywing.toml [plugins.sqlite] 按需启用的标准库 SQLite 插件（数据文件位于
user_data_dir 目录，不会写进安装目录）。
"""

from __future__ import annotations

from pathlib import Path

from pages import detail_page, list_page, results_page
from store import PollsStore

from pywing import App
from pywing.plugins.sqlite import SqlitePlugin
from pywing.ui import NativeView, Router

ROOT = Path(__file__).resolve().parent.parent


def build_root(store: PollsStore) -> Router:
    holder: dict[str, Router] = {}
    routes = {
        "list": lambda _p: list_page(store, holder["router"]),
        "detail": lambda p: detail_page(store, holder["router"], p),
        "results": lambda p: results_page(store, holder["router"], p),
    }
    router = Router(routes, initial="list", width="fill", height="fill", background="#f1f5f9")
    holder["router"] = router
    return router


def main() -> None:
    app = App(
        base_dir=ROOT,
        title="Pywing Polls — Django 投票教程原生版",
        width=980,
        height=700,
        content=None,
        splash=False,
    )
    db = next((p for p in app.plugins.plugins if isinstance(p, SqlitePlugin)), None)
    if db is None:
        raise RuntimeError("sqlite plugin not loaded; check [plugins.sqlite] in pywing.toml")

    store = PollsStore(db)
    store.init()
    app.content = NativeView(lambda: build_root(store))
    app.run()


if __name__ == "__main__":
    main()
