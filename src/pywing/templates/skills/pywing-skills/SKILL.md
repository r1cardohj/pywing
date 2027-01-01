---
name: pywing-skills
description: Use for any work on this native pywing desktop app (Python NativeView and pywing.ui widgets on Windows or macOS) - adding or fixing Python UI and Signals, windows/menus/tray, plugins, pywing.toml, testing, native packaging with pyw build, automation, or signed updates. Loads version-matched guidance from the pywing CLI installed for this app.
---

# pywing native skills

This project uses native pywing: pure Python UI built with `NativeView` and
`pywing.ui` widgets running in the native C++ host on Windows or macOS (Python
>= 3.12). The pywing CLI installed for this app carries version-matched guides.
Run it from the app's root directory (the one containing `pywing.toml`), using
the first runner that works:

```sh
uv run pyw skills                 # uv-managed environment
.venv/bin/pyw skills              # POSIX virtualenv (macOS)
.venv/Scripts/pyw skills          # Windows virtualenv (or .venv/Scripts/pyw.exe)
pyw skills                        # active virtualenv or pyw on PATH
```

`pyw skills` (or `pyw skills list`) lists the guides bundled with that exact
pywing version and when to use each. Read only the guide(s) relevant to the
current task with the same runner:

```sh
uv run pyw skills get development   # NativeView UI, widgets, windows, plugins, config, build
uv run pyw skills get testing       # pure Python/tree tests, native integration, launch() E2E
uv run pyw skills get automation    # pyw automation snapshots, refs, actions, screenshots
```

If you have `python` in the project's environment but no `pyw` script on PATH,
you can also run `uv run python -m pywing.cli skills get development` (or the
virtualenv's Python with `-m pywing.cli skills get <name>`).

When creating a new app, `pyw new <name>` and `pyw init` install this stub into
`.agents/skills/pywing-skills/` (including `agents/openai.yaml`) and
`.claude/skills/pywing-skills/` (`SKILL.md` only). Refresh an existing project's
stub from an environment with pywing via `pyw skills install` (or
`pyw skills install /path/to/project`). It updates only the `pywing-skills` stub
files and preserves other skills and custom files.

If none of the Python/CLI runners exists (for example after moving a checkout),
recreate or activate the project's virtualenv and install/restore pywing before
running `pyw` commands. Keep pywing pinned/installed consistently so the guides
and Python APIs match the runtime.
