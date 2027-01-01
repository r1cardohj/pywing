"""Real-WebView E2E for generated schema commands, events, and IPC errors."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from pywing.project import DEFAULT_TOML
from pywing.testing import launch

pytestmark = pytest.mark.skipif(
    sys.platform.startswith("linux") and not os.environ.get("DISPLAY"),
    reason="real-window E2E tests on Linux require a display (run under xvfb-run)",
)

BACKEND = '''from __future__ import annotations

from dataclasses import field
from pathlib import Path

from pywing import App, command, schema, typed_event

ROOT = Path(__file__).resolve().parents[1]


@schema
class Address:
    city: str
    zip_code: str = "00000"


@schema
class Order:
    customer: str
    address: Address
    tags: list[str] = field(default_factory=list)


@schema
class OrderResult:
    summary: str
    city: str
    tags: list[str]


@schema
class OrderProgress:
    order_id: str
    percent: int
    label: str = "queued"


OrderProgressEvent = typed_event("order-progress", OrderProgress)


@command
def create_order(order: Order) -> OrderResult:
    assert isinstance(order, Order)
    assert isinstance(order.address, Address)
    return OrderResult(
        summary=f"{order.customer}@{order.address.city}:{order.address.zip_code}",
        city=order.address.city,
        tags=order.tags,
    )


@command
def emit_order_progress(order_id: str) -> str:
    OrderProgressEvent.emit({"order_id": order_id, "percent": 25})
    OrderProgressEvent.emit(
        OrderProgress(order_id=order_id, percent=100, label="done")
    )
    return "emitted"


if __name__ == "__main__":
    App(url="pywing://localhost/", base_dir=ROOT, title="Schema E2E", splash=False).run()
'''

INDEX_HTML = """<!doctype html>
<html>
<head><meta charset="utf-8"><title>Schema E2E</title></head>
<body>
  <button id="run-valid">Run valid</button>
  <button id="run-event">Run event</button>
  <button id="run-invalid">Run invalid</button>
  <pre id="output">idle</pre>
  <script type="module" src="./main.js"></script>
</body>
</html>
"""

MAIN_TS = r'''
import { InvokeError } from "@pywing/api";
import { api, events } from "./generated/pywing.js";

type IpcErrorShape = {
  code?: string;
  details?: {
    issues?: Array<{ path: Array<string | number>; message: string }>;
  };
};

const state: { valid: unknown; invalid: unknown; events: unknown[] } = {
  valid: null,
  invalid: null,
  events: [],
};
(window as any).__schemaE2E = state;

events.orderProgress.on((payload) => {
  state.events.push(payload);
});

const output = document.getElementById("output")!;

document.getElementById("run-valid")!.addEventListener("click", async () => {
  const result = await api.createOrder({
    order: {
      customer: "Ada",
      address: { city: "Hangzhou" },
    },
  });
  state.valid = result;
  output.textContent = `valid:${result.summary}`;
});

document.getElementById("run-event")!.addEventListener("click", async () => {
  state.events.length = 0;
  const result = await api.emitOrderProgress({ order_id: "order-7" });
  output.textContent = `event:${result}`;
});

document.getElementById("run-invalid")!.addEventListener("click", async () => {
  try {
    await api.createOrder({
      order: { customer: "Ada", address: "not-an-address" as any },
    });
  } catch (error) {
    const ipcError = error as IpcErrorShape;
    state.invalid = {
      isInvokeError: error instanceof InvokeError,
      code: ipcError.code ?? "",
      issues: ipcError.details?.issues ?? [],
      message: error instanceof Error ? error.message : String(error),
    };
    output.textContent = "error:received";
  }
});
'''

TYPECHECK_TS = r'''
import { api } from "./generated/pywing.js";

api.createOrder({
  order: { customer: "Ada", address: { city: "Hangzhou", zip_code: "1" } },
});

// @ts-expect-error customer must be string
api.createOrder({ order: { customer: 123, address: { city: "Hangzhou" } } });

// @ts-expect-error address is required
api.createOrder({ order: { customer: "Ada" } });
'''

TSCONFIG = """{
  "compilerOptions": {
    "target": "ES2022",
    "module": "ES2022",
    "moduleResolution": "Bundler",
    "lib": ["ES2022", "DOM"],
    "strict": true,
    "skipLibCheck": true,
    "rootDir": "src",
    "outDir": "dist-frontend"
  },
  "include": ["src/**/*.ts"]
}
"""


def _run_checked(command: list[str], *, cwd: Path | None = None) -> None:
    proc = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=180)
    assert proc.returncode == 0, f"{command}\n{proc.stdout}\n{proc.stderr}"


def _write_schema_project(root: Path) -> Path:
    app_dir = root / "schema-app"
    (app_dir / "src-pywing").mkdir(parents=True)
    (app_dir / "src" / "generated").mkdir(parents=True)
    (app_dir / "pywing.toml").write_text(
        DEFAULT_TOML.format(name="schema-e2e", title="Schema E2E"), encoding="utf-8"
    )
    (app_dir / "src-pywing" / "main.py").write_text(BACKEND, encoding="utf-8")
    (app_dir / "src" / "main.ts").write_text(MAIN_TS, encoding="utf-8")
    (app_dir / "src" / "typecheck.ts").write_text(TYPECHECK_TS, encoding="utf-8")
    (app_dir / "tsconfig.json").write_text(TSCONFIG, encoding="utf-8")
    return app_dir


def _build_generated_frontend(app_dir: Path) -> None:
    repo_root = Path(__file__).resolve().parents[1]
    api_dir = repo_root / "packages" / "api"
    npm = shutil.which("npm")
    node = shutil.which("node")
    if npm is None or node is None:
        pytest.skip("node and npm are required for generated client E2E")

    _run_checked([npm, "ci", "--ignore-scripts"], cwd=api_dir)
    _run_checked([npm, "run", "build"], cwd=api_dir)

    _run_checked(
        [sys.executable, "-m", "pywing.cli", "types", "--path", str(app_dir)],
        cwd=app_dir,
    )
    _run_checked(
        [sys.executable, "-m", "pywing.cli", "types", "--path", str(app_dir), "--check"],
        cwd=app_dir,
    )

    local_api = app_dir / "node_modules" / "@pywing" / "api"
    shutil.copytree(api_dir / "dist", local_api / "dist")
    shutil.copy2(api_dir / "package.json", local_api / "package.json")

    tsc = api_dir / "node_modules" / "typescript" / "bin" / "tsc"
    _run_checked([node, str(tsc), "-p", str(app_dir / "tsconfig.json")], cwd=app_dir)

    dist = app_dir / "dist-frontend"
    shutil.copytree(api_dir / "dist", dist / "pywing-api")
    (dist / "index.html").write_text(INDEX_HTML, encoding="utf-8")

    generated_js = dist / "generated" / "pywing.js"
    generated_code = generated_js.read_text(encoding="utf-8")
    assert '"@pywing/api"' in generated_code
    generated_js.write_text(
        generated_code.replace('"@pywing/api"', '"../pywing-api/index.js"'),
        encoding="utf-8",
    )

    main_js = dist / "main.js"
    main_code = main_js.read_text(encoding="utf-8")
    assert '"@pywing/api"' in main_code
    main_js.write_text(
        main_code.replace('"@pywing/api"', '"./pywing-api/index.js"'),
        encoding="utf-8",
    )


def test_generated_schema_ipc_events_and_errors_in_webview(tmp_path: Path) -> None:
    app_dir = _write_schema_project(tmp_path)
    _build_generated_frontend(app_dir)

    with launch(app_dir, startup_timeout=60.0) as app:
        app.wait_until("typeof window.__schemaE2E === 'object'", timeout=20.0)
        app.wait_for("#run-valid", timeout=20.0)

        app.click("#run-valid")
        app.wait_until("window.__schemaE2E && window.__schemaE2E.valid !== null", timeout=15.0)
        valid = app.eval("window.__schemaE2E.valid")
        assert valid == {
            "summary": "Ada@Hangzhou:00000",
            "city": "Hangzhou",
            "tags": [],
        }
        assert app.text("#output") == "valid:Ada@Hangzhou:00000"

        app.click("#run-event")
        app.wait_until("window.__schemaE2E.events.length === 2", timeout=15.0)
        events = app.eval("window.__schemaE2E.events")
        assert events == [
            {"order_id": "order-7", "percent": 25, "label": "queued"},
            {"order_id": "order-7", "percent": 100, "label": "done"},
        ]
        assert app.wait_for("#output", text="event:emitted", timeout=10.0) == "event:emitted"

        app.click("#run-invalid")
        app.wait_until("window.__schemaE2E.invalid !== null", timeout=15.0)
        invalid = app.eval("window.__schemaE2E.invalid")
        assert invalid["isInvokeError"] is True
        assert invalid["code"] == "validation_error"
        paths = [issue["path"] for issue in invalid["issues"]]
        assert ["order", "address"] in paths
        assert all(issue["message"] for issue in invalid["issues"])
        assert app.text("#output") == "error:received"
