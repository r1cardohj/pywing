# pywing-plugin-counter

A small distributable [pywing](https://github.com/r1cardohj/pywing) plugin package
used by `examples/package-plugin-demo`. It keeps an in-memory counter, accepts
`start` / `step` options, and emits `counter-changed` events.

Plugin development guide:
https://github.com/r1cardohj/pywing/blob/master/docs/plugins.md

## Backend

Install the package in editable mode into the Python environment used by your
pywing app:

```powershell
uv pip install -e .
# or: python -m pip install -e .
```

Enable it in the app's `pywing.toml` and pass options:

```toml
[plugins.counter]
start = 1
step = 2
```

pywing resolves the installed package through the `pywing.plugins` entry point
declared in `pyproject.toml` (with `pywing_plugin_counter:create` as the convention
fallback in frozen builds). `pyw build` automatically collects
`pywing_plugin_counter` into the fastbuild bundle.

The `pywing>=0.0.6,<0.2` dependency in `pyproject.toml` is also the plugin's
compatibility declaration. Development, plugin inspection, and fastbuild enforce
it when package metadata is available.

Commands:

- `increment(step?)` — add `step` (or the configured default) and emit
  `counter-changed`
- `get_count()` — return `{count, start, step}`
- `reset()` — reset to `start` and emit `counter-changed`

## Frontend package

`js/` is a standard TypeScript npm package that calls the plugin through
`@pywing/api`:

```powershell
cd js
npm install
npm run build
```

In a pywing app:

```powershell
npm install pywing-plugin-counter
```

```ts
import {
  getCount,
  increment,
  onCounterChanged,
  reset,
  type CounterSnapshot,
} from "pywing-plugin-counter";

const snapshot: CounterSnapshot = await increment();
const unlisten = onCounterChanged((next) => console.log(next.count));
```

The app also needs `@pywing/api` (new `pyw new` apps already depend on it).

## Build and publish

Python package:

```powershell
uv build
uv publish
```

Frontend package:

```powershell
cd js
npm publish --access public
```
