"""Opt-in SQLite database plugin backed by the Python standard library.

Enable with ``[plugins.sqlite]`` in ``pywing.toml`` (or instantiate ``sqlite()``
directly from Python). Because fastbuild collects plugin import targets and
scans them during stdlib pruning, ``sqlite3`` is only bundled when this plugin
is enabled.
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from pywing.paths import user_data_dir
from pywing.plugins.base import Plugin, PluginContext


class SqlitePlugin(Plugin):
    name = "sqlite"

    def __init__(
        self,
        path: str | Path | None = None,
        *,
        app_id: str = "pywing-app",
        filename: str = "app.db",
        foreign_keys: bool = True,
        wal: bool = True,
    ) -> None:
        super().__init__()
        if path is not None and not isinstance(path, (str, Path)):
            raise TypeError("sqlite path must be a string or Path")
        if path is not None and str(path).strip() == "":
            raise ValueError("sqlite path must be non-empty when provided")
        if not filename.strip():
            raise ValueError("sqlite filename must be non-empty")
        self._explicit_path = str(path) if path is not None else None
        self._app_id = app_id
        self._filename = filename
        self._foreign_keys = bool(foreign_keys)
        self._wal = bool(wal)
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None

    @property
    def database_path(self) -> str:
        if self._explicit_path is not None:
            return self._explicit_path
        return str(user_data_dir(self._app_id) / self._filename)

    def open(self) -> sqlite3.Connection:
        with self._lock:
            if self._conn is not None:
                return self._conn
            db_path = self.database_path
            if db_path != ":memory:":
                Path(db_path).parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(db_path, check_same_thread=False, timeout=15.0)
            conn.row_factory = sqlite3.Row
            if self._foreign_keys:
                conn.execute("PRAGMA foreign_keys = ON")
            if self._wal and db_path != ":memory:":
                conn.execute("PRAGMA journal_mode = WAL")
            self._conn = conn
            return conn

    @property
    def connection(self) -> sqlite3.Connection:
        return self.open()

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def on_startup(self, ctx: PluginContext) -> bool:
        super().on_startup(ctx)
        if self._explicit_path is None:
            app_name = getattr(ctx.app, "app_id", None) or self._app_id
            if not self._explicit_path:
                self._app_id = str(app_name)
        self.open()
        return True

    def on_shutdown(self) -> None:
        self.close()

    def query(
        self, sql: str, params: Sequence[Any] | None = None
    ) -> list[dict[str, Any]]:
        with self._lock:
            cursor = self.open().execute(sql, tuple(params or ()))
            try:
                return [dict(row) for row in cursor.fetchall()]
            finally:
                cursor.close()

    def query_one(
        self, sql: str, params: Sequence[Any] | None = None
    ) -> dict[str, Any] | None:
        with self._lock:
            cursor = self.open().execute(sql, tuple(params or ()))
            try:
                row = cursor.fetchone()
                return dict(row) if row is not None else None
            finally:
                cursor.close()

    def scalar(self, sql: str, params: Sequence[Any] | None = None) -> Any:
        row = self.query_one(sql, params)
        if not row:
            return None
        return next(iter(row.values()))

    def execute(self, sql: str, params: Sequence[Any] | None = None) -> int:
        with self._lock:
            conn = self.open()
            cursor = conn.execute(sql, tuple(params or ()))
            try:
                conn.commit()
                return int(cursor.rowcount)
            finally:
                cursor.close()

    def executemany(self, sql: str, seq_of_params: Sequence[Sequence[Any]]) -> int:
        with self._lock:
            conn = self.open()
            cursor = conn.executemany(sql, [tuple(p) for p in seq_of_params])
            try:
                conn.commit()
                return int(cursor.rowcount)
            finally:
                cursor.close()

    def executescript(self, sql_script: str) -> None:
        with self._lock:
            self.open().executescript(sql_script)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = self.open()
            try:
                yield conn
                conn.commit()
            except BaseException:
                conn.rollback()
                raise

    def commands(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "query_one": self.query_one,
            "execute": self.execute,
            "execute_script": self.executescript,
        }


def sqlite(
    path: str | Path | None = None,
    *,
    app_id: str = "pywing-app",
    filename: str = "app.db",
    foreign_keys: bool = True,
    wal: bool = True,
) -> SqlitePlugin:
    """Create a built-in ``sqlite`` plugin instance."""
    return SqlitePlugin(
        path,
        app_id=app_id,
        filename=filename,
        foreign_keys=foreign_keys,
        wal=wal,
    )
