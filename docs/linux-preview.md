# Linux Preview support matrix

English | [中文](/zh/linux-preview)

::: warning Preview, not general Linux support
Linux is the least verified pywing platform. The Preview covers only the
explicit environments and backend below. A successful headless build is not
proof that a WebKitGTK window works on another distribution or display server.
:::

## Declared matrix

| Area | Declared Preview | Unsupported or unverified |
| --- | --- | --- |
| Distribution / architecture | Ubuntu 24.04 x86_64 for X11 GUI and IPC CI; Ubuntu 26.04.1 x86_64 for headless directory-artifact CI | Other distributions and releases are unverified |
| CPU | x86_64, using the prebuilt `pywing-launcher-x86_64` | Linux arm64 is unverified and the wheel does not ship a Linux arm64 launcher |
| UI backend | GTK 3.0 with the WebKit2 **4.1** GI API | WebKit2 4.0 and 6.0 are not fallbacks in the current host |
| Display | X11; CI uses Xvfb on Ubuntu 24.04 | Native Wayland behavior and individual X11 compositors are unverified |
| Packaging | Directory bundle produced by `pyw build --bundle dir` | No Linux installer, AppImage, Snap, or Flatpak is declared for 0.1 |
| Global shortcuts | X11 `XGrabKey` path only | Pure Wayland raises `NotSupportedError`; XWayland is best-effort, not native Wayland support |

A green generic Ubuntu unit-test job alone does not certify this matrix. GTK
tests can skip when GI or a display is unavailable.

## Install runtime dependencies

Debian / Ubuntu:

```bash
sudo apt update
sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1
```

Fedora / RHEL:

```bash
sudo dnf install python3-gobject gtk3 webkit2gtk4.1
```

PyGObject is supplied by the system packages. If `gi` is unavailable inside a
virtual environment, recreate it with system packages visible and reinstall the
project dependencies:

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -e ".[dev]"
```

For an application rather than a source checkout, install `pywing` instead of
`-e ".[dev]"`. Python must still be 3.12 or newer.

## Diagnostics and their limits

Run:

```bash
pyw doctor
```

The Linux WebView check verifies that `gi` imports and that GTK 3.0 and WebKit2
4.1 typelibs are available. Follow its apt/dnf remediation when either is
missing. It does **not** prove that a compositor is running, that a window can
open, or that X11 key grabs will succeed.

For the declared X11 environment, the pull-request workflow additionally runs
`tests/test_linux.py` and `scripts/smoke_linux_gui.py` under Xvfb. That smoke
opens a real WebKitGTK window and completes a command round trip. Screenshots
are uploaded as the `linux-gui-smoke` artifact.

## X11, Wayland, and global shortcuts

The GTK host can only be claimed as verified for the X11 scenario above. Do not
infer native Wayland support from a window that happens to work through
XWayland. Record `XDG_SESSION_TYPE`, `DISPLAY`, `WAYLAND_DISPLAY`, and the
compositor when testing another environment.

The global-shortcut plugin uses X11. On a pure Wayland session it raises
`NotSupportedError`; setting `DISPLAY` on Wayland merely attempts the
X11/XWayland path. Applications must keep their own shortcut conflict handling
and should provide an in-app alternative.

## Build and verify a directory artifact

From a maintained project such as `examples/hello`:

```bash
pyw doctor --path examples/hello
pyw build --path examples/hello --bundle dir
./examples/hello/dist/pywing-hello-fast/pywing-hello
```

Run the last command from an active desktop session. The install machine still
needs GTK 3 and WebKitGTK 4.1; the directory bundle does not include them.

The existing `fastbuild-smoke (ubuntu-latest)` job builds and executes the
current directory artifact, then repeats execution after relocating the runtime
cache and hiding source trees. The
[2026-12-21 master run](https://github.com/r1cardohj/pywing/actions/runs/50735330132)
used Ubuntu 26.04.1 x86_64. Its fixture is headless and does not create an
`App` or WebView, so it verifies artifact execution and relocation only.

When recording a new manual result, include the commit, `/etc/os-release`,
`uname -m`, WebKitGTK 4.1 package version, display server/compositor, commands,
and artifact run URL. Mark every unmeasured combination unverified rather than
extending this matrix by inference.
