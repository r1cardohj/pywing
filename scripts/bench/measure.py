"""Measure pywing startup time and memory, packaged exe or from source.

Usage:
  uv run --with psutil python scripts/bench/measure.py --runs 5
  uv run --with psutil python scripts/bench/measure.py --dev --runs 3

Startup marks come from the app's own instrumentation, aligned to the
launcher's wall clock, so polling granularity does not distort the numbers.
Memory covers the whole process tree (app + WebView2 renderer/GPU/utility).
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psutil

BENCH_ROOT = Path(__file__).resolve().parent
MB = 1024 * 1024


def _wait_for_output(path: Path, timeout: float) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if path.is_file() and path.stat().st_size:
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                pass  # partially written; retry
        time.sleep(0.05)
    raise TimeoutError(f"no benchmark output at {path} within {timeout}s")


def _sample_memory(proc: psutil.Process) -> dict:
    detail = []
    try:
        procs = [proc, *proc.children(recursive=True)]
    except psutil.NoSuchProcess:
        procs = []
    for p in procs:
        try:
            info = p.memory_info()
            detail.append(
                {
                    "name": p.name(),
                    "pid": p.pid,
                    "rss_mb": round(info.rss / MB, 1),
                    "private_mb": round(getattr(info, "private", 0) / MB, 1),
                }
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return {
        "processes": len(detail),
        "tree_rss_mb": round(sum(d["rss_mb"] for d in detail), 1),
        "tree_private_mb": round(sum(d["private_mb"] for d in detail), 1),
        "detail": detail,
    }


def _read_trace(path: Path, launch_wall: float) -> dict[str, float]:
    """Host startup marks (PYWING_TRACE_OUT), as ms since process launch."""
    marks: dict[str, float] = {}
    if not path.is_file():
        return marks
    for line in path.read_text(encoding="utf-8").splitlines():
        wall, _, label = line.strip().partition(" ")
        if not label or label in marks:
            continue
        try:
            marks[label] = round((float(wall) - launch_wall) * 1000, 1)
        except ValueError:
            continue
    return marks


def run_once(cmd: list[str], cwd: Path, index: int) -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="pywing-bench-"))
    out = tmp / "ready.json"
    env = dict(
        os.environ,
        PYWING_BENCH_OUT=str(out),
        PYWING_TRACE="1",
        PYWING_TRACE_OUT=str(tmp / "trace.log"),
    )
    env.pop("PYWING_DEV_URL", None)

    launch_wall = time.time()
    proc = subprocess.Popen(cmd, cwd=str(cwd), env=env)
    ps = psutil.Process(proc.pid)
    try:
        payload = _wait_for_output(out, timeout=90)

        time.sleep(1.5)  # let the page settle before sampling
        samples = [_sample_memory(ps)]
        for _ in range(2):
            time.sleep(1.0)
            samples.append(_sample_memory(ps))
        memory = samples[-1]
        memory["peak_tree_private_mb"] = max(s["tree_private_mb"] for s in samples)
        phases = _read_trace(tmp / "trace.log", launch_wall)

        return {
            "run": index,
            "first_visible_ms": phases.get("first-visible") or phases.get("window-shown"),
            "phases": phases,
            "startup_ms": {
                # wall-aligned: no polling error in the total
                "total": round(
                    (payload["wall_entry"] + payload["bridge_ready_ms"] / 1000 - launch_wall)
                    * 1000,
                    1,
                ),
                "pre_python": round((payload["wall_entry"] - launch_wall) * 1000, 1),
                "python_init": round(payload["app_run_ms"], 1),
                "host_and_webview": round(
                    payload["bridge_ready_ms"] - payload["app_run_ms"], 1
                ),
                "frontend_dom": round(payload["frontend_dom_ms"], 1),
            },
            "memory": memory,
        }
    finally:
        quit_file = Path(f"{out}.quit")
        try:
            quit_file.write_text("quit", encoding="utf-8")
            proc.wait(timeout=25)
        except Exception:  # noqa: BLE001
            try:
                procs = [ps, *ps.children(recursive=True)]
            except psutil.NoSuchProcess:
                procs = []
            for p in procs:
                try:
                    p.kill()
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
        try:
            children = ps.children(recursive=True)
        except psutil.NoSuchProcess:
            children = []
        if children:
            psutil.wait_procs(children, timeout=10)


def _stats(values: list[float]) -> dict:
    return {
        "min": round(min(values), 1),
        "median": round(statistics.median(values), 1),
        "max": round(max(values), 1),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dev", action="store_true", help="run from source, not the exe")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--exe", type=Path, default=None)
    args = parser.parse_args()

    if args.dev:
        cmd = [sys.executable, str(BENCH_ROOT / "src-pywing" / "main.py")]
        mode = "source"
    else:
        exe = (
            args.exe
            or BENCH_ROOT / "dist" / "pywing-bench-fast" / "pywing-bench.exe"
        )
        if not exe.is_file():
            print(f"exe not found: {exe}")
            return 1
        cmd = [str(exe)]
        mode = f"fastbuild:{exe.name}"

    results = []
    for i in range(args.runs):
        result = run_once(cmd, BENCH_ROOT, i + 1)
        results.append(result)
        s = result["startup_ms"]
        m = result["memory"]
        print(
            f"run {i + 1}: first visible {result['first_visible_ms']} ms, "
            f"interactive {s['total']:.0f} ms "
            f"(pre-python {s['pre_python']:.0f} + python {s['python_init']:.0f} "
            f"+ host/webview {s['host_and_webview']:.0f}) | "
            f"tree private {m['tree_private_mb']:.0f} MB, "
            f"rss {m['tree_rss_mb']:.0f} MB, {m['processes']} processes",
            flush=True,
        )

    summary = {
        "first_visible_ms": _stats(
            [r["first_visible_ms"] for r in results if r["first_visible_ms"]]
        )
        if any(r["first_visible_ms"] for r in results)
        else None,
        "startup_total_ms": _stats([r["startup_ms"]["total"] for r in results]),
        "startup_pre_python_ms": _stats([r["startup_ms"]["pre_python"] for r in results]),
        "startup_python_init_ms": _stats([r["startup_ms"]["python_init"] for r in results]),
        "startup_host_and_webview_ms": _stats(
            [r["startup_ms"]["host_and_webview"] for r in results]
        ),
        "memory_tree_private_mb": _stats([r["memory"]["tree_private_mb"] for r in results]),
        "memory_tree_rss_mb": _stats([r["memory"]["tree_rss_mb"] for r in results]),
    }
    output = {
        "mode": mode,
        "exe_bytes": (
            (
                args.exe
                or BENCH_ROOT / "dist" / "pywing-bench-fast" / "pywing-bench.exe"
            ).stat().st_size
            if not args.dev
            else None
        ),
        "runs": results,
        "summary": summary,
    }
    out_path = BENCH_ROOT / f"results-{'dev' if args.dev else 'fastbuild'}.json"
    out_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(f"saved: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
