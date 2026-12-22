# CLI reference

English | [中文](/zh/cli)

This page documents the `pyw` commands shipped on the current release line.
Stability labels follow the [0.1 API stability contract](/api-stability).
Human-readable CLI text is not a parsing interface; success exits `0` and
failure exits nonzero. Documented `--json` schemas may gain fields.

Install with pip (uv is optional):

```bash
python -m pip install "pywing==0.1.0rc1"
# optional: uv add "pywing==0.1.0rc1"
```

`pyw --help` and `pyw --version` are available after install.

| Command | Stability | Purpose |
| --- | --- | --- |
| `pyw init` | Stable | Scaffold into the current directory |
| `pyw new` | Stable | Scaffold into a new subdirectory |
| `pyw dev` | Stable | Run Vite plus the Python backend |
| `pyw build` | Stable | Build the frontend and package with fastbuild |
| `pyw plugin new` | Stable | Scaffold a local or package plugin |
| `pyw plugin list` | Stable | List built-in and configured plugins |
| `pyw doctor` | Stable | Read-only environment and project diagnostics |

Commands that load a project walk up from the current directory looking for
`pywing.toml`, unless you pass `--path`.

## `pyw init`

```bash
pyw init [--name TEXT]
```

Writes the Vite + `src-pywing` scaffold into the **current directory**. The
default app name is the directory name. Existing scaffold paths are not
overwritten; `.gitignore` is merged.

```bash
mkdir my-app && cd my-app
python -m pip install "pywing==0.1.0rc1"
pyw init
npm install
pyw dev
```

Use `pyw new` when the current directory already has files you want to keep.

## `pyw new`

```bash
pyw new NAME [--path DIRECTORY]
```

Creates `DIRECTORY/NAME` (default parent: `.`) and scaffolds the same layout as
`init`. The directory must not already exist. Spaces in `NAME` become hyphens.

```bash
pyw new my-app
cd my-app
npm install
pyw dev
```

A new app contains `pywing.toml`, `package.json`, Vite files, `src/`, and
`src-pywing/main.py`. The first `pyw dev` runs `npm install` when
`node_modules` is missing.

## `pyw dev`

```bash
pyw dev [--path DIRECTORY] [--reload/--no-reload]
```

Loads `pywing.toml`, starts the frontend command from `[build]` (the template
uses Vite on `http://127.0.0.1:5173` with `strictPort`), then runs the Python
entry. Default `--reload` restarts Python when backend files change; Vite HMR
covers frontend edits. `--no-reload` runs the entry once in the current
process.

Supported hosts: Windows, macOS, and Linux. Linux needs GTK 3 and WebKitGTK
4.1; its declared environments are listed in the [Linux Preview matrix](/linux-preview).
The command fails if `pywing.toml` is missing or the `dev_url` port is already
taken.

## `pyw build`

```bash
pyw build [--path DIRECTORY] [--console/--no-console]
          [--bundle dir|app|dmg|zip|installer]
          [--skip-frontend] [--no-sign]
```

Runs `[build].before_build_command` (template: `npm run build`) unless
`--skip-frontend` is set, then packages with **fastbuild**.

| `--bundle` | Platforms |
| --- | --- |
| `dir` (default) | Windows, macOS, Linux |
| `app`, `dmg` | macOS only |
| `zip` | macOS and Windows |
| `installer` | Windows only |

`--console` attaches a console on Windows, and on macOS `.app` bundles.
`--no-sign` skips macOS signing and notarization. Linux directory bundles still
need system GTK 3 and WebKitGTK 4.1 at runtime.

See the [packaging and troubleshooting guide](/packaging) for a complete
maintained-example workflow, extra resources, pruning, and remediation. Windows
ZIP and installer verification, upgrade checks, and signature inspection are in
the [Windows release checklist](/windows-release). Stable `[app]` / `[build]`
keys are listed in the [stability contract](/api-stability#cli-and-configuration).

## `pyw plugin new`

```bash
pyw plugin new NAME [--path DIRECTORY] [--ts/--js] [--package]
```

Without `--package`, scaffolds an app-local plugin into the loaded project:

- `src-pywing/plugins/<name>.py`
- `src/plugins/<name>.js` or `.ts`
- `[plugins.<name>] factory = "plugins.<name>:create"` in `pywing.toml`

Hyphens become underscores. Built-in names and duplicates are rejected.
`--ts` / `--js` choose the wrapper language; the default is TypeScript when
`tsconfig.json` exists.

With `--package`, writes a distributable tree `pywing-plugin-<name>/` under
`--path` or the current directory. See [Writing plugins](/plugins) and the
[plugin API](/plugin-api).

```bash
pyw plugin new my-tool
pyw plugin new github --package
python -m pip install -e ./pywing-plugin-github
```

## `pyw plugin list`

```bash
pyw plugin list [--path DIRECTORY] [--json]
```

Prints built-in plugins and, when a project is found, each configured plugin's
status. Without a project, text output still lists builtins and `--json`
sets `"project": null`.

`--json` schema:

```json
{
  "builtins": [{ "name": "clipboard", "description": "..." }],
  "project": null
}
```

or `"project": { "root": "...", "plugins": [ ... ] }`. Each plugin row includes
`name`, `kind`, `enabled`, `configured`, `options`, `factory`, `module`,
`resolution`, and `description`.

## `pyw doctor`

```bash
pyw doctor [--path DIRECTORY] [--json]
```

Runs read-only checks for OS, Python, pip, optional uv, Node/npm, fastbuild,
cache, the standalone build runtime, the platform WebView, and (when a
project is found) `pywing.toml`, the app entry, `npm install`, the dev port,
plugins, and build readiness.
Home-directory paths and common secret assignments are redacted. uv is
optional: a missing uv is `skip`, not a failure.

Exit status is `1` when any check has `"status": "fail"`. Warnings alone still
exit `0`.

`--json` schema (`schema_version` 1):

```json
{
  "schema_version": 1,
  "platform": "linux",
  "checks": [
    {
      "id": "python",
      "name": "Python",
      "status": "ok",
      "detail": "3.12.3 (...)",
      "fix": null
    }
  ],
  "summary": { "ok": 1, "warn": 0, "fail": 0, "skip": 0 },
  "ok": true
}
```

`status` is one of `ok`, `warn`, `fail`, `skip`. `fix` is a string or `null`.
Check `id` values are stable enough to script against; additive checks are
allowed.

## Project discovery and configuration

`dev`, `build`, `doctor`, `plugin new` (local mode), and `plugin list` look for
`pywing.toml` in `--path` or by walking parents of the current directory.
Invalid configuration raises an error that includes the file path, key, and a
remediation hint.

Built-in plugins are **opt-in**. A fresh scaffold does not enable `clipboard`,
`dialogs`, `notifications`, `single_instance`, or `global_shortcut` until you
add them under `[plugins]`.
