"""Compare the current Windows host with the native-sidecar prototype.

Run after building hello and generating the packaged sidecar configuration:

  uv run python prototype/windows-sidecar/measure.py \
    --current-exe examples/hello/dist/pywing-hello-fast/pywing-hello.exe \
    --sidecar-exe prototype/windows-sidecar/build/pywing-sidecar.exe
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import shutil
import statistics
import subprocess
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import psutil

REPO_ROOT = Path(__file__).resolve().parents[2]
MIB = 1024 * 1024


def _stats(values: list[float]) -> dict | None:
    if not values:
        return None
    ordered = sorted(float(value) for value in values)
    return {
        "count": len(ordered),
        "min": round(ordered[0], 3),
        "median": round(statistics.median(ordered), 3),
        "p95": round(ordered[max(0, math.ceil(len(ordered) * 0.95) - 1)], 3),
        "mean": round(statistics.fmean(ordered), 3),
        "max": round(ordered[-1], 3),
    }


def _write(path: Path, report: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{report['run_id']}.tmp")
    temporary.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def _wait_for_output(path: Path, timeout: float) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.is_file() and path.stat().st_size:
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                pass
        time.sleep(0.05)
    raise TimeoutError(f"no benchmark output at {path} within {timeout:g}s")


def _sample_memory(process: psutil.Process) -> dict:
    try:
        processes = [process, *process.children(recursive=True)]
    except psutil.NoSuchProcess:
        processes = []
    detail = []
    for child in processes:
        try:
            info = child.memory_info()
            private = getattr(info, "private", None)
            detail.append(
                {
                    "name": child.name(),
                    "pid": child.pid,
                    "rss_mib": round(info.rss / MIB, 3),
                    "private_mib": (
                        round(private / MIB, 3) if private is not None else None
                    ),
                }
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    private_values = [p["private_mib"] for p in detail if p["private_mib"] is not None]
    return {
        "processes": len(detail),
        "tree_rss_mib": round(sum(p["rss_mib"] for p in detail), 3),
        "tree_private_mib": round(sum(private_values), 3) if private_values else None,
        "detail": detail,
    }


def _trace(path: Path, launch_wall: float) -> dict[str, float]:
    marks: dict[str, float] = {}
    if not path.is_file():
        return marks
    for line in path.read_text(encoding="utf-8").splitlines():
        wall, _, label = line.strip().partition(" ")
        if not label or label in marks:
            continue
        try:
            marks[label] = round((float(wall) - launch_wall) * 1000, 3)
        except ValueError:
            continue
    return marks


def _stop(proc: subprocess.Popen, process: psutil.Process, output: Path) -> None:
    try:
        Path(f"{output}.quit").write_text("quit", encoding="utf-8")
        proc.wait(timeout=25)
    except Exception:
        try:
            processes = [process, *process.children(recursive=True)]
        except psutil.NoSuchProcess:
            processes = []
        for child in processes:
            try:
                child.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
    try:
        children = process.children(recursive=True)
    except psutil.NoSuchProcess:
        children = []
    if children:
        psutil.wait_procs(children, timeout=10)


def run_once(executable: Path, name: str, index: int, rounds: int) -> dict:
    temporary = Path(tempfile.mkdtemp(prefix="pywing-sidecar-benchmark-"))
    output = temporary / "ready.json"
    env = dict(
        os.environ,
        PYWING_BENCH_OUT=str(output),
        PYWING_BENCH_IPC_ROUNDS=str(rounds),
        PYWING_BENCH_IPC_WARMUP="5",
        PYWING_TRACE="1",
        PYWING_TRACE_OUT=str(temporary / "trace.log"),
    )
    env.pop("PYWING_DEV_URL", None)
    launch_wall = time.time()
    proc = subprocess.Popen([str(executable)], cwd=executable.parent, env=env)
    process = psutil.Process(proc.pid)
    try:
        payload = _wait_for_output(output, 90.0)
        if payload.get("error"):
            raise RuntimeError(f"{name} benchmark failed: {payload['error']}")
        samples = payload.get("ipc_ms")
        if not isinstance(samples, list) or len(samples) != rounds:
            raise RuntimeError(f"{name} returned invalid IPC samples")
        if name == "sidecar":
            checks = payload.get("checks") or {}
            expected = {"greet", "slow", "stream", "events"}
            if set(checks) != expected or not all(checks.values()):
                raise RuntimeError(f"sidecar functional checks failed: {checks}")
        time.sleep(1.5)
        memory_samples = [_sample_memory(process)]
        for _ in range(2):
            time.sleep(1.0)
            memory_samples.append(_sample_memory(process))
        private = [
            sample["tree_private_mib"]
            for sample in memory_samples
            if sample["tree_private_mib"] is not None
        ]
        phases = _trace(temporary / "trace.log", launch_wall)
        return {
            "run": index,
            "cold": index == 1,
            "startup_ms": {
                "total": round(
                    (payload["wall_entry"] + payload["bridge_ready_ms"] / 1000 - launch_wall)
                    * 1000,
                    3,
                ),
                "pre_python": round((payload["wall_entry"] - launch_wall) * 1000, 3),
                "python_init": round(payload["app_run_ms"], 3),
                "host_and_webview": round(
                    payload["bridge_ready_ms"] - payload["app_run_ms"], 3
                ),
            },
            "first_visible_ms": phases.get("first-visible")
            or phases.get("window-shown"),
            "phases_ms": phases,
            "checks": payload.get("checks"),
            "memory": {
                "samples": memory_samples,
                "idle_tree_rss_mib": round(
                    statistics.median(s["tree_rss_mib"] for s in memory_samples), 3
                ),
                "idle_tree_private_mib": (
                    round(statistics.median(private), 3) if private else None
                ),
            },
            "ipc_samples_ms": samples,
            "ipc_roundtrip_ms": _stats(samples),
        }
    finally:
        _stop(proc, process, output)
        shutil.rmtree(temporary, ignore_errors=True)
        # Do not let a closing WebView process group warm the next target.
        time.sleep(1.0)


def _summary(runs: list[dict]) -> dict:
    private = [
        run["memory"]["idle_tree_private_mib"]
        for run in runs
        if run["memory"]["idle_tree_private_mib"] is not None
    ]
    return {
        "cold_startup_ms": runs[0]["startup_ms"]["total"],
        "warm_startup_ms": _stats([r["startup_ms"]["total"] for r in runs[1:]]),
        "idle_tree_rss_mib": _stats(
            [r["memory"]["idle_tree_rss_mib"] for r in runs]
        ),
        "idle_tree_private_mib": _stats(private),
        "ipc_roundtrip_ms": _stats(
            [sample for run in runs for sample in run["ipc_samples_ms"]]
        ),
        "process_counts": sorted(
            {run["memory"]["samples"][-1]["processes"] for run in runs}
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--current-exe", type=Path, required=True)
    parser.add_argument("--sidecar-exe", type=Path, required=True)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--ipc-rounds", type=int, default=100)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--force", action="store_true")
    parser.add_argument(
        "--plain-current-ui",
        action="store_true",
        help="disable hello splash/tray/menu for a closer prototype comparison",
    )
    args = parser.parse_args()
    if args.runs < 2 or args.ipc_rounds < 1:
        parser.error("--runs must be at least 2 and --ipc-rounds at least 1")
    output = args.output or Path(__file__).parent / "build" / "comparison.json"
    if output.exists() and not args.force:
        parser.error(f"output exists; choose another path or pass --force: {output}")
    report = {
        "schema_version": 1,
        "run_id": str(uuid.uuid4()),
        "status": "running",
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "finished_at": None,
        "environment": {
            "os": platform.platform(),
            "python": platform.python_version(),
            "psutil": psutil.__version__,
        },
        "configuration": {
            "runs_per_target": args.runs,
            "ipc_rounds_per_run": args.ipc_rounds,
            "plain_current_ui": args.plain_current_ui,
            "targets": {
                "current": str(args.current_exe.resolve()),
                "sidecar": str(args.sidecar_exe.resolve()),
            },
        },
        "targets": {},
        "error": None,
    }
    _write(output, report)
    if args.plain_current_ui:
        os.environ["PYWING_BENCH_PLAIN_UI"] = "1"
    try:
        for name, executable in (
            ("current", args.current_exe.resolve()),
            ("sidecar", args.sidecar_exe.resolve()),
        ):
            if not executable.is_file():
                raise FileNotFoundError(executable)
            report["targets"][name] = {"runs": []}
        for index in range(1, args.runs + 1):
            for name, executable in (
                ("current", args.current_exe.resolve()),
                ("sidecar", args.sidecar_exe.resolve()),
            ):
                print(f"{name} run {index}/{args.runs}", flush=True)
                result = run_once(executable, name, index, args.ipc_rounds)
                report["targets"][name]["runs"].append(result)
                print(
                    f"  startup={result['startup_ms']['total']:.0f}ms "
                    f"rss={result['memory']['idle_tree_rss_mib']:.1f}MiB "
                    f"ipc={result['ipc_roundtrip_ms']['median']:.2f}ms",
                    flush=True,
                )
                _write(output, report)
        for target in report["targets"].values():
            target["summary"] = _summary(target["runs"])
        report["status"] = "completed"
    except Exception as exc:
        report["status"] = "failed"
        report["error"] = {"type": type(exc).__name__, "message": str(exc)}
        raise
    finally:
        report["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        _write(output, report)
    print(json.dumps({k: v["summary"] for k, v in report["targets"].items()}, indent=2))
    print(f"completed report: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
