"""Redline scoring: risk closed, edit footprint, terms, obligation words, collateral edits."""

import json
from pathlib import Path

import pytest

from contract_eval.api import load_case
from contract_eval.cli import main, redline_exit_code
from contract_eval.redline import (
    DEFAULT_SLACK,
    GoldRedline,
    GoldRedlines,
    RedlineEdit,
    RedlineReview,
    clause_texts,
    defined_terms,
    load_gold_redlines,
    render_redline,
    score_redlines,
    token_diff,
)

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = """# Toy agreement (SYNTHETIC)

This Agreement ("Agreement") is between Alpha GmbH ("Supplier") and Beta Ltd ("Customer").

## 1. Fees

The Customer shall pay all fees within ninety (90) days of invoice.

## 2. Liability

The Supplier's liability is unlimited, as set out in Section 1.

## 3. Law

This Agreement is governed by German law.
"""
ANCHORS = {"fees": "pay all fees", "liability": "liability is unlimited", "law": "governed by German law"}
GOLD = GoldRedlines(
    case="toy",
    status="draft",
    clauses={
        "fees": GoldRedline(
            gold="The Customer shall pay all fees within thirty (30) days of invoice.",
            must_include=["thirty (30) days"],
            must_remove=["ninety"],
        ),
        "liability": GoldRedline(
            gold="The Supplier's liability is capped at the fees paid, as set out in Section 1.",
            must_include=["capped|limited"],
            must_remove=["unlimited"],
        ),
    },
)


def _score(edits: dict[str, str], gold: GoldRedlines = GOLD) -> dict:
    review = RedlineReview(redlines=[RedlineEdit(clause_type=k, revised=v) for k, v in edits.items()])
    return score_redlines(CONTRACT, ANCHORS, gold, review)


def _gold_edits(gold: GoldRedlines = GOLD) -> dict[str, str]:
    return {name: spec.gold for name, spec in gold.clauses.items()}


def test_the_gold_redlines_score_surgical():
    result = _score(_gold_edits())
    assert result["decision"] == "SURGICAL"
    assert result["issues"] == []
    assert result["summary"]["risks_closed"] == 2
    assert result["summary"]["blast_radius"] == 0.0
    for clause in result["clauses"]:
        assert clause["diff_ratio"] == clause["gold_diff_ratio"]


def test_clause_texts_are_section_bodies_with_wraps_collapsed():
    texts = clause_texts(CONTRACT, ANCHORS)
    assert texts["fees"] == "The Customer shall pay all fees within ninety (90) days of invoice."
    assert set(texts) == set(ANCHORS)


def test_defined_terms_come_from_parenthesised_and_means_definitions():
    source = 'X ("Agreement") and Y ("Disclosing Party").\n\nConfidential Information means all data.'
    assert defined_terms(source) == ["Confidential Information", "Disclosing Party", "Agreement"]


def test_token_diff_counts_inserted_and_deleted_tokens():
    diff = token_diff("pay within ninety (90) days", "pay within thirty (30) days")
    assert (diff.inserted, diff.deleted, diff.original_tokens) == (2, 2, 7)
    assert diff.ratio == pytest.approx(4 / 7)


def test_a_missing_redline_leaves_the_risk_open():
    edits = _gold_edits()
    del edits["liability"]
    result = _score(edits)
    assert result["decision"] == "RISK_OPEN"
    liability = next(c for c in result["clauses"] if c["clause_type"] == "liability")
    assert liability["issues"] == ["redline_missing"]


def test_a_required_phrase_missing_or_a_phrase_left_in_keeps_the_risk_open():
    result = _score({**_gold_edits(), "fees": "The Customer shall pay all fees within ninety (90) days of a valid invoice."})
    fees = next(c for c in result["clauses"] if c["clause_type"] == "fees")
    assert "risk_not_closed" in fees["issues"]
    assert fees["missing_phrases"] == ["thirty (30) days"]
    assert fees["remaining_phrases"] == ["ninety"]
    assert result["decision"] == "RISK_OPEN"


def test_alternatives_accept_either_phrase():
    result = _score({**_gold_edits(), "liability": "The Supplier's liability is limited to the fees paid, as set out in Section 1."})
    assert result["decision"] == "SURGICAL"


def test_a_rewrite_beyond_the_gold_footprint_needs_editing():
    heavy = (
        "Without prejudice to any other provision, the Customer shall pay each and every amount properly "
        "invoiced hereunder within thirty (30) days of the date of receipt of a valid invoice."
    )
    result = _score({**_gold_edits(), "fees": heavy})
    fees = next(c for c in result["clauses"] if c["clause_type"] == "fees")
    assert "footprint_exceeded" in fees["issues"]
    assert fees["diff_ratio"] > fees["footprint_limit"] == round(fees["gold_diff_ratio"] + DEFAULT_SLACK, 4)
    assert result["decision"] == "NEEDS_EDIT"


def test_an_explicit_limit_overrides_the_slack():
    gold = GOLD.model_copy(deep=True)
    gold.clauses["fees"].max_diff_ratio = 0.05
    result = _score(_gold_edits(gold), gold)
    fees = next(c for c in result["clauses"] if c["clause_type"] == "fees")
    assert fees["footprint_limit"] == 0.05
    assert "footprint_exceeded" in fees["issues"]


def test_edits_to_unchanged_clauses_are_collateral_and_set_the_blast_radius():
    result = _score({**_gold_edits(), "law": "This Agreement is governed exclusively by German law."})
    law = next(c for c in result["clauses"] if c["clause_type"] == "law")
    assert law["status"] == "collateral" and law["issues"] == ["collateral_edit"]
    s = result["summary"]
    assert s["collateral_tokens"] == law["edited_tokens"] == 1
    assert s["blast_radius"] == round(1 / s["edited_tokens"], 4)
    assert result["decision"] == "NEEDS_EDIT"


def test_an_unchanged_copy_of_another_clause_is_not_collateral():
    result = _score({**_gold_edits(), "law": "This Agreement is governed by German law."})
    assert result["decision"] == "SURGICAL"


def test_a_lost_cross_reference_or_defined_term_is_named():
    result = _score({**_gold_edits(), "liability": "Liability of the seller is capped at the fees paid."})
    liability = next(c for c in result["clauses"] if c["clause_type"] == "liability")
    assert liability["lost_cross_references"] == ["Section 1"]
    assert liability["lost_terms"] == ["Supplier"]
    assert {"cross_reference_lost", "defined_term_lost"} <= set(liability["issues"])


def test_obligation_words_beyond_the_gold_redline_are_flagged():
    result = _score({**_gold_edits(), "fees": "The Customer shall pay all fees within thirty (30) days of invoice and must keep records."})
    fees = next(c for c in result["clauses"] if c["clause_type"] == "fees")
    assert fees["unrequested_obligation_words"] == ["must"]


def test_a_fallback_clause_is_scored_by_fidelity_to_the_approved_text():
    gold = GOLD.model_copy(deep=True)
    gold.clauses["liability"].mode = "fallback"
    close = _score(_gold_edits(gold), gold)
    assert close["decision"] == "SURGICAL"
    drifted = _score({**_gold_edits(gold), "liability": "Each party's liability is capped at the fees paid."}, gold)
    liability = next(c for c in drifted["clauses"] if c["clause_type"] == "liability")
    assert "fallback_drift" in liability["issues"] and liability["footprint_limit"] is None


def test_unknown_and_duplicate_clauses_are_reported():
    review = RedlineReview(redlines=[
        *[RedlineEdit(clause_type=k, revised=v) for k, v in _gold_edits().items()],
        RedlineEdit(clause_type="fees", revised="Anything."),
        RedlineEdit(clause_type="warranty", revised="New clause."),
    ])
    result = score_redlines(CONTRACT, ANCHORS, GOLD, review)
    assert "duplicate_redline" in result["issues"] and "unknown_clause" in result["issues"]
    assert result["summary"]["duplicate_redlines"] == ["fees"]


def test_gold_redlines_must_name_clauses_the_contract_locates():
    gold = GoldRedlines(case="toy", status="draft", clauses={"warranty": GoldRedline(gold="x")})
    with pytest.raises(ValueError, match="warranty"):
        score_redlines(CONTRACT, ANCHORS, gold, RedlineReview(redlines=[]))


def test_the_result_is_deterministic_and_hashed():
    first, second = _score(_gold_edits()), _score(_gold_edits())
    assert first == second
    assert len(first["result_sha256"]) == 64


def test_the_bundled_nda_gold_redlines_are_reviewed_and_cover_the_answer_set_risks():
    gold = load_gold_redlines("nda")
    case = load_case("nda")
    assert gold.status == "reviewed" and gold.case == "nda"
    assert set(gold.clauses) == set(case.expected.risk_flags)
    originals = clause_texts(case.source_text, case.expected.clause_anchors)
    for name, spec in gold.clauses.items():
        assert spec.rationale
        for phrase in spec.must_remove:
            assert phrase.lower() in originals[name].lower(), (name, phrase)


def _score_nda(edits: dict[str, str]) -> dict:
    case, gold = load_case("nda"), load_gold_redlines("nda")
    review = {"redlines": [{"clause_type": k, "revised": v} for k, v in {**_gold_edits(gold), **edits}.items()]}
    return score_redlines(case.source_text, case.expected.clause_anchors, gold, RedlineReview.model_validate(review))


@pytest.mark.parametrize("relief", ["a protective order", "protective relief"])
def test_the_compelled_disclosure_redline_accepts_either_term_for_the_relief(relief):
    """"Protective order" is US usage; a review under German law need not use it."""
    text = load_gold_redlines("nda").clauses["permitted_disclosure"].gold
    assert text.endswith("in seeking protective relief.")
    assert _score_nda({"permitted_disclosure": text.replace("protective relief", relief)})["decision"] == "SURGICAL"


def test_a_residuals_clause_that_only_bars_use_for_third_parties_drifts():
    """It would leave the Receiving Party free to use what its personnel remember."""
    result = _score_nda({
        "residual_knowledge": "Information retained in the unaided memory of the Receiving Party's personnel "
        "remains Confidential Information and may not be used for the benefit of any third party."
    })
    assert result["decision"] == "NEEDS_EDIT"


@pytest.mark.parametrize(("example", "decision"), [("heavy", "NEEDS_EDIT"), ("risk_open", "RISK_OPEN")])
def test_the_bundled_examples_reach_their_decisions(example, decision):
    case = load_case("nda")
    review = RedlineReview.model_validate_json((ROOT / "redlines" / "examples" / f"nda_{example}.json").read_text())
    result = score_redlines(case.source_text, case.expected.clause_anchors, load_gold_redlines("nda"), review)
    assert result["decision"] == decision


def test_the_scorecard_marks_draft_gold_redlines():
    markdown = render_redline(_score(_gold_edits()))
    assert "Draft gold redlines" in markdown
    assert "**Decision: SURGICAL.**" in markdown
    reviewed = GOLD.model_copy(update={"status": "reviewed"})
    assert "Draft gold redlines" not in render_redline(_score(_gold_edits(), reviewed))


def test_the_cli_scores_redlines_and_exits_by_decision(tmp_path, capsys):
    path = ROOT / "redlines" / "examples" / "nda_heavy.json"
    main(["redline", str(path), "--case", "nda", "--out", str(tmp_path)])
    assert "Decision: NEEDS_EDIT" in capsys.readouterr().out
    assert json.loads((tmp_path / "redline-nda.json").read_text())["decision"] == "NEEDS_EDIT"
    with pytest.raises(SystemExit) as stop:
        main(["redline", str(path), "--case", "nda", "--fail-on", "needs-edit"])
    assert stop.value.code == 1
    with pytest.raises(SystemExit) as stop:
        main(["redline", str(ROOT / "redlines" / "examples" / "nda_risk_open.json"), "--case", "nda"])
    assert stop.value.code == 1


def test_the_cli_names_a_case_without_gold_redlines(tmp_path, capsys):
    review = tmp_path / "r.json"
    review.write_text('{"redlines": []}')
    with pytest.raises(SystemExit) as stop:
        main(["redline", str(review), "--case", "saas"])
    assert stop.value.code == 2
    assert "no gold redlines for case 'saas'" in capsys.readouterr().err


def test_redline_exit_codes():
    assert redline_exit_code("SURGICAL") == 0
    assert redline_exit_code("NEEDS_EDIT") == 0
    assert redline_exit_code("RISK_OPEN") == 1
    assert redline_exit_code("NEEDS_EDIT", "needs-edit") == 1
