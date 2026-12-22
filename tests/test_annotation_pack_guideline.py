"""The generator's annotator guideline is the sent pack's guideline plus its recorded corrections.

The same record as `test_annotation_pack_ledger.py` keeps for the ledger. The pack sent to
Annotator B on 2026-09-06 is frozen, and the guideline inside
`scripts/build_annotation_pack.py` is the corrected text. `GUIDELINE_CORRECTIONS` holds
the difference, so an edit to the generator cannot pass unrecorded and a correction owed
to the annotator cannot get lost.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "annotations" / "pack"
SENT_GUIDELINE = PACK / "ANNOTATOR_GUIDELINE.md"


def _generator() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "build_annotation_pack", ROOT / "scripts" / "build_annotation_pack.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_sent_guideline_is_the_file_the_manifest_froze() -> None:
    manifest = json.loads((PACK / "MANIFEST.json").read_text(encoding="utf-8"))
    recorded = manifest["files"]["ANNOTATOR_GUIDELINE.md"]
    assert hashlib.sha256(SENT_GUIDELINE.read_bytes()).hexdigest() == recorded


def test_the_generator_writes_the_sent_guideline_plus_the_corrections() -> None:
    generator = _generator()
    corrected = SENT_GUIDELINE.read_text(encoding="utf-8")
    for as_sent, correction in generator.GUIDELINE_CORRECTIONS:
        assert corrected.count(as_sent) == 1, f"not exactly once in the sent file: {as_sent!r}"
        corrected = corrected.replace(as_sent, correction)
    assert generator._annotator_guideline() == corrected, (
        "scripts/build_annotation_pack.py's guideline differs from the sent one by more than "
        "GUIDELINE_CORRECTIONS; record the change there and in an erratum, never in the sent file"
    )


def test_every_guideline_judges_a_lost_right_for_the_client() -> None:
    """The owner decided on 2026-12-22 for the client, whose side every answer set takes."""
    maintainer = (ROOT / "docs" / "ANNOTATION_GUIDELINE.md").read_text(encoding="utf-8")
    explainer = (ROOT / "docs" / "legal-engineering-explainer.md").read_text(encoding="utf-8")
    for text in (maintainer, explainer, _generator()._annotator_guideline()):
        assert "removes a right the client cannot practically recover" in " ".join(text.split())
