---
name: pywing-skills
description: Use for any work on this pywing desktop app (Python backend in src-pywing + web frontend in src, built with pywing) - adding or fixing @command IPC, typed events, windows/menus/tray, built-in plugins, upgrading pywing, testing, packaging with pyw build, or signed auto-updates. Loads version-matched guidance from the pywing CLI installed for this app.
---

# pywing skills

The pywing CLI carries guidance for agents, matching the pywing version
installed for this app. Run it from the app's root directory (the one with
`pywing.toml`), using the first runner that works:

```sh
uv run pyw skills                 # uv-managed environment
.venv/bin/pyw skills              # POSIX virtualenv
.venv/Scripts/pyw skills          # Windows virtualenv (PowerShell/Git Bash: .venv/Scripts/pyw.exe)
pyw skills                        # active virtualenv or pyw on PATH
```

`skills` lists the guides this pywing version ships and when to use each.
Read only the guide(s) relevant to the current task with the same runner:

```sh
uv run pyw skills get development
uv run pyw skills get testing
uv run pyw skills get automation
```

If none of the runners exists (for example after moving the checkout),
recreate the environment (for example `uv sync` or installing `pywing` into
`.venv`) or run `pyw skills install` from an environment that has pywing.
