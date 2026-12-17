# Linux prebuilt launchers

CI builds `pywing-launcher-<arch>` from `native/launcher/main.cpp` and stages
them here for the PyPI wheel. `pyw build` uses these binaries when present and
only compiles locally if they are missing.

Rebuild locally:

```bash
scripts/build_launcher.sh
```
