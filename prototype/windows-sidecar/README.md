# Windows native-host + Python-sidecar prototype

This directory is an isolated architecture experiment. It does not modify the
production launcher, Python window host, or public API.

## Layout

```text
pywing-sidecar.exe
  Win32 window + WebView2 + frontend bridge
                 │ current-user named pipes
                 │ uint32 length + JSON
                 ▼
python.exe sidecar
  hello commands + asyncio + event emitter
```

The native process creates two one-way pipes with owner/SYSTEM-only DACLs and
random names: one for native-to-Python requests and one for Python-to-native
replies/events. Separate handles avoid concurrent synchronous reads and writes
on a duplex handle. The sidecar authenticates with a separate per-run token.
Messages are UTF-8 JSON with a little-endian 32-bit length prefix and a 16 MiB
limit.

The prototype supports hello's `greet`, `add`, `slow_greet`, and
`stream_greet` commands, native `hide_window` and `quit_app`, and Python-to-JS
progress events. `open_window`, native menus, tray, splash, production plugin
loading, and multi-window routing are intentionally not implemented.

## Build and run from source

From the repository root:

```powershell
npm --prefix examples/hello run build
```

```powershell
prototype/windows-sidecar/build.bat
```

```powershell
prototype/windows-sidecar/run.ps1
```

`run.ps1` generates `build/sidecar.conf` with absolute local paths. The config
and native build outputs are not source files.

## Compare with the same packaged runtime

Build the ordinary hello bundle, then point the native prototype at its
CPython, compiled hello entry, frontend, and site-packages:

```powershell
uv run pyw build --path examples/hello
```

```powershell
prototype/windows-sidecar/run.ps1 -Bundle examples/hello/dist/pywing-hello-fast
```

For only regenerating the configuration without opening a window:

```powershell
prototype/windows-sidecar/run.ps1 -Bundle examples/hello/dist/pywing-hello-fast -ConfigureOnly
```

Use `-Build` with either command to rebuild the native executable first.

## Observed Windows result — 2026-12-21

Five alternating launches per target, 100 measured IPC calls per launch, the
same packaged CPython 3.14.11 runtime and WebView2 profile. The current host
used the plain-UI switch, and the harness waited for WebView children to exit
plus one second before starting the next target.

| Metric | Current Python UI host | Native host + sidecar |
| --- | ---: | ---: |
| Cold application startup | 904.4 ms | 625.7 ms |
| Warm startup, median of four runs | 903.4 ms | 612.4 ms |
| Idle process-tree RSS, median | 384.0 MiB | 334.4 MiB |
| Idle process-tree Private Bytes, median | 156.6 MiB | 124.0 MiB |
| IPC round trip, median (500 calls) | 0.8 ms | 1.7 ms |
| IPC round trip, p95 | 1.5 ms | 2.5 ms |
| Processes | 9 | 9 |

[Raw report](comparison-windows-2026-12-21.json).

The result is promising but is not proof that every difference is inherent to
the architecture. Python plus the native executable accounts for only about
3 MiB of the Private Bytes reduction; roughly 29 MiB is in the WebView2 child
process group and needs further isolation before making a general memory claim.
The prototype also lacks full hello feature parity. The extra local IPC hop is
measurable: median latency increased by about 0.9 ms in this scenario.

**Recommendation:** keep the sidecar route as a prototype worth further
exploration, but do not replace the production host on this evidence alone.
Promotion requires feature parity, a real JSON implementation, backend crash
recovery, cancellation/backpressure, transport hardening, and an explanation of
the WebView2 process-group difference. The prototype does not reduce process
count; its value is separating native UI ownership from Python business logic.

## A/B measurement

Build both targets and enable the current host's opt-in benchmark URL in the
**generated** bundle configuration:

```powershell
uv run pyw build --path examples/hello
```

```powershell
prototype/windows-sidecar/build.bat
```

```powershell
prototype/windows-sidecar/run.ps1 -Bundle examples/hello/dist/pywing-hello-fast -ConfigureOnly -BenchmarkUrl
```

Run five alternating launches and 100 measured `add` calls per launch. The
`--plain-current-ui` flag disables hello's splash/tray/menu so the comparison
is closer to the prototype's implemented feature set:

```powershell
uv run python prototype/windows-sidecar/measure.py --current-exe examples/hello/dist/pywing-hello-fast/pywing-hello.exe --sidecar-exe prototype/windows-sidecar/build/pywing-sidecar.exe --runs 5 --ipc-rounds 100 --plain-current-ui --output prototype/windows-sidecar/build/comparison.json --force
```

The sidecar run also verifies `greet`, `slow_greet`, `stream_greet`, and two
progress events. The report records every startup, process-tree memory sample,
and IPC duration. It starts as `running`, finishes as `completed` or `failed`,
and refuses to overwrite an existing report unless `--force` is explicit.

Protocol unit tests:

```powershell
uv run pytest tests/test_windows_sidecar_prototype.py -q
```

## Security and scope

The pipe ACL and token protect the transport against other users and accidental
cross-instance connections. Resource responses are restricted to the configured
frontend directory; navigations and IPC are restricted to `pywing://localhost/`.
This is a prototype, not a completed security review. Before promotion into the
framework it still needs the production URL policy, plugin/window routing,
cancellation, backpressure, backend crash recovery, and the full packaged E2E
matrix.
