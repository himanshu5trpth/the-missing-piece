"""Thin CLI entrypoint for `missing`."""

from __future__ import annotations

import sys
from pathlib import Path

# Allow running directly from repo root without editable install
_SRC_DIR = Path(__file__).resolve().parent
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from the_missing_piece.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
