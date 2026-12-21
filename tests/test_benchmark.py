from __future__ import annotations

import importlib.util
import json
import tomllib
from pathlib import Path

import pytest

_MEASURE_PATH = Path(__file__).parents[1] / "scripts" / "bench" / "measure.py"
_SPEC = importlib.util.spec_from_file_location("pywing_benchmark_measure", _MEASURE_PATH)
assert _SPEC is not None and _SPEC.loader is not None
measure = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(measure)


def _args(output: Path, *, force: bool = False):
    arguments = [
        "--build-runs",
        "1",
        "--runs",
        "1",
        "--ipc-rounds",
        "2",
        "--output",
        str(output),
    ]
    if force:
        arguments.append("--force")
    return measure._parser().parse_args(arguments)


def _variant(name: str, size: int, duration: float) -> dict:
    pruned = name == "pruned"
    artifact = {
        "bundle_directory": "pywing-hello-fast",
        "files": 2,
        "bytes": size,
        "mib": size / measure.MIB,
    }
    return {
        "name": name,
        "prune_stdlib": pruned,
        "prune_pywin32": pruned,
        "builds": [
            {
                "run": 1,
                "command": "pyw build --skip-frontend",
                "duration_ms": duration,
                "artifact": artifact,
            }
        ],
        "artifact": artifact,
        "runs": [],
        "summary": {},
    }


def test_stats_include_nearest_rank_p95() -> None:
    stats = measure._stats([float(value) for value in range(1, 101)])

    assert stats == {
        "count": 100,
        "min": 1.0,
        "median": 50.5,
        "p95": 95.0,
        "mean": 50.5,
        "max": 100.0,
    }
    assert measure._stats([]) is None


def test_prepare_project_uses_hello_and_explicit_pruning(tmp_path: Path) -> None:
    project = tmp_path / "benchmark"
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    (frontend / "index.html").write_text("built", encoding="utf-8")

    measure._prepare_project(project, prune=False, frontend_dist=frontend)

    config = tomllib.loads((project / "pywing.toml").read_text(encoding="utf-8"))
    assert config["app"]["url"] == "pywing://localhost/?benchmark=1"
    assert config["build"]["prune_stdlib"] is False
    assert config["build"]["prune_pywin32"] is False
    assert config["build"]["frontend_dist"] == "dist-frontend"
    assert (project / "dist-frontend" / "index.html").is_file()
    assert (project / "src" / "benchmark.js").is_file()
    assert (project / "src-pywing" / "main.py").is_file()
    assert not (project / "node_modules").exists()


def test_run_summary_separates_cold_warm_and_aggregates_ipc() -> None:
    def run(total: float, ipc: list[float], rss: float) -> dict:
        return {
            "startup_ms": {"total": total},
            "first_visible_ms": total - 50,
            "memory": {
                "idle_tree_rss_mib": rss,
                "idle_tree_private_mib": rss / 2,
            },
            "ipc_samples_ms": ipc,
        }

    summary = measure._summarize_runs(
        [
            run(100, [1.0, 2.0], 400),
            run(80, [2.0, 3.0], 300),
            run(90, [3.0, 4.0], 350),
            run(110, [4.0, 5.0], 375),
        ]
    )

    assert summary["cold_startup_ms"] == 100
    assert summary["warm_startup_ms"]["median"] == 90
    assert summary["idle_tree_rss_mib"]["median"] == 362.5
    assert summary["ipc_roundtrip_ms"]["count"] == 8
    assert summary["ipc_roundtrip_ms"]["median"] == 3.0


def test_artifact_details_include_nested_files(tmp_path: Path) -> None:
    bundle = tmp_path / "bundle"
    (bundle / "nested").mkdir(parents=True)
    (bundle / "app.exe").write_bytes(b"1234")
    (bundle / "nested" / "data.bin").write_bytes(b"123456")

    details = measure._artifact_details(bundle)

    assert details["files"] == 2
    assert details["bytes"] == 10


def test_existing_results_are_not_overwritten_by_default(tmp_path: Path) -> None:
    output = tmp_path / "results.json"
    output.write_text('{"status": "completed", "old": true}', encoding="utf-8")

    with pytest.raises(measure.BenchmarkError, match="refusing to overwrite"):
        measure.run_session(_args(output))

    assert json.loads(output.read_text(encoding="utf-8"))["old"] is True


def test_failed_run_replaces_stale_completed_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "results.json"
    output.write_text('{"status": "completed", "old": true}', encoding="utf-8")

    def fail_build(*args, **kwargs) -> None:
        raise measure.BenchmarkError("intentional build failure")

    monkeypatch.setattr(measure, "_build_once", fail_build)
    with pytest.raises(measure.BenchmarkError, match="intentional build failure"):
        measure.run_session(_args(output, force=True))

    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["status"] == "failed"
    assert report["finished_at"] is not None
    assert report["error"]["message"] == "intentional build failure"
    assert "old" not in report
    with pytest.raises(measure.BenchmarkError, match="not completed"):
        measure.load_completed_report(output)


def test_metadata_failure_also_invalidates_stale_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "results.json"
    output.write_text('{"status": "completed", "old": true}', encoding="utf-8")

    def fail_metadata(*args, **kwargs) -> None:
        raise measure.BenchmarkError("metadata unavailable")

    monkeypatch.setattr(measure, "_new_report", fail_metadata)
    with pytest.raises(measure.BenchmarkError, match="metadata unavailable"):
        measure.run_session(_args(output, force=True))

    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["status"] == "failed"
    assert report["error"]["message"] == "metadata unavailable"
    assert "old" not in report


def test_successful_run_publishes_completed_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "results.json"
    monkeypatch.setattr(
        measure,
        "_build_once",
        lambda *args, **kwargs: {
            "command": "pyw build",
            "duration_ms": 50.0,
            "artifact": {},
            "executable": Path("unused"),
        },
    )
    monkeypatch.setattr(
        measure,
        "_measure_variant",
        lambda name, prune, args, frontend_dist: _variant(
            name, size=100 if name == "unpruned" else 60, duration=20.0
        ),
    )

    completed = measure.run_session(_args(output))

    assert completed["status"] == "completed"
    assert completed["full_build"]["duration_ms"] == 50.0
    assert completed["pruning_comparison"]["saved_bytes"] == 40
    assert completed["pruning_comparison"]["saved_percent"] == 40.0
    assert measure.load_completed_report(output)["run_id"] == completed["run_id"]


def test_frontend_uses_hello_add_for_ipc_round_trips() -> None:
    frontend = (measure.EXAMPLE_ROOT / "src" / "benchmark.js").read_text(
        encoding="utf-8"
    )

    assert "window.pywing" in frontend
    assert '"add", { a: 2, b: 3 }' in frontend
    assert frontend.index('"_bench_ready"') < frontend.index('"_bench_complete"')
    assert "performance.now()" in frontend


def test_published_windows_report_is_complete() -> None:
    report_path = (
        measure.REPO_ROOT
        / "docs"
        / "public"
        / "benchmarks"
        / "windows-2026-12-21.json"
    )
    report = measure.load_completed_report(report_path)

    assert {variant["name"] for variant in report["variants"]} == {
        "pruned",
        "unpruned",
    }
    for variant in report["variants"]:
        assert len(variant["builds"]) == 3
        assert len(variant["runs"]) == 5
        assert all(len(run["ipc_samples_ms"]) == 100 for run in variant["runs"])
    assert report["pruning_comparison"]["saved_bytes"] > 0

    for relative in ("docs/benchmarks.md", "docs/zh/benchmarks.md"):
        documentation = (measure.REPO_ROOT / relative).read_text(encoding="utf-8")
        assert "FORMAL_RESULTS" not in documentation
        assert "/benchmarks/windows-2026-12-21.json" in documentation
