# pywing-plugin-counter

A distributable [pywing](https://github.com/r1cardohj/pywing) plugin package
exposing the `counter` plugin.

Plugin development guide:
https://github.com/r1cardohj/pywing/blob/master/docs/plugins.md

## Layout

```text
pyproject.toml                  # Python backend package
src/pywing_plugin_counter/
  __init__.py
js/                             # optional npm frontend package
  package.json
  tsconfig.json
  src/index.ts
```

## Backend

Install the package in editable mode into the Python environment used by your
pywing app:

```powershell
uv pip install -e .
# or: python -m pip install -e .
```

Register it in the app's `pywing.toml` by name (or with options):

```toml
[plugins]
counter = true
```

```toml
[plugins.counter]
example_option = "value"
```

pywing resolves the installed package through the `pywing.plugins` entry point
declared in `pyproject.toml` (with `pywing_plugin_counter:create` as the convention
fallback in frozen builds). `pyw build` automatically includes `pywing_plugin_counter`
in the Nuitka build.

## Frontend package

`js/` is a standard TypeScript npm package that calls the plugin through
`@pywing/api`:

```powershell
cd js
npm install
npm run build
```

The generated package name is `pywing-plugin-counter`; rename it (for example to your own
npm scope) before publishing if needed. In a pywing app:

```powershell
npm install pywing-plugin-counter
```

```ts
import { ping } from "pywing-plugin-counter";

await ping("hi");
```

The app also needs `@pywing/api` (new `pyw new` apps already depend on it).

## Build and publish

Python package:

```powershell
uv build
uv publish
```

Or with twine:

```powershell
python -m build
twine upload dist/*
```

Frontend package:

```powershell
cd js
npm publish --access public
```

Keep the `pywing.plugins` entry point in `pyproject.toml`; it declares the
plugin name and backend factory for pywing tooling.
