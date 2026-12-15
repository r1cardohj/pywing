# pywing global shortcut demo

Demonstrates the built-in `global_shortcut` plugin with the Tauri-style
`register(shortcuts, handler)` API and `Pressed` / `Released` events.

## Run

```powershell
npm install
npm run build
pyw dev
```

Or run the packaged app:

```powershell
pyw build
./dist/pywing-global-shortcut-demo.exe
```

## What to try

- Press `Ctrl+Shift+Space`, `Ctrl+Alt+K`, or `Ctrl+Alt+L` — even while another
  app has focus. The window shows `Pressed` then `Released`.
- Unregister/re-register individual shortcuts, or click **Unregister all** and
  verify the shortcuts no longer fire.
- `@pywing/api` is referenced from `../../packages/api` in this repo until the
  updated frontend API is published to npm; switch it to `^0.0.4` afterwards.
