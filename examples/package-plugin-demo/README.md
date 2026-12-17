# Package plugin demo

A pywing plugin distributed as two packages in one repository, scaffolded with the
CLI and then filled in with real counter behavior:

```text
package-plugin-demo/
  pywing-plugin-counter/          # pyw plugin new counter --package
    pyproject.toml                # Python backend package (PyPI)
    src/pywing_plugin_counter/
      __init__.py                 # CounterPlugin + create(start, step)
    js/                           # TypeScript npm frontend package
      package.json                # pywing-plugin-counter
      tsconfig.json
      src/index.ts                # typed counter API using @pywing/api
  app/                            # pyw new app, wired to the plugin
    pywing.toml                   # enables "counter" with start=1, step=2
    src/main.ts                   # typed import from pywing-plugin-counter
    src-pywing/main.py
```

The plugin is enabled by name in the app's `pywing.toml`; no `factory` path is
needed:

```toml
[plugins.counter]
start = 1
step = 2
```

`start` and `step` are passed to the plugin's `create()` function as keyword
arguments.

## Run it

Install the Python plugin package into the same Python environment that runs
`pyw`:

```powershell
uv pip install -e ./pywing-plugin-counter
# or: python -m pip install -e ./pywing-plugin-counter
```

Build the local npm frontend package, then install the app dependencies:

```powershell
cd pywing-plugin-counter/js
npm install
npm run build
cd ../../app
npm install
npm run typecheck
pyw dev
```

Click **Increment** — the count starts at the configured `start = 1` and increases
by step `2`; **Reset** returns it to `1`. Each change is also pushed through the
`counter-changed` event.

Inspect the resolved plugin configuration while the package is installed:

```powershell
pyw plugin list --path .
```

`pyw build` automatically collects `pywing_plugin_counter` into the fastbuild
bundle, and the frontend npm package provides the TypeScript types.
