"""Dedicated Windows .exe / desktop entry point for PyInstaller (--windowed).

Double-clicking `zeta-to-risu.exe` opens the graphical UI directly with no
terminal window. Passing `--smoke-test` verifies bundled imports in CI without
requiring an interactive desktop session.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Support running directly from source checkout without pip install
SRC_DIR = Path(__file__).resolve().parent / "src"
if SRC_DIR.exists() and str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


def main() -> int:
    if "--smoke-test" in sys.argv:
        import tkinter  # noqa: F401
        from PIL import Image, ImageTk  # noqa: F401
        from zeta_to_risu import __version__
        from zeta_to_risu.gui import build_preview_text, resolve_resource_path  # noqa: F401

        assert resolve_resource_path("assets/icon.ico").exists(), "Bundled icon.ico missing"
        if sys.stdout is not None:
            print(f"zeta-to-risu desktop smoke-test OK (v{__version__})")
        return 0

    from zeta_to_risu.gui import launch_gui

    initial_url = ""
    for arg in sys.argv[1:]:
        if arg.startswith(("http://", "https://")):
            initial_url = arg
            break

    launch_gui(initial_url=initial_url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
