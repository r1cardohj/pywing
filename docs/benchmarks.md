# Reproducible benchmarks

English | [中文](/zh/benchmarks)

This page publishes the 0.1 Windows performance baseline for the maintained
[`examples/hello`](https://github.com/r1cardohj/pywing/tree/master/examples/hello)
application. Every number comes from the linked raw report; no competitor or
performance claim is inferred from a different scenario.

## Windows baseline — 2026-12-21

The benchmark keeps hello's Vite frontend, splash, native menu, tray, and IPC
commands. Benchmark-only commands are enabled by `PYWING_BENCH_OUT`, and the
frontend measurement entry point is loaded only with `?benchmark=1`. The normal
hello launch path does not enable either one.

The raw report records the exact Git revision and whether tracked files were
dirty. Compare results only after checking that source metadata.

[Download the completed raw JSON report](/benchmarks/windows-2026-12-21.json).

### Environment

| Item | Value |
| --- | --- |
| OS | Windows 11, build 26100, AMD64 |
| CPU | Intel64 Family 6 Model 94 Stepping 3; 4 physical / 8 logical CPUs |
| Memory | 28,552.8 MiB total |
| Build Python | 3.14.0 |
| Packaged Python | 3.14.11 |
| WebView2 | 159.0.4402.72 |
| Python package | pywing 0.0.6 |
| Source | `20c4ac5` plus the tracked #33 working-tree changes |
| Samples | 3 paired builds per variant; 5 launches and 500 measured IPC calls per variant |

### Artifact and build results

| `prune_stdlib` + `prune_pywin32` | Directory artifact | Files | Fastbuild-only time, median |
| --- | ---: | ---: | ---: |
| Off | 50.308 MiB (52,751,375 bytes) | 1,334 | 15.57 s |
| On | 31.036 MiB (32,543,751 bytes) | 579 | 16.87 s |
| Reduction | **19.272 MiB (38.307%)** | **755 fewer** | — |

The paired build-time ranges are 14.73–16.83 s with pruning off and
16.12–17.22 s with pruning on. These three warm-cache samples are a baseline,
not evidence that pruning makes builds faster or slower. The separate full
`pyw build`, including fresh npm installation and Vite, took **19.97 s** once.

### Runtime results with pruning on

| Metric | Measured result | Sample basis |
| --- | ---: | --- |
| Cold application startup | **1,365 ms** | First launch; first visible at 652 ms |
| Warm startup, median | **1,261 ms** | 4 later launches |
| Idle process-tree RSS, median | **394.1 MiB** | 5 runs, 3 samples per run |
| Idle process-tree private memory, median | **162.8 MiB** | 5 runs, 3 samples per run |
| IPC round trip, median | **0.90 ms** | 500 calls |
| IPC round trip, p95 | **1.70 ms** | 500 calls |

The IPC mean is 1.019 ms and the maximum is 2.9 ms. Startup and memory values
are published only for the default pruned configuration; the unpruned runs are
retained in the raw report without claiming a like-for-like cold-cache winner.

## Measurement procedure

### Build time and artifact size

- The initial `pyw build` is a full build with fresh `node_modules`; it includes
  npm installation, Vite, and fastbuild. Its wall time is reported separately.
- That build also warms the fastbuild runtime cache and supplies one immutable
  `dist-frontend` for all paired builds.
- Each pruning variant is built into a fresh temporary copy of hello with
  `pyw build --skip-frontend`. The harness times the subprocess externally and
  walks the resulting directory itself; it does not scrape human CLI output.
- Artifact size is the sum of every file in the uncompressed directory bundle,
  including the launcher, Python runtime, frontend, and native libraries. ZIP
  and installer sizes are not included in this baseline.
- **Pruning off** means `prune_stdlib = false` and `prune_pywin32 = false`.
  **Pruning on** sets both to `true`. Always-on runtime cleanup and
  framework/other-platform file exclusion remain enabled in both variants, so
  this is not a comparison against a completely untouched CPython runtime.

### Startup

- **Cold application startup** is the first launch of the final newly built
  artifact. It is measured from immediately before process creation until the
  frontend's bridge-ready command reaches Python.
- The OS file cache and shared WebView profile are **not** flushed. This is not
  a cold-boot or first-ever-WebView measurement. The first run also initializes
  a new copy of the application, while later runs measure fresh processes of
  that same artifact.
- **First visible** comes from the native host trace. **Warm startup** is the
  median of the remaining four launches. Lower values are better, but a single
  cold value should not be treated as a stable distribution.

### Idle memory

After startup and IPC measurement, the app settles for 1.5 seconds. The harness
takes three process-tree samples at one-second intervals and uses their median
for that run. The published values summarize five runs.

RSS is resident set size; private memory is Windows private bytes. Both are
reported in MiB and include child WebView processes visible to the harness.
WebView2 uses a shared profile, so close other pywing apps before measuring and
do not interpret this as total system-wide browser memory.

### IPC round-trip latency

The frontend uses `performance.now()` around sequential
`await pywing.invoke("add", { a: 2, b: 3 })` calls and verifies that every result
is `5`. Each application run performs five warm-up calls, excluded from the
results, followed by 100 measured calls. A sample therefore includes frontend
serialization, native transport, Python command execution, and the native reply.

The raw report retains every sample. Median is the 50th percentile; p95 uses the
nearest-rank method on the sorted samples.

## Reproduce this benchmark

Prerequisites: a Windows desktop session, Python 3.12+, uv, Node.js/npm, and
Microsoft Edge WebView2. Close other pywing applications and avoid running
builds, tests, or other heavy workloads during measurement.

From the repository root, select the source revision you want to measure and
install the locked development dependencies:

```bash
uv sync --group dev
```

Run the formal scenario with a **new** output path:

```bash
uv run python scripts/bench/measure.py --build-runs 3 --runs 5 --ipc-rounds 100 --output docs/public/benchmarks/windows-YYYY-MM-DD.json
```

For a quick functional check rather than publishable statistics:

```bash
uv run python scripts/bench/measure.py --build-runs 1 --runs 1 --ipc-rounds 5 --output scripts/bench/results-smoke.json
```

Temporary hello projects are created beside `examples/hello` so its relative
`file:../../packages/api` dependency remains valid. They are removed when the
session ends.

The output starts as `status: "running"` and ends as `completed` or `failed`.
The writer never falls back to older data. An existing output is rejected by
default; `--force` deliberately replaces it with a new running report before
metadata collection or building begins. Publish a report only when
`load_completed_report()` accepts it, and update this page and its raw JSON
together.

Benchmarks are manual release measurements rather than blocking CI checks:
shared CI hosts are too noisy for stable performance gates. Use the stored
environment, raw samples, and procedure as the baseline for future comparisons.
