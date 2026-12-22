"""Quotations that stop short of an exception or condition are named, and decide nothing."""

import json
from pathlib import Path

import pytest

from contract_eval.api import evaluate_review, load_case
from contract_eval.cli import main, quote_check
from contract_eval.models import Citation, ReviewOutput
from contract_eval.quote_context import QUALIFIERS, omitted_qualifiers, quotation_omissions

SOURCE = (
    "## 1. Use\n\n"
    "Subject to Section 5, the Receiving Party may disclose the information to advisers.\n"
    "The Receiving Party shall keep it secret, provided, however, that it may tell auditors.\n\n"
    "## 2. Term\n\n"
    "The obligations last five years. Notwithstanding the foregoing, trade secrets last longer.\n\n"
    "## 3. Law\n\n"
    "German law applies.\n"
)


def test_a_qualifier_later_in_the_sentence_is_named():
    found = quotation_omissions(SOURCE, "The Receiving Party shall keep it secret")
    assert [(marker, position) for marker, position, _ in found] == [("provided however", "after")]


def test_a_qualifier_that_opens_the_sentence_is_named():
    found = quotation_omissions(SOURCE, "the Receiving Party may disclose the information")
    assert [(marker, position) for marker, position, _ in found] == [("subject to", "before")]


def test_a_quotation_of_the_qualifier_itself_is_not_flagged():
    assert quotation_omissions(SOURCE, "that it may tell auditors") == []


def test_a_qualifier_opening_the_next_sentence_is_named():
    found = quotation_omissions(SOURCE, "The obligations last five years")
    assert [(marker, position) for marker, position, _ in found] == [("notwithstanding", "next")]


def test_a_paragraph_break_ends_the_search():
    assert quotation_omissions(SOURCE, "German law applies") == []


def test_an_override_earlier_in_the_sentence_is_named():
    found = quotation_omissions(SOURCE, "trade secrets last longer")
    assert [(marker, position) for marker, position, _ in found] == [("notwithstanding", "before")]


def test_ungrounded_and_short_quotes_are_left_to_the_release_policy():
    assert quotation_omissions(SOURCE, "a sentence that is not in the contract") == []
    assert quotation_omissions(SOURCE, "keep it") == []


def test_markers_inside_the_quotation_are_not_omissions():
    assert quotation_omissions(SOURCE, "keep it secret, provided, however, that it may tell auditors") == []


def test_every_marker_has_a_kind():
    assert {kind for _, kind in QUALIFIERS} == {"condition", "exception", "override"}


def test_the_nda_permitted_disclosure_quote_that_hides_the_consent_condition():
    case = load_case("nda")
    quote = (
        "The Receiving Party may disclose Confidential Information where disclosure is required by law, "
        "court order, or a competent regulatory authority"
    )
    items = omitted_qualifiers(case.source_text, [Citation(quote=quote, clause_type="permitted_disclosure")])
    assert len(items) == 1
    item = items[0].to_dict()
    assert (item["marker"], item["kind"], item["position"]) == ("provided that", "condition", "after")
    assert "prior written consent" in item["excerpt"]


@pytest.mark.parametrize("case", ["nda", "saas", "dpa"])
def test_the_diagnostic_never_changes_a_decision(case):
    loaded = load_case(case)
    expected = loaded.expected
    review = ReviewOutput.model_validate({
        "clauses": [{"clause_type": c, "text": c} for c in expected.clause_types],
        "risk_flags": [
            {"clause_type": c, "severity": s, "rationale": "x"} for c, s in expected.risk_flags.items()
        ],
        "citations": [{"quote": a, "clause_type": c} for c, a in expected.clause_anchors.items()],
    })
    # The answer-key anchors are locators, so some stop before a qualifier; the review stays eligible.
    assert omitted_qualifiers(loaded.source_text, review.citations)
    assert evaluate_review(review, loaded).verdict == "PILOT_ELIGIBLE"


def test_the_cli_lists_omissions_and_exits_zero(tmp_path, capsys):
    review = tmp_path / "review.json"
    review.write_text(json.dumps({
        "clauses": [], "risk_flags": [],
        "citations": [{"quote": "renews automatically for successive twelve (12) month terms", "clause_type": "auto_renewal"}],
    }))
    main(["quote-check", str(review), "--case", "saas"])
    out = capsys.readouterr().out
    assert "| 1 | auto_renewal | unless | after |" in out
    main(["quote-check", str(review), "--case", "saas", "--format", "json"])
    assert json.loads(capsys.readouterr().out)[0]["marker"] == "unless"
    assert quote_check(Path(review), case="saas")[0]["clause_type"] == "auto_renewal"


def test_the_cli_reports_a_clean_review(tmp_path, capsys):
    review = tmp_path / "review.json"
    review.write_text(json.dumps({"clauses": [], "risk_flags": [], "citations": []}))
    main(["quote-check", str(review), "--case", "nda"])
    assert "No grounded quotation stops short" in capsys.readouterr().out
