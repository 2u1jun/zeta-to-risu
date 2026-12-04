#!/usr/bin/env python3
"""Convenience standalone runner (`python3 zeta2risu.py <url>` or `--serve`)."""

import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from zeta_to_risu.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
