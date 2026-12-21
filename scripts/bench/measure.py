"""Build and measure a reproducible pywing fastbuild benchmark.

Run from the repository root:

  uv run python scripts/bench/measure.py --output results.json

The output is written as ``running`` before any build starts and is marked
``completed`` or ``failed`` when the session ends. Consumers must reject every
non-completed report instead of falling back to an older file.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import math
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path

import psutil

BENCH_ROOT = Path(__file__).resolve().parent
REPO_ROOT = BENCH_ROOT.parents[1]
EXAMPLE_ROOT = REPO_ROOT / "examples" / "hello"
APP_NAME = "pywing-hello"
BUNDLE_NAME = f"{APP_NAME}-fast"
MIB = 1024 * 1024
SCHEMA_VERSION = 1


class BenchmarkError(RuntimeError):
    """A benchmark step failed and the report must not be published."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _stats(values: list[float]) -> dict[str, float | int] | None:
    if not values:
        return None
    ordered = sorted(float(value) for value in values)
    p95_index = max(0, math.ceil(len(ordered) * 0.95) - 1)
    return {
        "count": len(ordered),
        "min": round(ordered[0], 3),
        "median": round(statistics.median(ordered), 3),
        "p95": round(ordered[p95_index], 3),
        "mean": round(statistics.fmean(ordered), 3),
        "max": round(ordered[-1], 3),
    }


def _write_report(path: Path, report: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{report['run_id']}.tmp")
    temporary.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    os.replace(temporary, path)


def load_completed_report(path: Path) -> dict:
    """Load a publishable report, rejecting stale or incomplete sessions."""
    report = json.loads(path.read_text(encoding="utf-8"))
    if report.get("schema_version") != SCHEMA_VERSION:
        raise BenchmarkError("unsupported benchmark report schema")
    if report.get("status") != "completed" or not report.get("finished_at"):
        raise BenchmarkError("benchmark report is not completed")
    if not report.get("variants"):
        raise BenchmarkError("benchmark report contains no measurements")
    return report


def _git(*arguments: str) -> str:
    completed = subprocess.run(
        ["git", *arguments],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return completed.stdout.strip()


def _webview2_version() -> str | None:
    if sys.platform != "win32":
        return None
    import winreg

    client = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    roots = (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE)
    prefixes = (
        r"SOFTWARE\Microsoft\EdgeUpdate\Clients",
        r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients",
    )
    for root in roots:
        for prefix in prefixes:
            try:
                with winreg.OpenKey(root, rf"{prefix}\{client}") as key:
                    version, _ = winreg.QueryValueEx(key, "pv")
                if version and version != "0.0.0.0":
                    return str(version)
            except OSError:
                continue
    return None


def _environment() -> dict:
    return {
        "os": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor()
        or os.environ.get("PROCESSOR_IDENTIFIER", "unknown"),
        "logical_cpus": os.cpu_count(),
        "physical_cpus": psutil.cpu_count(logical=False),
        "memory_total_mib": round(psutil.virtual_memory().total / MIB, 1),
        "build_python": platform.python_version(),
        "pywing_version": importlib.metadata.version("pywing"),
        "psutil_version": psutil.__version__,
        "webview2_version": _webview2_version(),
    }


def _new_report(
    args: argparse.Namespace, *, run_id: str, started_at: str
) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "status": "running",
        "started_at": started_at,
        "finished_at": None,
        "source": {
            "repository": "r1cardohj/pywing",
            "commit": _git("rev-parse", "HEAD"),
            "tracked_files_dirty": bool(
                _git("status", "--porcelain", "--untracked-files=no")
            ),
            "fixture": "examples/hello",
        },
        "environment": _environment(),
        "configuration": {
            "build_runs_per_variant": args.build_runs,
            "application_runs_per_variant": args.runs,
            "ipc_warmup_rounds_per_run": 5,
            "ipc_measured_rounds_per_run": args.ipc_rounds,
            "ipc_command": "add(a=2, b=3)",
            "idle_settle_seconds": 1.5,
            "memory_samples_per_run": 3,
            "memory_sample_interval_seconds": 1.0,
            "build_cache": (
                "one full warm-up build seeds fastbuild caches; paired builds "
                "reuse its frontend with --skip-frontend"
            ),
            "cold_start_definition": (
                "first launch of the final newly built artifact; OS caches and "
                "the shared WebView profile are not flushed"
            ),
            "pruning_comparison": (
                "prune_stdlib/prune_pywin32=false versus true; always-on runtime "
                "and framework cleanup remain enabled"
            ),
            "command": (
                "uv run python scripts/bench/measure.py "
                f"--build-runs {args.build_runs} --runs {args.runs} "
                f"--ipc-rounds {args.ipc_rounds} --output <new-results.json>"
            ),
        },
        "full_build": None,
        "variants": [],
        "pruning_comparison": None,
        "error": None,
    }


def _prepare_project(
    project_dir: Path,
    prune: bool,
    frontend_dist: Path | None,
) -> None:
    # Temporary projects live beside examples/hello so its relative
    # file:../../packages/api dependency keeps the same meaning.
    shutil.copytree(
        EXAMPLE_ROOT,
        project_dir,
        ignore=shutil.ignore_patterns(
            "node_modules", "dist", "dist-frontend", "__pycache__", "*.pyc"
        ),
        dirs_exist_ok=True,
    )
    if frontend_dist is not None:
        shutil.copytree(frontend_dist, project_dir / "dist-frontend")
    config_path = project_dir / "pywing.toml"
    config = config_path.read_text(encoding="utf-8").replace(
        'url = "pywing://localhost/"',
        'url = "pywing://localhost/?benchmark=1"',
    )
    config += (
        f"\nprune_stdlib = {str(prune).lower()}"
        f"\nprune_pywin32 = {str(prune).lower()}\n"
    )
    config_path.write_text(config, encoding="utf-8")


def _pyw_executable() -> Path:
    executable = Path(sys.executable).with_name(
        "pyw.exe" if sys.platform == "win32" else "pyw"
    )
    if not executable.is_file():
        raise BenchmarkError(
            "pyw was not found beside the benchmark Python; run with uv from the repository"
        )
    return executable


def _bundle_executable(bundle: Path) -> Path:
    if sys.platform == "win32":
        executable = bundle / f"{APP_NAME}.exe"
    elif sys.platform == "darwin":
        executable = (
            bundle / f"{APP_NAME}.app" / "Contents" / "MacOS" / APP_NAME
        )
    else:
        executable = bundle / APP_NAME
    if not executable.is_file():
        raise BenchmarkError(f"packaged executable not found: {executable}")
    return executable


def _artifact_details(bundle: Path) -> dict:
    files = [path for path in bundle.rglob("*") if path.is_file()]
    size = sum(path.stat().st_size for path in files)
    return {
        "bundle_directory": bundle.name,
        "files": len(files),
        "bytes": size,
        "mib": round(size / MIB, 3),
    }


def _build_once(
    project_dir: Path,
    prune: bool,
    timeout: float,
    *,
    frontend_dist: Path | None,
    skip_frontend: bool,
) -> dict:
    _prepare_project(project_dir, prune, frontend_dist)
    command = [str(_pyw_executable()), "build"]
    if skip_frontend:
        command.append("--skip-frontend")
    started = time.perf_counter()
    try:
        completed = subprocess.run(
            command,
            cwd=project_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise BenchmarkError(f"pyw build timed out after {timeout:g}s") from exc
    duration_ms = round((time.perf_counter() - started) * 1000, 3)
    if completed.returncode:
        output = ((completed.stdout or "") + (completed.stderr or "")).strip()
        raise BenchmarkError(f"pyw build failed:\n{output or '<no output>'}")
    bundle = project_dir / "dist" / BUNDLE_NAME
    if not bundle.is_dir():
        raise BenchmarkError(f"bundle directory not found: {bundle}")
    _bundle_executable(bundle)
    return {
        "command": "pyw build" + (" --skip-frontend" if skip_frontend else ""),
        "duration_ms": duration_ms,
        "artifact": _artifact_details(bundle),
        "executable": _bundle_executable(bundle),
    }


def _wait_for_output(path: Path, timeout: float) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.is_file() and path.stat().st_size:
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                pass
        time.sleep(0.05)
    raise BenchmarkError(f"no benchmark output at {path} within {timeout:g}s")


def _sample_memory(proc: psutil.Process) -> dict:
    try:
        processes = [proc, *proc.children(recursive=True)]
    except psutil.NoSuchProcess:
        processes = []
    detail = []
    for process in processes:
        try:
            info = process.memory_info()
            private = getattr(info, "private", None)
            detail.append(
                {
                    "name": process.name(),
                    "pid": process.pid,
                    "rss_mib": round(info.rss / MIB, 3),
                    "private_mib": (
                        round(private / MIB, 3) if private is not None else None
                    ),
                }
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    private_values = [
        item["private_mib"] for item in detail if item["private_mib"] is not None
    ]
    return {
        "processes": len(detail),
        "tree_rss_mib": round(sum(item["rss_mib"] for item in detail), 3),
        "tree_private_mib": (
            round(sum(private_values), 3) if private_values else None
        ),
        "detail": detail,
    }


def _read_trace(path: Path, launch_wall: float) -> dict[str, float]:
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


def _stop_process(proc: subprocess.Popen, ps: psutil.Process, output: Path) -> None:
    try:
        Path(f"{output}.quit").write_text("quit", encoding="utf-8")
        proc.wait(timeout=25)
    except Exception:
        try:
            processes = [ps, *ps.children(recursive=True)]
        except psutil.NoSuchProcess:
            processes = []
        for process in processes:
            try:
                process.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
    try:
        children = ps.children(recursive=True)
    except psutil.NoSuchProcess:
        children = []
    if children:
        psutil.wait_procs(children, timeout=10)


def _run_application(
    executable: Path, index: int, args: argparse.Namespace
) -> dict:
    temporary = Path(tempfile.mkdtemp(prefix="pywing-bench-run-"))
    output = temporary / "ready.json"
    environment = dict(
        os.environ,
        PYWING_BENCH_OUT=str(output),
        PYWING_BENCH_IPC_ROUNDS=str(args.ipc_rounds),
        PYWING_BENCH_IPC_WARMUP="5",
        PYWING_TRACE="1",
        PYWING_TRACE_OUT=str(temporary / "trace.log"),
    )
    environment.pop("PYWING_DEV_URL", None)
    launch_wall = time.time()
    proc = subprocess.Popen([str(executable)], cwd=executable.parent, env=environment)
    ps = psutil.Process(proc.pid)
    try:
        payload = _wait_for_output(output, args.startup_timeout)
        if payload.get("error"):
            raise BenchmarkError(f"benchmark application failed: {payload['error']}")
        ipc_samples = payload.get("ipc_ms")
        if (
            not isinstance(ipc_samples, list)
            or len(ipc_samples) != args.ipc_rounds
            or any(not isinstance(value, (int, float)) for value in ipc_samples)
        ):
            raise BenchmarkError("benchmark application returned invalid IPC samples")

        time.sleep(1.5)
        memory_samples = [_sample_memory(ps)]
        for _ in range(2):
            time.sleep(1.0)
            memory_samples.append(_sample_memory(ps))
        private_samples = [
            sample["tree_private_mib"]
            for sample in memory_samples
            if sample["tree_private_mib"] is not None
        ]
        phases = _read_trace(temporary / "trace.log", launch_wall)
        return {
            "run": index,
            "cold": index == 1,
            "runtime_python": payload.get("python_version"),
            "first_visible_ms": phases.get("first-visible")
            or phases.get("window-shown"),
            "phases_ms": phases,
            "startup_ms": {
                "total": round(
                    (
                        payload["wall_entry"]
                        + payload["bridge_ready_ms"] / 1000
                        - launch_wall
                    )
                    * 1000,
                    3,
                ),
                "pre_python": round(
                    (payload["wall_entry"] - launch_wall) * 1000, 3
                ),
                "python_init": round(payload["app_run_ms"], 3),
                "host_and_webview": round(
                    payload["bridge_ready_ms"] - payload["app_run_ms"], 3
                ),
                "frontend_dom": round(payload["frontend_dom_ms"], 3),
            },
            "memory": {
                "samples": memory_samples,
                "idle_tree_rss_mib": round(
                    statistics.median(
                        sample["tree_rss_mib"] for sample in memory_samples
                    ),
                    3,
                ),
                "idle_tree_private_mib": (
                    round(statistics.median(private_samples), 3)
                    if private_samples
                    else None
                ),
                "peak_tree_private_mib": (
                    round(max(private_samples), 3) if private_samples else None
                ),
            },
            "ipc_roundtrip_ms": _stats(ipc_samples),
            "ipc_samples_ms": ipc_samples,
        }
    finally:
        try:
            _stop_process(proc, ps, output)
        finally:
            shutil.rmtree(temporary, ignore_errors=True)


def _summarize_runs(runs: list[dict]) -> dict:
    warm = runs[1:]
    ipc_samples = [
        float(sample) for run in runs for sample in run["ipc_samples_ms"]
    ]
    private_memory = [
        run["memory"]["idle_tree_private_mib"]
        for run in runs
        if run["memory"]["idle_tree_private_mib"] is not None
    ]
    return {
        "cold_startup_ms": runs[0]["startup_ms"]["total"],
        "cold_first_visible_ms": runs[0]["first_visible_ms"],
        "warm_startup_ms": _stats(
            [run["startup_ms"]["total"] for run in warm]
        ),
        "idle_tree_rss_mib": _stats(
            [run["memory"]["idle_tree_rss_mib"] for run in runs]
        ),
        "idle_tree_private_mib": _stats(private_memory),
        "ipc_roundtrip_ms": _stats(ipc_samples),
    }


def _measure_variant(
    name: str,
    prune: bool,
    args: argparse.Namespace,
    frontend_dist: Path,
) -> dict:
    builds = []
    runs = []
    with ExitStack() as stack:
        executable = None
        for index in range(1, args.build_runs + 1):
            print(f"[{name}] build {index}/{args.build_runs}", flush=True)
            project = Path(
                stack.enter_context(
                    tempfile.TemporaryDirectory(
                        prefix=f".benchmark-{name}-", dir=EXAMPLE_ROOT.parent
                    )
                )
            )
            build = _build_once(
                project,
                prune,
                args.build_timeout,
                frontend_dist=frontend_dist,
                skip_frontend=True,
            )
            executable = build.pop("executable")
            build["run"] = index
            builds.append(build)
            print(f"[{name}] build time: {build['duration_ms']:.0f} ms", flush=True)
        assert executable is not None
        for index in range(1, args.runs + 1):
            print(f"[{name}] application run {index}/{args.runs}", flush=True)
            result = _run_application(executable, index, args)
            runs.append(result)
            print(
                f"[{name}] startup: {result['startup_ms']['total']:.0f} ms; "
                f"idle RSS: {result['memory']['idle_tree_rss_mib']:.1f} MiB",
                flush=True,
            )
    return {
        "name": name,
        "prune_stdlib": prune,
        "prune_pywin32": prune,
        "builds": builds,
        "artifact": builds[-1]["artifact"],
        "runs": runs,
        "summary": {
            "build_duration_ms": _stats(
                [build["duration_ms"] for build in builds]
            ),
            **_summarize_runs(runs),
        },
    }


def _pruning_comparison(variants: list[dict]) -> dict:
    by_name = {variant["name"]: variant for variant in variants}
    unpruned = by_name["unpruned"]
    pruned = by_name["pruned"]
    before = unpruned["artifact"]["bytes"]
    after = pruned["artifact"]["bytes"]
    return {
        "setting": "prune_stdlib + prune_pywin32",
        "unpruned_bytes": before,
        "pruned_bytes": after,
        "saved_bytes": before - after,
        "saved_percent": round((before - after) / before * 100, 3),
        "unpruned_build_duration_ms": _stats(
            [build["duration_ms"] for build in unpruned["builds"]]
        ),
        "pruned_build_duration_ms": _stats(
            [build["duration_ms"] for build in pruned["builds"]]
        ),
    }


def run_session(args: argparse.Namespace) -> dict:
    output = args.output.resolve()
    if output.exists() and not args.force:
        raise BenchmarkError(
            f"refusing to overwrite existing results: {output}; choose a new path"
        )
    report = {
        "schema_version": SCHEMA_VERSION,
        "run_id": str(uuid.uuid4()),
        "status": "running",
        "started_at": _utc_now(),
        "finished_at": None,
        "variants": [],
        "error": None,
    }
    _write_report(output, report)
    try:
        report = _new_report(
            args, run_id=report["run_id"], started_at=report["started_at"]
        )
        _write_report(output, report)
        with tempfile.TemporaryDirectory(
            prefix=".benchmark-warmup-", dir=EXAMPLE_ROOT.parent
        ) as temporary:
            warmup = Path(temporary)
            print("running full warm-up build", flush=True)
            full_build = _build_once(
                warmup,
                True,
                args.build_timeout,
                frontend_dist=None,
                skip_frontend=False,
            )
            frontend_dist = warmup / "dist-frontend"
            full_build.pop("executable")
            report["full_build"] = full_build
            _write_report(output, report)
            for name, prune in (("unpruned", False), ("pruned", True)):
                variant = _measure_variant(name, prune, args, frontend_dist)
                report["variants"].append(variant)
                _write_report(output, report)
        report["pruning_comparison"] = _pruning_comparison(report["variants"])
        report["status"] = "completed"
    except Exception as exc:
        report["status"] = "failed"
        report["error"] = {"type": type(exc).__name__, "message": str(exc)}
        raise
    finally:
        report["finished_at"] = _utc_now()
        _write_report(output, report)
    return report


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return parsed


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-runs", type=_positive_int, default=3)
    parser.add_argument("--runs", type=_positive_int, default=5)
    parser.add_argument("--ipc-rounds", type=_positive_int, default=100)
    parser.add_argument("--startup-timeout", type=float, default=90.0)
    parser.add_argument("--build-timeout", type=float, default=600.0)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--force", action="store_true", help="replace the output path")
    return parser


def main() -> int:
    parser = _parser()
    args = parser.parse_args()
    if args.output is None:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        args.output = BENCH_ROOT / f"results-{timestamp}.json"
    try:
        report = run_session(args)
    except Exception as exc:
        print(f"benchmark failed: {exc}", file=sys.stderr)
        print(f"failed report: {args.output}", file=sys.stderr)
        return 1
    summary = {
        "variants": {
            variant["name"]: variant["summary"] for variant in report["variants"]
        },
        "pruning_comparison": report["pruning_comparison"],
    }
    print(json.dumps(summary, indent=2))
    print(f"completed report: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
