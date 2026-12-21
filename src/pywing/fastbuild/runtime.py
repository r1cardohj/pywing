"""Cached python-build-standalone runtime management for fast builds."""

from __future__ import annotations

import os
import platform
import re
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

from .files import replace_path

LogFn = Callable[[str], None]

PBS_RELEASES = "https://github.com/astral-sh/python-build-standalone/releases"
USER_AGENT = "pywing-fastbuild"
_DOWNLOAD_ATTEMPTS = 3


def say(log: LogFn | None, message: str) -> None:
    (log or (lambda text: print(text, flush=True)))(message)


def cache_root() -> Path:
    override = os.environ.get("PYWING_CACHE_DIR")
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return base / "pywing" / "cache"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "pywing"
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "pywing"


def runtime_triple() -> str:
    machine = platform.machine().lower()
    if machine in {"arm64", "aarch64"}:
        arch = "aarch64"
    elif machine in {"x86_64", "amd64"}:
        arch = "x86_64"
    else:
        raise RuntimeError(f"unsupported CPU architecture for fast build: {machine}")

    if sys.platform == "darwin":
        return f"{arch}-apple-darwin"
    if sys.platform == "win32":
        return f"{arch}-pc-windows-msvc"
    if sys.platform.startswith("linux"):
        return f"{arch}-unknown-linux-gnu"
    raise RuntimeError(f"unsupported platform for fast build: {sys.platform}")


def runtime_python(runtime_dir: Path) -> Path:
    if sys.platform == "win32":
        return runtime_dir / "python.exe"
    return runtime_dir / "bin" / "python3"


_WINDOWS_PYTHON_DLL = re.compile(r"python3(\d+)\.dll", re.IGNORECASE)


def find_windows_python_dll(runtime_dir: Path) -> Path | None:
    """Return the versioned CPython DLL (python3XX.dll) inside *runtime_dir*.

    ``python3.dll`` is the stable-ABI forwarder and is ignored. When several
    versioned DLLs are present, the highest minor version wins.
    """
    matches: list[tuple[int, Path]] = []
    try:
        candidates = list(runtime_dir.glob("python3*.dll"))
    except OSError:
        return None
    for candidate in candidates:
        match = _WINDOWS_PYTHON_DLL.fullmatch(candidate.name)
        if match is None or not candidate.is_file():
            continue
        matches.append((int(match.group(1)), candidate))
    if not matches:
        return None
    matches.sort(key=lambda item: item[0])
    return matches[-1][1]


def ensure_windows_python_dll(runtime_dir: Path) -> Path:
    """Require the embeddable CPython DLL used by the Windows launcher."""
    dll = find_windows_python_dll(runtime_dir)
    if dll is None:
        raise RuntimeError(
            f"bundled Windows runtime is missing python3*.dll under {runtime_dir}"
        )
    return dll


def runtime_python_series(runtime_dir: Path) -> tuple[int, int] | None:
    """Best-effort major/minor detection for a cached runtime directory."""
    lib = runtime_dir / "lib"
    if lib.is_dir():
        for candidate in sorted(lib.glob("python*")):
            if not candidate.is_dir():
                continue
            match = re.fullmatch(r"python(\d+)\.(\d+)", candidate.name)
            if match:
                return int(match.group(1)), int(match.group(2))
    dll = find_windows_python_dll(runtime_dir)
    if dll is not None:
        match = _WINDOWS_PYTHON_DLL.fullmatch(dll.name)
        if match:
            return 3, int(match.group(1))
    return None


def runtime_python_version(runtime_dir: Path) -> str:
    """Runtime Python patch version from the cache marker, or the build host."""
    marker = runtime_dir / ".pywing-runtime"
    try:
        text = marker.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        text = ""
    match = re.search(r"cpython-(\d+\.\d+\.\d+)\+", text)
    if match:
        return match.group(1)
    return f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"


def _http_request(url: str, *, method: str = "GET", timeout: float = 60.0):
    request = urllib.request.Request(
        url, method=method, headers={"User-Agent": USER_AGENT}
    )
    return urllib.request.urlopen(request, timeout=timeout)


def _download_file(
    url: str,
    dest: Path,
    *,
    attempts: int = _DOWNLOAD_ATTEMPTS,
    log: LogFn | None = None,
) -> None:
    """Download *url* to *dest*, verifying length and retrying truncation."""
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            with _http_request(url, timeout=300.0) as response, dest.open("wb") as out:
                headers = getattr(response, "headers", None)
                raw_length = (
                    headers.get("Content-Length") if headers is not None else None
                )
                try:
                    expected = int(raw_length) if raw_length is not None else None
                except (TypeError, ValueError):
                    expected = None
                written = 0
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    written += len(chunk)
            if written == 0:
                raise OSError("download returned no data")
            if expected is not None and written != expected:
                raise OSError(
                    f"incomplete download: expected {expected} bytes, got {written}"
                )
            return
        except Exception as exc:
            if (
                isinstance(exc, urllib.error.HTTPError)
                and 400 <= exc.code < 500
                and exc.code not in (408, 429)
            ):
                raise
            last_error = exc
            dest.unlink(missing_ok=True)
            if attempt >= attempts:
                break
            say(
                log,
                f"[fast] download failed ({exc}); retrying "
                f"({attempt + 1}/{attempts})",
            )
            time.sleep(min(2.0 * attempt, 5.0))
    raise RuntimeError(f"failed to download runtime: {last_error}") from last_error


def resolve_runtime_asset(minor: str, triple: str, *, log: LogFn | None = None) -> str:
    """Return the download URL for a pinned python-build-standalone runtime."""
    override = os.environ.get("PYWING_PBS_ASSET_URL")
    if override:
        return override

    release = os.environ.get("PYWING_PBS_RELEASE", "").strip()
    if not release:
        with _http_request(f"{PBS_RELEASES}/latest", method="HEAD") as response:
            final_url = response.geturl()
        release = final_url.rstrip("/").rsplit("/", 1)[-1]
        if not release or release == "latest":
            raise RuntimeError("could not resolve latest python-build-standalone release")

    html_url = f"{PBS_RELEASES}/expanded_assets/{urllib.parse.quote(release)}"
    with _http_request(html_url) as response:
        html = response.read().decode("utf-8", errors="replace")

    pattern = re.compile(
        r"cpython-"
        + re.escape(minor)
        + r"\.\d+\+\d+-"
        + re.escape(triple)
        + r"-install_only(?:_stripped)?\.tar\.gz"
    )
    assets = sorted(set(pattern.findall(html)))
    if not assets:
        raise RuntimeError(
            f"no python-build-standalone asset for Python {minor} ({triple}) "
            f"in release {release}"
        )
    stripped = [item for item in assets if item.endswith("_stripped.tar.gz")]
    asset = (stripped or assets)[-1]
    say(log, f"[fast] runtime asset: {asset} ({release})")
    return (
        f"{PBS_RELEASES}/download/{urllib.parse.quote(release)}/"
        f"{urllib.parse.quote(asset, safe='+')}"
    )


def _safe_extract_tar(archive: Path, dest: Path) -> None:
    import tarfile

    root = dest.resolve()
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar.getmembers():
            target = (dest / member.name).resolve()
            if target != root and root not in target.parents:
                raise RuntimeError(f"unsafe path in runtime archive: {member.name}")
        if hasattr(tarfile, "data_filter"):
            tar.extractall(dest, filter="data")
        else:  # pragma: no cover - Python < 3.12 fallback
            tar.extractall(dest)


def _remove_path(path: Path) -> int:
    """Remove a file/dir and return approximate bytes freed."""
    if not path.exists() and not path.is_symlink():
        return 0
    if path.is_dir() and not path.is_symlink():
        size = sum(
            item.stat().st_size for item in path.rglob("*") if item.is_file()
        )
        shutil.rmtree(path)
        return size
    size = path.stat().st_size if path.is_file() else 0
    path.unlink()
    return size


_RUNTIME_PRUNE_VERSION = "2"


def _write_runtime_marker(marker: Path, source: str) -> None:
    source_line = source.splitlines()[0] if source.strip() else ""
    marker.write_text(
        f"{source_line}\npruned={_RUNTIME_PRUNE_VERSION}\n", encoding="utf-8"
    )


def _prune_runtime(runtime_dir: Path, *, log: LogFn | None = None) -> None:
    """Drop runtime pieces a pywing app never needs (pip, Tk, docs, headers)."""
    posix_lib = runtime_dir / "lib"
    posix_py_dir: Path | None = None
    if posix_lib.is_dir():
        py_dirs = sorted(p for p in posix_lib.glob("python*") if p.is_dir())
        posix_py_dir = next(
            (
                p
                for p in py_dirs
                if p.name.startswith("python") and p.name[6:7].isdigit()
            ),
            None,
        )
    windows_lib = runtime_dir / "Lib"
    windows_layout = posix_py_dir is None and windows_lib.is_dir()
    py_dir = windows_lib if windows_layout else posix_py_dir
    targets: list[Path] = [
        runtime_dir / "include",
        runtime_dir / "share",
    ]
    if not windows_layout:
        targets.append(posix_lib / "pkgconfig")
    if py_dir is not None:
        for name in (
            "ensurepip",
            "idlelib",
            "tkinter",
            "turtledemo",
            "lib2to3",
            "pydoc_data",
            "site-packages",
            "test",
        ):
            targets.append(py_dir / name)
        targets.extend(py_dir.glob("config-*"))
    if windows_layout:
        # Never glob ``runtime/lib`` on Windows: it resolves to ``Lib`` on a
        # case-insensitive filesystem, and patterns such as ``thread*`` would
        # delete stdlib modules like ``threading.py``.
        for pattern in ("tcl*", "tk*"):
            targets.extend(runtime_dir.glob(pattern))
        dlls = runtime_dir / "DLLs"
        if dlls.is_dir():
            for pattern in ("tcl*.dll", "tk*.dll", "_tkinter.pyd"):
                targets.extend(dlls.glob(pattern))
    else:
        for pattern in (
            "tcl*",
            "tk*",
            "itcl*",
            "thread*",
            "libtcl*",
            "libtk*",
            "libpython*",
        ):
            targets.extend(posix_lib.glob(pattern))
    bin_dir = runtime_dir / "bin"
    if bin_dir.is_dir():
        for item in bin_dir.iterdir():
            if item.name not in {"python", "python3", "python3.12", "python.exe"}:
                if item.name.startswith(
                    ("2to3", "idle", "pip", "pydoc", "python3-config", "python3.12-config")
                ):
                    targets.append(item)

    freed = sum(_remove_path(path) for path in targets)
    if freed:
        say(log, f"[fast] pruned runtime: freed {freed / (1024 * 1024):.1f} MB")


def ensure_runtime(*, log: LogFn | None = None) -> Path:
    """Download (once) and return the cached CPython runtime directory."""
    minor = f"{sys.version_info.major}.{sys.version_info.minor}"
    triple = runtime_triple()
    name = f"cpython-{minor}-{triple}"
    runtimes = cache_root() / "runtimes"
    runtime_dir = runtimes / name
    marker = runtime_dir / ".pywing-runtime"
    if marker.is_file() and runtime_python(runtime_dir).is_file():
        marker_text = marker.read_text(encoding="utf-8", errors="ignore")
        if f"pruned={_RUNTIME_PRUNE_VERSION}" in marker_text:
            say(log, f"[fast] using cached runtime: {runtime_dir}")
            return runtime_dir
        if "pruned=" in marker_text and sys.platform == "win32":
            # Old Windows pruning could delete stdlib modules such as
            # threading.py; discard the cache entry and download a fresh copy.
            shutil.rmtree(runtime_dir)
        else:
            _prune_runtime(runtime_dir, log=log)
            _write_runtime_marker(marker, marker_text)
            say(log, f"[fast] using cached runtime: {runtime_dir}")
            return runtime_dir

    url = resolve_runtime_asset(minor, triple, log=log)
    runtimes.mkdir(parents=True, exist_ok=True)
    archive = runtimes / f".{name}-{os.getpid()}.tar.gz.part"
    extract_dir = Path(tempfile.mkdtemp(prefix=f".{name}-extract-", dir=runtimes))
    started = time.perf_counter()
    say(log, f"[fast] downloading Python {minor} runtime ({triple})")
    say(log, f"[fast] {url}")
    try:
        _download_file(url, archive, log=log)
        say(
            log,
            f"[fast] downloaded {archive.stat().st_size / (1024 * 1024):.1f} MB "
            f"in {time.perf_counter() - started:.1f}s",
        )
        _safe_extract_tar(archive, extract_dir)
        payload = extract_dir / "python"
        if not payload.is_dir():
            children = [item for item in extract_dir.iterdir() if item.is_dir()]
            if len(children) != 1:
                raise RuntimeError("unexpected python-build-standalone archive layout")
            payload = children[0]
        if runtime_dir.exists():
            shutil.rmtree(runtime_dir)
        replace_path(payload, runtime_dir)
        _prune_runtime(runtime_dir, log=log)
        _write_runtime_marker(marker, url)
        say(
            log,
            f"[fast] runtime ready in {time.perf_counter() - started:.1f}s",
        )
        return runtime_dir
    finally:
        archive.unlink(missing_ok=True)
        shutil.rmtree(extract_dir, ignore_errors=True)
