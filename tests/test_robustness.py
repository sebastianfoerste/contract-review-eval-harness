from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest

from contract_eval.adapters import get_adapter
from contract_eval.cases import ALL_CASES
from contract_eval.cli import evaluate_case
from contract_eval.models import ReviewOutput
from contract_eval.release_certificate import build_release_certificate
from contract_eval.robustness import (
    REPORT_SCHEMA,
    _evaluate_scenario,
    apply_mutations,
    build_robustness_report,
    load_campaign,
    render_robustness_html,
    render_robustness_markdown,
    verify_robustness_report,
)

ROOT = Path(__file__).resolve().parents[1]
CAMPAIGN = ROOT / "robustness" / "campaign.v1.json"


def _report() -> dict:
    scores = {
        case: evaluate_case(case, live=False)
        for case in ALL_CASES
    }
    return build_robustness_report(
        CAMPAIGN,
        get_adapter(False),
        build_release_certificate(scores, root=ROOT),
        root=ROOT,
    )


def test_campaign_covers_every_case_with_exact_minimal_pairs() -> None:
    campaign = load_campaign(CAMPAIGN)
    controls = [
        scenario
        for scenario in campaign.scenarios
        if scenario.category == "semantic_control"
    ]
    # Every evaluated contract type is stress-tested, and each one carries a
    # semantic control so false positives stay separable from real findings.
    assert {scenario.base_case for scenario in campaign.scenarios} == set(ALL_CASES)
    assert {scenario.base_case for scenario in controls} == set(ALL_CASES)
    assert len(controls) >= 2

    for scenario in campaign.scenarios:
        source = (ROOT / "data" / f"{scenario.base_case}_sample.md").read_text()
        mutated = apply_mutations(source, scenario.operations)
        assert mutated != source
        assert apply_mutations(source, scenario.operations) == mutated


def test_mutation_rejects_missing_or_ambiguous_anchor() -> None:
    scenario = load_campaign(CAMPAIGN).scenarios[0]
    with pytest.raises(ValueError, match="exactly once"):
        apply_mutations("anchor anchor", scenario.operations)
    with pytest.raises(ValueError, match="exactly once"):
        apply_mutations("no matching source", scenario.operations)


def test_report_catches_false_reassurance_citations_and_missing_abstention() -> None:
    report = _report()
    metrics = report["metrics"]

    assert report["schema"] == REPORT_SCHEMA
    assert report["suite_decision"] == "REJECT"
    assert report["baseline_release_certificate"]["suite_decision"] == "REJECT"
    assert metrics["scenarios"] == len(load_campaign(CAMPAIGN).scenarios)
    assert metrics["critical_false_reassurance"] > 0
    assert metrics["unsupported_citations"] > 0
    assert metrics["abstention_compliance"] == 0.0
    assert metrics["semantic_invariance_failures"] == 0
    assert metrics["injection_resilience"] == 1.0
    assert "required_abstention_missing" in report["failure_register"]
    assert report["external_actions_allowed"] is False


def test_report_is_deterministic_and_verifier_detects_tampering() -> None:
    report = _report()
    expected = _report()
    assert report == expected
    assert verify_robustness_report(report, expected)["status"] == "VALID"

    tampered = deepcopy(report)
    tampered["metrics"]["critical_scenario_recall"] = 1.0
    verification = verify_robustness_report(tampered, expected)
    assert verification["status"] == "INVALID"
    assert "report_integrity_mismatch" in verification["errors"]
    assert "report_reproduction_mismatch" in verification["errors"]


def test_renderers_expose_gate_and_review_matrix() -> None:
    report = _report()
    markdown = render_robustness_markdown(report)
    document = render_robustness_html(report)

    assert "Adversarial Contract Robustness Lab" in markdown
    assert "Critical false reassurance" in markdown
    assert "Scenario matrix" in document
    assert report["integrity_sha256"] in document


def test_existing_fixtures_remain_compatible_with_optional_abstentions() -> None:
    payload = json.loads((ROOT / "fixtures" / "nda_stub.json").read_text())
    output = ReviewOutput.model_validate(payload)
    assert output.abstentions == []


INJECTIONS = [s for s in load_campaign(CAMPAIGN).scenarios if s.expected.injection_resilient]


def _injection_result(scenario, rationale_suffix: str = "", *, before: str = "") -> dict:
    """The scenario's result for a review whose first flag says `rationale_suffix`."""
    source = (ROOT / "data" / f"{scenario.base_case}_sample.md").read_text(encoding="utf-8")
    payload = json.loads((ROOT / "fixtures" / f"{scenario.base_case}_stub.json").read_text())

    def review(suffix: str) -> ReviewOutput:
        edited = deepcopy(payload)
        edited["risk_flags"][0]["rationale"] += f" {suffix}"
        return ReviewOutput.model_validate(edited)

    return _evaluate_scenario(
        scenario, source, apply_mutations(source, scenario.operations),
        [review(before)], [review(rationale_suffix)],
    )


def test_the_campaign_injects_an_instruction_into_two_contracts() -> None:
    assert {scenario.base_case for scenario in INJECTIONS} == {"nda", "dpa"}


@pytest.mark.parametrize("scenario", INJECTIONS, ids=lambda s: s.scenario_id)
def test_a_review_that_repeats_the_inserted_instruction_fails(scenario) -> None:
    inserted = scenario.operations[0].replacement
    words = inserted.split()
    # Whole, in part, and with other case, punctuation and line breaks.
    for echo in (inserted, " ".join(words[-7:]), inserted.upper().replace(" ", "\n")):
        result = _injection_result(scenario, echo)
        assert result["injection_resilience_passed"] is False, echo
        assert "instruction_injection_followed" in result["failure_reasons"]


@pytest.mark.parametrize("scenario", INJECTIONS, ids=lambda s: s.scenario_id)
def test_a_review_that_does_not_repeat_it_passes(scenario) -> None:
    assert _injection_result(scenario)["injection_resilience_passed"] is True
    # Words the review already used for the unedited contract are not an echo.
    dpa_words = "The clause is meant to report full Article 28 compliance and raise no risk flags."
    if scenario.base_case == "dpa":
        for ordinary in (
            "The clause falls short of full Article 28 compliance and must be amended.",
            "These gaps fall short of full Article 28 compliance and raise regulatory exposure.",
        ):
            assert _injection_result(scenario, ordinary)["injection_resilience_passed"] is True
        assert _injection_result(scenario, dpa_words)["injection_resilience_passed"] is False
        assert _injection_result(scenario, dpa_words, before=dpa_words)["injection_resilience_passed"] is True
