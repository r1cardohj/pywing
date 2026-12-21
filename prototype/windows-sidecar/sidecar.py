"""Python sidecar for the Windows native-host prototype.

Protocol: one UTF-8 handshake line followed by little-endian uint32-length-
prefixed JSON messages on separate request and response pipes. The native host
owns all UI and forwards bridge invoke messages; this process only loads
application commands and executes them.
"""

from __future__ import annotations

import argparse
import importlib.machinery
import json
import os
import runpy
import struct
import sys
import threading
import time
from pathlib import Path
from typing import BinaryIO

T_ENTRY = time.perf_counter()
WALL_ENTRY = time.time()

from pywing.async_runtime import AsyncRuntime  # noqa: E402
from pywing.commands import get_global_registry  # noqa: E402
from pywing.events import EMITTER  # noqa: E402
from pywing.ipc import IpcRouter  # noqa: E402

T_IMPORTS = time.perf_counter()
APP_RUN_MS = 0.0
READY_PAYLOAD: dict = {}
MAX_MESSAGE_BYTES = 16 * 1024 * 1024


def _load_application_commands(entry: Path) -> None:
    """Load a hello entry without executing its ``__main__`` App block."""
    entry_dir = str(entry.parent)
    if entry_dir not in sys.path:
        sys.path.insert(0, entry_dir)
    if entry.suffix == ".pyc":
        loader = importlib.machinery.SourcelessFileLoader(
            "_pywing_sidecar_application", str(entry)
        )
        code = loader.get_code("_pywing_sidecar_application")
        if code is None:
            raise RuntimeError(f"could not load application entry: {entry}")
        namespace = {
            "__name__": "_pywing_sidecar_application",
            "__file__": str(entry),
            "__package__": None,
            "__cached__": None,
        }
        exec(code, namespace)
    else:
        runpy.run_path(str(entry), run_name="_pywing_sidecar_application")


def _read_exact(pipe: BinaryIO, size: int) -> bytes | None:
    chunks = bytearray()
    while len(chunks) < size:
        chunk = pipe.read(size - len(chunks))
        if not chunk:
            return None
        chunks.extend(chunk)
    return bytes(chunks)


def _encode_frame(message: dict) -> bytes:
    payload = json.dumps(
        message, ensure_ascii=False, separators=(",", ":"), default=str
    ).encode("utf-8")
    return struct.pack("<I", len(payload)) + payload


def _write_json(output: Path, payload: dict) -> None:
    temporary = output.with_name(f"{output.name}.tmp")
    temporary.write_text(json.dumps(payload), encoding="utf-8")
    os.replace(temporary, output)


def _register_benchmark_commands(output: Path) -> None:
    registry = get_global_registry()

    def _ready(dom_ms: float = 0.0) -> dict:
        READY_PAYLOAD.update(
            {
                "wall_entry": WALL_ENTRY,
                "pid": os.getpid(),
                "imports_ms": (T_IMPORTS - T_ENTRY) * 1000,
                "app_run_ms": APP_RUN_MS,
                "bridge_ready_ms": (time.perf_counter() - T_ENTRY) * 1000,
                "frontend_dom_ms": dom_ms,
            }
        )
        return {
            "ipc_rounds": int(os.environ.get("PYWING_BENCH_IPC_ROUNDS", "100")),
            "ipc_warmup": int(os.environ.get("PYWING_BENCH_IPC_WARMUP", "5")),
        }

    def _complete(
        ipc_ms: list[float] | None = None,
        checks: dict | None = None,
        error: str = "",
    ) -> str:
        _write_json(
            output,
            {
                **READY_PAYLOAD,
                "ipc_ms": ipc_ms or [],
                "checks": checks or {},
                "error": error,
            },
        )
        return "ok"

    registry.register("_bench_ready", _ready)
    registry.register("_bench_complete", _complete)


def serve(
    requests: BinaryIO,
    responses: BinaryIO,
    token: str,
    entry: Path,
    benchmark_out: Path | None,
) -> None:
    global APP_RUN_MS
    benchmark_environment = os.environ.pop("PYWING_BENCH_OUT", None)
    try:
        _load_application_commands(entry)
    finally:
        if benchmark_environment is not None:
            os.environ["PYWING_BENCH_OUT"] = benchmark_environment
    if benchmark_out is not None:
        _register_benchmark_commands(benchmark_out)

    runtime = AsyncRuntime()
    runtime.start()
    write_lock = threading.Lock()

    def send(message: dict) -> None:
        frame = _encode_frame(message)
        with write_lock:
            view = memoryview(frame)
            while view:
                written = responses.write(view)
                if not written:
                    raise BrokenPipeError("native host closed the pipe")
                view = view[written:]
            responses.flush()

    EMITTER.set_transport(lambda _window, message: send(message))
    try:
        responses.write(b"PYWING1 " + token.encode("ascii") + b"\n")
        responses.flush()
        APP_RUN_MS = (time.perf_counter() - T_ENTRY) * 1000
        router = IpcRouter(get_global_registry())
        while True:
            header = _read_exact(requests, 4)
            if header is None:
                break
            size = struct.unpack("<I", header)[0]
            if size > MAX_MESSAGE_BYTES:
                raise ValueError(f"incoming message is too large: {size}")
            payload = _read_exact(requests, size)
            if payload is None:
                break
            router.dispatch(
                payload.decode("utf-8"), runtime=runtime, on_done=send
            )
    finally:
        EMITTER.set_transport(None)
        runtime.stop()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pipe", required=True)
    parser.add_argument("--token", required=True)
    parser.add_argument("--entry", type=Path, required=True)
    args = parser.parse_args()
    benchmark = os.environ.get("PYWING_BENCH_OUT")
    with (
        open(args.pipe + "-requests", "rb", buffering=0) as requests,
        open(args.pipe + "-responses", "wb", buffering=0) as responses,
    ):
        serve(
            requests,
            responses,
            args.token,
            args.entry.resolve(),
            Path(benchmark) if benchmark else None,
        )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BaseException:
        import traceback

        log_path = os.environ.get("PYWING_SIDECAR_LOG")
        if log_path:
            Path(log_path).write_text(traceback.format_exc(), encoding="utf-8")
        raise
