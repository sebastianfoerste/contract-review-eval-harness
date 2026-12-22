"""The helper the annotator actually runs.

It ships inside the pack, so it is the one piece of this repository that executes on
someone else's machine with no repository around it. If it returns a plausible but
wrong span, the annotation parses, scores, and disagrees with the first annotator for a
reason nobody can see. These tests pin the three answers it is allowed to give.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "annotations" / "pack" / "contracts" / "nda_sample.md"


def _script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _helper():
    return _script("pack_offsets_helper")


def _generator():
    return _script("build_annotation_pack")


@pytest.fixture(scope="module")
def source() -> str:
    return CONTRACT.read_text(encoding="utf-8")


def test_a_unique_quote_round_trips(source: str) -> None:
    start, end = _helper().find(source, "Confidential Information means")
    assert source[start:end] == "Confidential Information means"


def test_a_quote_broken_by_a_line_break_still_resolves_to_raw_offsets(source: str) -> None:
    """Copying out of a rendered view reflows the text; the offsets must not.

    The annotator quotes from a reader, not from the bytes. The span still has to
    address the file as delivered, or it will not resolve on this side.
    """
    index = source.index("\n", 600)
    raw = source[index - 30 : index + 30]
    assert "\n" in raw, "this fixture must span a line break to be worth anything"

    flattened = " ".join(raw.split())
    start, end = _helper().find(source, flattened)

    assert source[start:end] == raw
    assert "\n" in source[start:end]


def test_an_ambiguous_quote_is_refused_rather_than_resolved_to_the_first_hit(
    source: str,
) -> None:
    assert source.count("Confidential Information") > 1
    with pytest.raises(ValueError, match="appears"):
        _helper().find(source, "Confidential Information")


def test_a_second_occurrence_over_a_line_break_makes_a_quote_ambiguous(source: str) -> None:
    """The words stand on one line in clause 2 and over a line break in clause 10."""
    quote = "to any third party"
    assert source.count(quote) == 1
    assert " ".join(source.split()).count(quote) == 2
    with pytest.raises(ValueError, match="appears 2 times"):
        _helper().find(source, quote)


def test_every_answer_is_the_only_place_the_quote_stands() -> None:
    """Over all three contracts: a returned span is the quote, and there is no second one."""
    helper = _helper()
    for case in helper.CASES:
        text = (CONTRACT.parent / f"{case}_sample.md").read_text(encoding="utf-8")
        words = text.split()
        flat = " ".join(words)
        for size in (3, 6):
            for index in range(len(words) - size + 1):
                quote = " ".join(words[index : index + size])
                try:
                    start, end = helper.find(text, quote)
                except ValueError as error:
                    assert "appears" in str(error)
                    assert flat.count(quote) > 1
                else:
                    assert " ".join(text[start:end].split()) == quote
                    assert flat.count(quote) == 1


def test_an_absent_quote_is_refused(source: str) -> None:
    with pytest.raises(ValueError, match="not found"):
        _helper().find(source, "no such words appear in this agreement")


def test_the_helper_is_the_sent_copy_plus_the_recorded_corrections() -> None:
    """The pack carries a copy, and it is frozen as sent. An unrecorded difference is a
    silently different tool: the annotator runs one and the repository tests the other.
    """
    pack = ROOT / "annotations" / "pack"
    sent = (pack / "offsets.py").read_text(encoding="utf-8")
    manifest = json.loads((pack / "MANIFEST.json").read_text(encoding="utf-8"))
    assert hashlib.sha256(sent.encode("utf-8")).hexdigest() == manifest["files"]["offsets.py"]

    corrected = sent
    for as_sent, correction in _generator().OFFSETS_CORRECTIONS:
        assert corrected.count(as_sent) == 1, f"not exactly once in the sent file: {as_sent!r}"
        corrected = corrected.replace(as_sent, correction)
    assert corrected == (ROOT / "scripts" / "pack_offsets_helper.py").read_text(encoding="utf-8"), (
        "scripts/pack_offsets_helper.py differs from the sent offsets.py by more than "
        "OFFSETS_CORRECTIONS; record the change there and in an erratum, never in the sent file"
    )
