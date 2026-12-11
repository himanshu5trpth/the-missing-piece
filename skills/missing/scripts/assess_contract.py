"""Helper script to assess an AnswerContract JSON file using The Missing Piece."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from the_missing_piece.engine import assess_contract, build_demo_contract  # noqa: E402
from the_missing_piece.models import AnswerContract  # noqa: E402


def main() -> int:
    if len(sys.argv) > 1:
        raw = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
        contract = AnswerContract.from_dict(raw)
    else:
        contract = build_demo_contract()
    result = assess_contract(contract)
    print(json.dumps(result.to_dict(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
