"""Score one review through ``contract_eval.cli.score``.

The web bench calls this and does not reimplement a metric. Input errors come back
as ``{"error": ...}`` with no traceback; an unexpected failure is left to the caller.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from contract_eval.cli import ScoreInputError, score
from contract_eval.release_certificate import REQUIREMENTS
from contract_eval.scorecard import _decision_note


def score_document(review_text: str, case: str, alias_mode: str = "on") -> dict:
    """Score ``review_text`` against a bundled case. Returns the CLI result, or an error."""
    if alias_mode not in ("on", "off"):
        return {"error": "alias_mode must be 'on' or 'off'."}
    previous = Path.cwd()
    # Leave the temp directory before it is removed. Pyodide cannot delete the
    # working directory, and a normal interpreter should not stay inside it either.
    with tempfile.TemporaryDirectory(prefix="review-bench-") as folder:
        try:
            path = Path(folder) / "review.json"
            path.write_text(review_text, encoding="utf-8")
            os.chdir(folder)
            try:
                result = score(Path("review.json"), case=case, alias_mode=alias_mode)
            except ScoreInputError as exc:
                return {"error": str(exc)}
            return {
                "result": result,
                "note": _decision_note(result),
                "requirements": {item.failure_code: item.description for item in REQUIREMENTS},
            }
        finally:
            os.chdir(previous)
