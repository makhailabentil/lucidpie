#!/usr/bin/env python3
"""Golden prompts -> validated engine steps (JSON on stdout). Used by the JS layout test."""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))

from lucidpie import board_contract as bc  # noqa: E402


def main() -> None:
    out = {}
    for p in sorted((HERE / "model_responses").glob("*.json")):
        r = json.loads(p.read_text())
        out[p.stem] = {
            "prompt": r["prompt"],
            "expect": r["expect"],
            "steps": bc.structured_steps_from_text(json.dumps(r["structured"]), r["prompt"]),
        }
    json.dump(out, sys.stdout, ensure_ascii=False)


if __name__ == "__main__":
    main()
