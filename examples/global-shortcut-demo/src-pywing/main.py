"""pywing backend entry (src-pywing).

The global_shortcut plugin is enabled from pywing.toml; the frontend owns
registration and handlers through @pywing/api / window.pywing.
"""

from __future__ import annotations

import os
from pathlib import Path

from pywing import App
from pywing.project import resolve_app_root

HERE = Path(__file__).resolve()
ROOT = resolve_app_root(HERE)


if __name__ == "__main__":
    app = App(
        base_dir=ROOT,
        debug=os.environ.get("PYWING_DEV") == "1",
    )
    app.run()
