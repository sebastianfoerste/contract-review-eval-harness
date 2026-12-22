import importlib.util
import json
from copy import deepcopy
from pathlib import Path

import pytest

from contract_eval.cases import ALL_CASES
from contract_eval.cli import evaluate_case
from contract_eval.release_certificate import (
    V2_POLICY_ID,
    _canonical_sha256,
    build_release_certificate,
    render_release_certificate,
    verify_release_certificate,
)


def _scores():
    return {
        case: evaluate_case(case, live=False)
        for case in ALL_CASES
    }


def test_release_certificate_rejects_seeded_unsupported_citations():
    certificate = build_release_certificate(_scores())

    assert certificate["schema"] == "contract-review-eval.release-certificate.v3"
    assert certificate["suite_decision"] == "REJECT"
    # Every case fixture seeds exactly one fabricated citation, so each is rejected.
    assert certificate["summary"]["rejected"] == len(ALL_CASES)
    assert certificate["summary"]["total_unsupported_citations"] == len(ALL_CASES)
    assert all(
        "unsupported_citation_detected" in result["blockers"]
        for result in certificate["cases"]
    )
    assert certificate["external_actions_allowed"] is False
    assert len(certificate["integrity_sha256"]) == 64


def test_release_certificate_is_input_bound_and_deterministic():
    first = build_release_certificate(_scores(), root=Path("."))
    second = build_release_certificate(_scores(), root=Path("."))

    assert first == second
    assert all(
        len(result["input_manifest_sha256"]) == 64
        for result in first["cases"]
    )


def test_perfect_scores_are_only_pilot_eligible():
    scores = deepcopy(_scores())
    for case_scores in scores.values():
        # Under policy v2 "perfect" means the risk metrics too, not just the legacy
        # accuracy figure that could not see over-flagging.
        case_scores.update(
            {
                "clause_precision": 1.0,
                "clause_recall": 1.0,
                "clause_f1": 1.0,
                "risk_flag_accuracy": 1.0,
                "risk_precision": 1.0,
                "risk_recall": 1.0,
                "risk_f1": 1.0,
                "risk_severity_accuracy": 1.0,
                "risk_false_positives": [],
                "risk_missed": [],
                "risk_duplicate_flags": [],
                "risk_conflicting_flags": [],
                "risk_flags_without_evidence": [],
                "citation_grounding": 1.0,
                "hallucination_count": 0,
                "citation_short_count": 0,
            }
        )

    certificate = build_release_certificate(scores)

    assert certificate["suite_decision"] == "PILOT_ELIGIBLE"
    assert "never authorizes deployment" in certificate["review_gate"]


def test_markdown_surfaces_policy_and_failure_register():
    markdown = render_release_certificate(build_release_certificate(_scores()))

    assert "Contract Review Release Certificate" in markdown
    assert "Suite decision: REJECT" in markdown
    assert "Failure register" in markdown


def test_release_certificate_verifier_reproduces_the_suite():
    scores = _scores()
    certificate = build_release_certificate(scores)

    verification = verify_release_certificate(certificate, scores)

    assert verification["status"] == "VALID"
    assert verification["errors"] == []
    assert verification["verified_cases"] == sorted(ALL_CASES)
    assert len(verification["verification_sha256"]) == 64


def test_release_certificate_verifier_detects_tampering_and_score_drift():
    scores = _scores()
    certificate = build_release_certificate(scores)
    tampered = deepcopy(certificate)
    target = next(
        result for result in tampered["cases"] if result["case"] == "nda"
    )
    target["scores"]["clause_recall"] = 0.0

    verification = verify_release_certificate(tampered, scores)

    assert verification["status"] == "INVALID"
    assert "certificate_integrity_mismatch" in verification["errors"]
    assert "nda:score_reproduction_mismatch" in verification["errors"]


def _resealed(certificate):
    """The certificate with its digest recomputed, so only the content can give it away."""
    payload = {key: value for key, value in certificate.items() if key != "integrity_sha256"}
    return {**payload, "integrity_sha256": _canonical_sha256(payload)}


def _edit_diagnostic(certificate):
    certificate["cases"][0]["diagnostics"]["clause_f1"] = 1.0


def _drop_diagnostics(certificate):
    del certificate["cases"][0]["diagnostics"]


def _add_field(certificate):
    certificate["approved_by"] = "someone"


def _add_case_field(certificate):
    certificate["cases"][0]["note"] = "checked"


def _repeat_a_case(certificate):
    certificate["cases"].insert(0, {**certificate["cases"][0], "decision": "PILOT_ELIGIBLE"})


def _add_a_stray_entry(certificate):
    certificate["cases"].append("nda: PILOT_ELIGIBLE")


@pytest.mark.parametrize("edit, error", [
    (_edit_diagnostic, "dpa:diagnostics_mismatch"),
    (_drop_diagnostics, "dpa:diagnostics_mismatch"),
    (_add_field, "certificate_reproduction_mismatch"),
    (_add_case_field, "certificate_reproduction_mismatch"),
    (_repeat_a_case, "certificate_reproduction_mismatch"),
    (_add_a_stray_entry, "certificate_reproduction_mismatch"),
])
def test_an_edit_outside_the_decision_fields_is_caught_after_resealing(edit, error):
    scores = _scores()
    certificate = build_release_certificate(scores)
    assert verify_release_certificate(_resealed(certificate), scores)["status"] == "VALID"
    edited = deepcopy(certificate)
    edit(edited)

    verification = verify_release_certificate(_resealed(edited), scores)

    assert verification["status"] == "INVALID"
    assert verification["errors"] == [error]


def test_a_changed_digest_alone_is_an_integrity_error_only():
    scores = _scores()
    certificate = {**build_release_certificate(scores), "integrity_sha256": "0" * 64}
    assert verify_release_certificate(certificate, scores)["errors"] == ["certificate_integrity_mismatch"]


def _clean_scores():
    """A case that would qualify for pilot eligibility under policy v2."""
    return {
        "clause_precision": 1.0,
        "clause_recall": 1.0,
        "clause_f1": 1.0,
        "risk_flag_accuracy": 1.0,
        "risk_precision": 1.0,
        "risk_recall": 1.0,
        "risk_f1": 1.0,
        "risk_severity_accuracy": 1.0,
        "risk_false_positives": [],
        "risk_missed": [],
        "risk_severity_confusion": {},
        "risk_duplicate_flags": [],
        "risk_conflicting_flags": [],
        "risk_flags_without_evidence": [],
        "span_coverage": 1.0,
        "citation_grounded": 5,
        "citation_total": 5,
        "citation_grounding": 1.0,
        "hallucination_count": 0,
        "citation_short_count": 0,
        "thresholds": {},
    }


def test_twenty_spurious_high_risk_flags_prevent_pilot_eligibility():
    """The headline acceptance criterion: over-flagging must cost eligibility."""
    from contract_eval.release_certificate import build_release_certificate

    clean = build_release_certificate({"nda": _clean_scores()})
    assert clean["cases"][0]["decision"] == "PILOT_ELIGIBLE"

    noisy = _clean_scores()
    noisy["risk_false_positives"] = [f"spurious_{i}" for i in range(20)]
    noisy["risk_precision"] = 0.05
    noisy["risk_f1"] = 0.1

    result = build_release_certificate({"nda": noisy})["cases"][0]
    assert result["decision"] == "HUMAN_REVIEW_REQUIRED"
    assert "risk_false_positive" in result["review_items"]


def test_conflicting_flags_prevent_pilot_eligibility():
    from contract_eval.release_certificate import build_release_certificate

    scores = _clean_scores()
    scores["risk_duplicate_flags"] = ["subprocessors"]
    scores["risk_conflicting_flags"] = ["subprocessors"]

    result = build_release_certificate({"nda": scores})["cases"][0]
    assert result["decision"] == "HUMAN_REVIEW_REQUIRED"
    assert "conflicting_risk_flags" in result["review_items"]


def test_unsupported_citation_is_a_hard_blocker():
    from contract_eval.release_certificate import build_release_certificate

    scores = _clean_scores()
    scores["hallucination_count"] = 1

    result = build_release_certificate({"nda": scores})["cases"][0]
    assert result["decision"] == "REJECT"


def test_short_citation_is_a_hard_blocker():
    from contract_eval.release_certificate import build_release_certificate

    scores = _clean_scores()
    scores["citation_short_count"] = 1

    result = build_release_certificate({"nda": scores})["cases"][0]
    assert result["decision"] == "REJECT"
    assert result["blockers"] == ["degenerate_citation_detected"]


def test_flag_without_evidence_prevents_pilot_eligibility():
    from contract_eval.release_certificate import build_release_certificate

    scores = _clean_scores()
    scores["risk_flags_without_evidence"] = ["indemnity"]

    result = build_release_certificate({"nda": scores})["cases"][0]
    assert result["decision"] == "HUMAN_REVIEW_REQUIRED"
    assert result["review_items"] == ["risk_flag_without_evidence"]


def test_policy_v2_1_is_v2_plus_the_two_new_requirements():
    from contract_eval.release_certificate import (
        POLICY_ID,
        REQUIREMENTS,
        V2_POLICY_ID,
        V2_REQUIREMENTS,
        build_release_certificate,
    )

    assert POLICY_ID == "contract-review-eval.strict-legal-release-policy.v2.1"
    assert V2_POLICY_ID == "contract-review-eval.strict-legal-release-policy.v2"
    assert [r.requirement_id for r in REQUIREMENTS] == [
        "citation.grounding",
        "citation.unsupported",
        "citation.length",
        "clause.precision",
        "clause.recall",
        "risk.precision",
        "risk.recall",
        "risk.severity",
        "risk.duplicates",
        "risk.conflicts",
        "risk.evidence",
    ]
    assert [r.requirement_id for r in V2_REQUIREMENTS] == [
        r.requirement_id for r in REQUIREMENTS if r.requirement_id not in ("citation.length", "risk.evidence")
    ]
    assert build_release_certificate({"nda": _clean_scores()})["policy"]["policy_id"] == POLICY_ID


def test_frozen_v2_builder_decides_under_v2_and_publishes_v2():
    """A v2 certificate is re-decided under the policy it was issued under."""
    from pathlib import Path

    from contract_eval.release_certificate import (
        V2_POLICY_ID,
        _build_v2_certificate,
        build_release_certificate,
    )

    scores = _clean_scores()
    scores["citation_short_count"] = 2
    scores["risk_flags_without_evidence"] = ["term"]

    current = build_release_certificate({"nda": scores})["cases"][0]
    assert current["decision"] == "REJECT"

    frozen = _build_v2_certificate({"nda": scores}, root=Path("."))
    assert frozen["policy"]["policy_id"] == V2_POLICY_ID
    assert frozen["cases"][0]["decision"] == "PILOT_ELIGIBLE"
    assert frozen["cases"][0]["blockers"] == [] and frozen["cases"][0]["review_items"] == []


def test_unknown_certificate_schema_fails_with_an_actionable_error():
    from contract_eval.release_certificate import verify_release_certificate

    verification = verify_release_certificate(
        {"schema": "contract-review-eval.release-certificate.v9", "integrity_sha256": "x"}, {}
    )
    assert verification["status"] == "INVALID"
    assert "certificate_schema_unsupported" in verification["errors"][0]
    assert "v9" in verification["errors"][0]


def test_legacy_v1_certificates_remain_verifiable():
    """A v1 decision was issued under the legacy policy and is not re-decided."""
    from contract_eval.release_certificate import (
        V1_SCHEMA,
        _canonical_sha256,
        verify_release_certificate,
    )

    payload = {"schema": V1_SCHEMA, "suite_decision": "REJECT", "cases": []}
    certificate = {**payload, "integrity_sha256": _canonical_sha256(payload)}

    verification = verify_release_certificate(certificate, {})
    assert verification["status"] == "VALID"
    assert verification["verification_scope"] == "integrity_only"


def _eligible_scores():
    """A case satisfying every requirement in the registry."""
    from contract_eval.release_certificate import DIAGNOSTIC_METRICS, REQUIREMENTS

    scores = {}
    for requirement in REQUIREMENTS:
        if requirement.comparator == "gte":
            scores[requirement.metric] = requirement.threshold
        elif requirement.comparator == "zero":
            scores[requirement.metric] = 0
        elif requirement.comparator == "empty":
            scores[requirement.metric] = []
    for metric in DIAGNOSTIC_METRICS:
        scores.setdefault(metric, 0)
    scores["risk_severity_confusion"] = {}
    scores["span_uncovered_clauses"] = []
    return scores


def _violate(scores, requirement):
    scores = dict(scores)
    if requirement.comparator == "gte":
        scores[requirement.metric] = 0.5
    elif requirement.comparator == "zero":
        scores[requirement.metric] = 1
    elif requirement.comparator == "empty":
        scores[requirement.metric] = ["something"]
    return scores


def test_every_requirement_fails_in_isolation_with_its_declared_code_and_class():
    """Each registry entry must be individually load-bearing."""
    from contract_eval.release_certificate import REQUIREMENTS, build_release_certificate

    baseline = build_release_certificate({"nda": _eligible_scores()})["cases"][0]
    assert baseline["decision"] == "PILOT_ELIGIBLE"

    for requirement in REQUIREMENTS:
        result = build_release_certificate(
            {"nda": _violate(_eligible_scores(), requirement)}
        )["cases"][0]

        if requirement.failure_class == "blocker":
            assert result["decision"] == "REJECT", requirement.requirement_id
            assert requirement.failure_code in result["blockers"], requirement.requirement_id
        else:
            assert result["decision"] == "HUMAN_REVIEW_REQUIRED", requirement.requirement_id
            assert requirement.failure_code in result["review_items"], requirement.requirement_id


def test_every_decision_input_is_published_in_every_case():
    from contract_eval.release_certificate import REQUIREMENTS, build_release_certificate

    certificate = build_release_certificate({"nda": _eligible_scores()})
    for result in certificate["cases"]:
        for requirement in REQUIREMENTS:
            assert requirement.metric in result["scores"], requirement.metric


def test_legacy_risk_accuracy_cannot_affect_the_decision():
    """It is a diagnostic. Driving it to zero must not change eligibility."""
    from contract_eval.release_certificate import build_release_certificate

    scores = _eligible_scores()
    scores["risk_flag_accuracy"] = 0.0

    result = build_release_certificate({"nda": scores})["cases"][0]
    assert result["decision"] == "PILOT_ELIGIBLE"
    assert "risk_flag_accuracy" not in result["scores"]
    assert result["diagnostics"]["risk_flag_accuracy"] == 0.0


def test_missing_decision_input_fails_loudly():
    """A certificate must never be issued while a decision input is absent."""
    import pytest

    from contract_eval.release_certificate import build_release_certificate

    scores = _eligible_scores()
    del scores["risk_precision"]

    with pytest.raises(KeyError, match="risk_precision"):
        build_release_certificate({"nda": scores})


def test_twenty_spurious_flags_still_prevent_eligibility_under_v3():
    from contract_eval.release_certificate import build_release_certificate

    scores = _eligible_scores()
    scores["risk_precision"] = 0.05
    scores["risk_false_positives"] = [f"spurious_{i}" for i in range(20)]

    result = build_release_certificate({"nda": scores})["cases"][0]
    assert result["decision"] == "HUMAN_REVIEW_REQUIRED"
    assert "risk_false_positive" in result["review_items"]


def _root_with_recorded_inputs(certificate, tmp_path):
    """A copy of the working tree whose gold files are the bytes the certificate records.

    A frozen certificate predates later gold edits: the NDA rationales adopted on
    2026-10-27, and the Data Act and EDPB Opinion 22/2024 citations added to the DPA
    and SaaS rationales on 2026-10-31. The bytes it records survive in the gold
    snapshot embedded in each case's 2026-09-01 capture. A case whose working-tree
    gold still matches the record is left alone; any other case is rebuilt from its
    snapshot, and only once the snapshot's hash equals the one the certificate records.
    """
    import hashlib
    import json
    import shutil

    for directory in ("data", "expected", "fixtures"):
        shutil.copytree(directory, tmp_path / directory)
    for result in certificate["cases"]:
        recorded = result["input_manifest"]["expected_answer"]
        target = tmp_path / recorded["path"]
        if hashlib.sha256(target.read_bytes()).hexdigest() == recorded["sha256"]:
            continue
        snapshot = json.loads(
            Path(f"examples/captures/legacy-{result['case']}-2026-09-01.json").read_text(
                encoding="utf-8"
            )
        )["gold"]
        assert snapshot["path"] == recorded["path"]
        frozen_gold = snapshot["text"].encode("utf-8")
        assert hashlib.sha256(frozen_gold).hexdigest() == recorded["sha256"], result["case"]
        target.write_bytes(frozen_gold)
    return tmp_path


def _scores_at(root):
    """The stub adapter scored against the inputs under `root`, as evaluate_case does."""
    from contract_eval.adapters import get_adapter
    from contract_eval.cli import load_case_inputs, score_review

    scores = {}
    for case in ALL_CASES:
        source, expected = load_case_inputs(case, root=root)
        output = get_adapter(False).review(source_text=source, case=case)
        scores[case] = score_review(source, expected, output, alias_mode="on")
    return scores


def test_frozen_v2_certificate_verifies_at_full_v2_scope(tmp_path):
    """A historical v2 artifact stays reproducible by its own frozen builder.

    The certificate predates the rewrite of the NDA severity rationales and the
    citations added to the DPA and SaaS gold, so the working tree holds none of the
    gold bytes it records. All three are rebuilt from the gold snapshots embedded in
    the 2026-09-01 captures, each checked against the hash the certificate records,
    before anything is compared.
    """
    import json

    certificate = json.loads(
        Path("tests/fixtures/frozen-release-certificate-v2.json").read_text()
    )
    root = _root_with_recorded_inputs(certificate, tmp_path)

    verification = verify_release_certificate(certificate, _scores_at(root), root=root)
    assert verification["status"] == "VALID"
    assert verification["verification_scope"] == "full_v2"


def test_frozen_v2_certificate_degrades_on_the_working_tree():
    """Against today's inputs the historical decision is not recomputed, and says why."""
    import json
    from pathlib import Path

    from contract_eval.cases import ALL_CASES
    from contract_eval.cli import evaluate_case
    from contract_eval.release_certificate import verify_release_certificate

    certificate = json.loads(
        Path("tests/fixtures/frozen-release-certificate-v2.json").read_text()
    )
    scores = {case: evaluate_case(case, live=False) for case in ALL_CASES}

    verification = verify_release_certificate(certificate, scores)
    assert verification["status"] == "VALID"
    assert verification["verification_scope"] == "integrity_only"
    assert verification["policy"] == V2_POLICY_ID
    assert verification["input_drift"] == [
        "dpa:expected_answer:changed",
        "nda:expected_answer:changed",
        "saas:expected_answer:changed",
    ]


def test_v2_certificate_with_drifted_inputs_degrades_to_integrity_only(tmp_path):
    """Once an input moves, the historical decision cannot be recomputed against it."""
    import json
    from pathlib import Path

    from contract_eval.cases import ALL_CASES
    from contract_eval.cli import evaluate_case
    from contract_eval.release_certificate import verify_release_certificate

    certificate = json.loads(
        Path("tests/fixtures/frozen-release-certificate-v2.json").read_text()
    )
    # Point one recorded input at a path whose bytes differ from the record.
    certificate["cases"][0]["input_manifest"]["source_contract"]["sha256"] = "0" * 64

    scores = {case: evaluate_case(case, live=False) for case in ALL_CASES}
    verification = verify_release_certificate(certificate, scores)

    assert verification["verification_scope"] == "integrity_only"
    assert any("changed" in entry for entry in verification["input_drift"])
    assert "re-issue" in verification["note"]


def test_current_v3_certificate_reproduces_and_verifies():
    import json
    from pathlib import Path

    from contract_eval.cases import ALL_CASES
    from contract_eval.cli import evaluate_case
    from contract_eval.release_certificate import (
        build_release_certificate,
        verify_release_certificate,
    )

    committed = json.loads(Path("examples/release-certificate.json").read_text())
    scores = {case: evaluate_case(case, live=False) for case in ALL_CASES}

    assert build_release_certificate(scores) == committed, "committed artifact must reproduce"

    verification = verify_release_certificate(committed, scores)
    assert verification["status"] == "VALID"
    assert verification["verification_scope"] == "full"


def test_v3_certificate_issued_under_policy_v2_verifies_under_the_v2_registry(tmp_path):
    """Schema v3 was issued under policy v2 from v0.5.2 to v0.7.0-rc1.

    The fixture is the certificate committed immediately before policy v2.1. The DPA
    and SaaS gold gained citations on 2026-10-31, so those two inputs are restored
    from the capture snapshots; the NDA input is the working tree's. It must reproduce
    under the frozen v2 registry rather than be re-decided under v2.1, which would
    report a policy mismatch and two missing decision inputs for a document that was
    correct when it was issued.
    """
    import json

    from contract_eval.release_certificate import POLICY_ID, V2_POLICY_ID

    certificate = json.loads(
        Path("tests/fixtures/frozen-release-certificate-v3-policy-v2.json").read_text()
    )
    assert certificate["policy"]["policy_id"] == V2_POLICY_ID
    assert "citation_short_count" not in certificate["cases"][0]["scores"]
    root = _root_with_recorded_inputs(certificate, tmp_path)
    scores = _scores_at(root)

    verification = verify_release_certificate(certificate, scores, root=root)
    assert verification["status"] == "VALID", verification["errors"]
    assert verification["verification_scope"] == "full"
    assert verification["policy"] == V2_POLICY_ID
    assert "frozen v2 registry" in verification["note"]

    # The dispatch reads the published policy, so the same document claiming the
    # current policy is rebuilt under v2.1 and fails on every input v2.1 added.
    claimed = json.loads(json.dumps(certificate))
    claimed["policy"]["policy_id"] = POLICY_ID
    rejected = verify_release_certificate(claimed, scores, root=root)
    assert rejected["status"] == "INVALID"
    assert rejected["policy"] == POLICY_ID
    assert "policy_mismatch" in rejected["errors"]
    assert "nda:score_reproduction_mismatch" in rejected["errors"]
    assert "note" not in rejected


def test_v3_certificate_under_an_unknown_policy_fails_closed():
    import json
    from pathlib import Path

    from contract_eval.cases import ALL_CASES
    from contract_eval.cli import evaluate_case
    from contract_eval.release_certificate import POLICY_ID, verify_release_certificate

    certificate = json.loads(
        Path("tests/fixtures/frozen-release-certificate-v3-policy-v2.json").read_text()
    )
    certificate["policy"]["policy_id"] = "contract-review-eval.strict-legal-release-policy.v9"
    scores = {case: evaluate_case(case, live=False) for case in ALL_CASES}

    verification = verify_release_certificate(certificate, scores)
    assert verification["status"] == "INVALID"
    assert verification["policy"] == POLICY_ID
    assert {"certificate_integrity_mismatch", "policy_mismatch"} <= set(verification["errors"])


def test_current_certificate_verification_names_the_current_policy():
    import json
    from pathlib import Path

    from contract_eval.cases import ALL_CASES
    from contract_eval.cli import evaluate_case
    from contract_eval.release_certificate import POLICY_ID, verify_release_certificate

    committed = json.loads(Path("examples/release-certificate.json").read_text())
    scores = {case: evaluate_case(case, live=False) for case in ALL_CASES}

    verification = verify_release_certificate(committed, scores)
    assert verification["status"] == "VALID"
    assert verification["policy"] == POLICY_ID
    assert "note" not in verification


@pytest.mark.parametrize("schema", ["v1", "v2"])
def test_a_relabelled_certificate_is_not_verified_for_integrity_only(schema):
    """An older schema can end in an integrity check, which must not cover a newer policy."""
    scores = _scores()
    certificate = deepcopy(build_release_certificate(scores))
    certificate["schema"] = f"contract-review-eval.release-certificate.{schema}"
    certificate["suite_decision"] = "PILOT_ELIGIBLE"
    for result in certificate["cases"]:
        result["decision"] = "PILOT_ELIGIBLE"
        # A moved input is what sends a v2 certificate to the integrity check.
        result["input_manifest"]["source_contract"]["sha256"] = "0" * 64

    verification = verify_release_certificate(_resealed(certificate), scores)

    assert verification["verification_scope"] == "integrity_only"
    assert verification["status"] == "INVALID"
    assert verification["errors"] == ["policy_mismatch"]


def _check_script():
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location(
        "check_release_certificate", root / "scripts" / "check_release_certificate.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_committed_certificate_has_to_be_reproduced_in_full(monkeypatch, capsys):
    """VALID for integrity only is not enough for the file CI gates on."""
    script = _check_script()
    assert script.main() == 0
    monkeypatch.setattr(script, "verify_release_certificate", lambda *a, **k: {
        "status": "VALID", "verification_scope": "integrity_only", "errors": [],
    })
    assert script.main() == 1
    assert "integrity_only, not reproduced in full" in capsys.readouterr().out


def test_a_certificate_that_states_a_field_twice_is_refused(tmp_path, capsys):
    """JSON keeps the last of two equal keys, so the first would go unnoticed."""
    from contract_eval.cli import main

    committed = Path("examples/release-certificate.json").read_text(encoding="utf-8")
    path = tmp_path / "certificate.json"
    path.write_text(committed, encoding="utf-8")
    main(["verify-certificate", "--certificate", str(path)])
    assert json.loads(capsys.readouterr().out)["status"] == "VALID"

    path.write_text(committed.replace("{", '{"suite_decision": "PILOT_ELIGIBLE",', 1), encoding="utf-8")
    with pytest.raises(SystemExit) as exit_info:
        main(["verify-certificate", "--certificate", str(path)])
    assert exit_info.value.code == 1
    assert "a key is repeated" in capsys.readouterr().err
