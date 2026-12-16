"""Read one score request from stdin and write the bridge result to stdout."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from bridge import score_document  # noqa: E402


def main() -> None:
    raw = sys.stdin.read(1_000_001)
    if len(raw) > 1_000_000:
        json.dump({"error": "The review is larger than 1 MB."}, sys.stdout)
        sys.stdout.write("\n")
        return
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        json.dump({"error": "The request was not valid JSON."}, sys.stdout)
        sys.stdout.write("\n")
        return
    if not isinstance(payload, dict):
        json.dump({"error": "The request was not a JSON object."}, sys.stdout)
        sys.stdout.write("\n")
        return
    review_text = payload.get("review_text")
    case = payload.get("case")
    alias_mode = payload.get("alias_mode", "on")
    if not isinstance(review_text, str) or not isinstance(case, str) or not isinstance(alias_mode, str):
        json.dump({"error": "The request needs a review and a case."}, sys.stdout)
        sys.stdout.write("\n")
        return
    json.dump(score_document(review_text, case, alias_mode), sys.stdout)
    sys.stdout.write("\n")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        json.dump({"error": "The review could not be scored."}, sys.stdout)
        sys.stdout.write("\n")
        raise SystemExit(1) from None
