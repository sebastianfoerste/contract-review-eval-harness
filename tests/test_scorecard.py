"""The severity direction rows: which way a review's severities differ from the gold set."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from contract_eval import evaluate_review, load_case
from contract_eval.cases import ALL_CASES
from contract_eval.cli import main, render_multi
from contract_eval.release_certificate import DIAGNOSTIC_METRICS, REQUIREMENTS
from contract_eval.scorecard import render_score, severity_direction

ROOT = Path(__file__).resolve().parents[1]
UNDER = "Severity under-calls"
OVER = "Severity over-calls"


def _review(risk_flags: dict[str, str]) -> dict:
    return {
        "clauses": [],
        "risk_flags": [
            {"clause_type": clause, "severity": severity, "rationale": "x"}
            for clause, severity in risk_flags.items()
        ],
        "citations": [],
    }


def _rows(markdown: str) -> dict[str, str]:
    return dict(re.findall(r"^\| ([^|]+) \| ([^|]+) \| [^|]+ \|$", markdown, flags=re.MULTILINE))


@pytest.mark.parametrize(
    ("pair", "expected"),
    [
        ("low->low", (0, 0)),
        ("medium->medium", (0, 0)),
        ("high->high", (0, 0)),
        ("medium->low", (1, 0)),
        ("high->medium", (1, 0)),
        ("high->low", (1, 0)),
        ("low->medium", (0, 1)),
        ("medium->high", (0, 1)),
        ("low->high", (0, 1)),
    ],
)
def test_every_severity_pair_has_one_direction(pair, expected):
    assert severity_direction({pair: 1}) == expected


def test_the_counts_are_unweighted_sums():
    # Two steps down count as much as one: `high->low` is one under-call.
    confusion = {"high->low": 2, "high->medium": 1, "low->high": 1, "medium->medium": 4}
    assert severity_direction(confusion) == (3, 1)


def test_no_jointly_identified_risk_gives_no_direction():
    assert severity_direction({}) == (0, 0)


def test_an_unknown_severity_is_an_error_and_never_a_silent_zero():
    with pytest.raises(KeyError):
        severity_direction({"critical->low": 1})


@pytest.mark.parametrize("case", ALL_CASES)
def test_direction_and_severity_accuracy_describe_the_same_risks(case):
    scores = evaluate_review(ROOT / "fixtures" / f"{case}_stub.json", case).scores
    under, over = severity_direction(scores["risk_severity_confusion"])
    joint = sum(scores["risk_severity_confusion"].values())
    assert under + over == round(joint * (1 - scores["risk_severity_accuracy"]))


@pytest.mark.parametrize(
    ("change", "under", "over"),
    [
        ({"term": "low"}, "1", "0"),
        ({"definition": "high"}, "0", "1"),
        ({}, "0", "0"),
    ],
    ids=["under-call", "over-call", "equal severity"],
)
def test_score_prints_the_direction_of_a_severity_mismatch(change, under, over):
    gold = load_case("nda").expected.risk_flags
    assert (gold["term"], gold["definition"]) == ("high", "medium")
    rows = _rows(render_score(evaluate_review(_review({**gold, **change}), "nda").to_dict()))
    assert (rows[UNDER], rows[OVER]) == (under, over)


def test_a_review_that_shares_no_risk_with_the_gold_set_prints_two_zeros():
    result = evaluate_review(_review({"governing_law": "high"}), "nda").to_dict()
    assert result["scores"]["risk_severity_confusion"] == {}
    rows = _rows(render_score(result))
    assert (rows[UNDER], rows[OVER]) == ("0", "0")


def test_the_multi_case_scorecard_prints_each_case_its_own_counts():
    gold = load_case("nda").expected.risk_flags
    under = evaluate_review(_review({**gold, "term": "low"}), "nda").scores
    over = evaluate_review(_review({**gold, "definition": "high"}), "nda").scores
    first, second = render_multi({"a": under, "b": over}).split("## Case: b")
    assert (_rows(first)[UNDER], _rows(first)[OVER]) == ("1", "0")
    assert (_rows(second)[UNDER], _rows(second)[OVER]) == ("0", "1")


def test_the_rows_sit_directly_below_severity_accuracy():
    result = evaluate_review(ROOT / "fixtures" / "nda_stub.json", "nda")
    for markdown in (render_score(result.to_dict()), render_multi({"nda": result.scores})):
        labels = list(_rows(markdown))
        start = labels.index("Severity accuracy")
        assert labels[start + 1 : start + 3] == [UNDER, OVER]


def test_the_direction_is_printed_and_stays_out_of_the_scores_and_the_policy():
    scores = evaluate_review(ROOT / "fixtures" / "nda_stub.json", "nda").scores
    published = {*scores, *DIAGNOSTIC_METRICS, *(r.metric for r in REQUIREMENTS)}
    assert not [name for name in published if "under_call" in name or "over_call" in name]


def test_the_committed_scorecard_is_what_evaluate_writes(tmp_path):
    main(["evaluate", "--case", "nda", "--out", str(tmp_path)])
    assert (tmp_path / "scorecard.md").read_bytes() == (ROOT / "examples" / "scorecard.md").read_bytes()


@pytest.mark.parametrize("copy", ["docs/certificate-and-robustness.md", "examples/sample-output.md"])
def test_a_documented_copy_of_the_nda_table_matches_the_committed_scorecard(copy):
    def table(path: str) -> str:
        text = (ROOT / path).read_text(encoding="utf-8")
        found = re.search(r"^\| Dimension \| Score \| Notes \|\n(?:\|.*\n)+", text, flags=re.MULTILINE)
        assert found, path
        return found.group(0)

    assert table(copy) == table("examples/scorecard.md")
