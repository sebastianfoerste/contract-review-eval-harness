"""Synthetic evidence only: these fixtures never become benchmark annotations."""
import importlib.util
import json
import shutil
from pathlib import Path

import pytest

from contract_eval.annotators import SECOND
from contract_eval.cases import ALL_CASES
from contract_eval.reference_evidence import (
    EVIDENCE, adjudication_templates, digest, encoded, freeze_references,
    import_returns, load_verified_gold, reference_status, verify_import,
)

PACK = Path(__file__).resolve().parents[1] / "annotations" / "pack"


@pytest.fixture
def workspace(tmp_path):
    for folder in ("data", "annotations/drafts"):
        shutil.copytree(folder, tmp_path / folder)
    returned = tmp_path / "incoming"
    returned.mkdir()
    for case in ALL_CASES:
        raw = json.loads((tmp_path / "annotations/drafts" / f"{case}.candidate.v2.json").read_text())
        raw["review_context"]["annotator_id"] = SECOND.slot
        first_risk = next(o["risk"] for o in raw["obligations"] if o.get("risk"))
        first_risk["severity"] = "low" if first_risk["severity"] != "low" else "high"
        (returned / f"{case}.{SECOND.slot}.v2.json").write_bytes(encoded(raw))
    return tmp_path


def prepare_decisions(root):
    import_returns(root, root / "incoming")
    adjudication_templates(root, root / "decisions")
    proposed = root / "proposed"
    proposed.mkdir()
    for case in ALL_CASES:
        raw = json.loads((root / "annotations/drafts" / f"{case}.candidate.v2.json").read_text())
        raw["review_context"].update(annotation_status="adjudicated", adjudication_status="complete", annotator_id="Synthetic adjudicator")
        approved = encoded(raw)
        (proposed / f"{case}.v2.json").write_bytes(approved)
        path = root / "decisions" / f"{case}.adjudication.json"
        decision = json.loads(path.read_text())
        decision.update(approved_gold_sha256=digest(approved), adjudicator="Synthetic adjudicator", decided_at="2026-09-15",
                        independence_note="Synthetic fixture only; no real reviewer undertaking.", review_note="Synthetic approval for exercising the evidence chain.")
        for row in decision["decisions"]:
            row["resolution"] = "Synthetic test chooses the first annotation and records that choice."
        path.write_bytes(encoded(decision))


def freeze(root):
    freeze_references(root, root / "proposed", root / "decisions")


def test_candidate_status_cannot_clear_final_release(workspace):
    report = reference_status(workspace)
    assert report["stage"] == "awaiting_returns"
    assert not report["finalReleaseEligible"]
    assert len(report["cases"]) == len(ALL_CASES)


def test_import_is_atomic_and_keeps_original_return_bytes(workspace):
    missing = workspace / "incoming/dpa.annotator-b.v2.json"
    original = missing.read_bytes()
    missing.unlink()
    with pytest.raises(ValueError):
        import_returns(workspace, workspace / "incoming")
    assert not (workspace / EVIDENCE / "imported").exists()
    missing.write_bytes(original)
    import_returns(workspace, workspace / "incoming")
    assert (workspace / EVIDENCE / "imported/returns/dpa.json").read_bytes() == original


def test_repeat_import_is_idempotent_but_replacement_is_rejected(workspace):
    first = import_returns(workspace, workspace / "incoming")
    assert import_returns(workspace, workspace / "incoming") == first
    path = workspace / "incoming/nda.annotator-b.v2.json"
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="refusing overwrite"):
        import_returns(workspace, workspace / "incoming")
    assert verify_import(workspace) == first


@pytest.mark.parametrize("field,value", [("annotator_id", "annotator-a"), ("party", "Different client")])
def test_return_identity_and_review_context_are_validated(workspace, field, value):
    path = workspace / "incoming/nda.annotator-b.v2.json"
    raw = json.loads(path.read_text())
    raw["review_context"][field] = value
    path.write_bytes(encoded(raw))
    with pytest.raises(ValueError):
        import_returns(workspace, workspace / "incoming")


def test_a_return_filled_in_from_the_sent_template_is_accepted(workspace):
    """What Annotator B sends back is a template from the pack, not an edited draft."""
    for case in ALL_CASES:
        name = f"{case}.{SECOND.slot}.v2.json"
        filled = json.loads((PACK / "templates" / name).read_text(encoding="utf-8"))
        assert filled["obligations"] == []
        filled["obligations"] = json.loads((workspace / "incoming" / name).read_text())["obligations"]
        (workspace / "incoming" / name).write_bytes(encoded(filled))
    receipt = import_returns(workspace, workspace / "incoming")
    assert [row["case"] for row in receipt["cases"]] == list(ALL_CASES)
    assert reference_status(workspace)["stage"] == "awaiting_adjudication"


@pytest.mark.parametrize("field", ["governing_law", "jurisdiction", "objective", "risk_appetite"])
def test_a_return_made_for_another_task_is_refused(workspace, field):
    path = workspace / "incoming/nda.annotator-b.v2.json"
    raw = json.loads(path.read_text())
    raw["review_context"][field] = "balanced" if field == "risk_appetite" else "Something else"
    path.write_bytes(encoded(raw))
    with pytest.raises(ValueError, match=f"review context differs in {field}"):
        import_returns(workspace, workspace / "incoming")


def test_edited_source_or_return_invalidates_the_import(workspace):
    import_returns(workspace, workspace / "incoming")
    path = workspace / EVIDENCE / "imported/returns/nda.json"
    path.write_bytes(path.read_bytes() + b"\n")
    assert reference_status(workspace)["stage"] == "invalid"


def test_templates_are_not_adjudication(workspace):
    import_returns(workspace, workspace / "incoming")
    adjudication_templates(workspace, workspace / "decisions")
    assert reference_status(workspace)["stage"] == "awaiting_adjudication"
    raw = json.loads((workspace / "decisions/nda.adjudication.json").read_text())
    assert raw["decisions"] and raw["adjudicator"] == ""


@pytest.mark.parametrize("mutation", ["missing", "duplicate", "blank", "wrong_hash", "wrong_case", "wrong_gold", "unreviewed"])
def test_incomplete_or_unbound_adjudication_cannot_freeze(workspace, mutation):
    prepare_decisions(workspace)
    path = workspace / "decisions/nda.adjudication.json"
    raw = json.loads(path.read_text())
    if mutation == "missing":
        raw["decisions"] = []
    elif mutation == "duplicate":
        raw["decisions"].append(raw["decisions"][0])
    elif mutation == "blank":
        raw["decisions"][0]["resolution"] = " "
    elif mutation == "wrong_hash":
        raw["comparison_sha256"] = "0" * 64
    elif mutation == "wrong_case":
        raw["case"] = "saas"
    elif mutation == "wrong_gold":
        raw["approved_gold_sha256"] = "0" * 64
    elif mutation == "unreviewed":
        proposed = workspace / "proposed/nda.v2.json"
        gold = json.loads(proposed.read_text())
        gold["review_context"]["annotation_status"] = "candidate"
        proposed.write_bytes(encoded(gold))
        raw["approved_gold_sha256"] = digest(proposed.read_bytes())
    path.write_bytes(encoded(raw))
    with pytest.raises(ValueError):
        freeze(workspace)
    assert not (workspace / EVIDENCE / "frozen").exists()


def test_complete_written_evidence_freezes_and_survives_repeat_run(workspace):
    prepare_decisions(workspace)
    freeze(workspace)
    freeze(workspace)
    report = reference_status(workspace)
    assert report["finalReleaseEligible"] and report["stage"] == "frozen"
    assert report["missing"] == []
    assert load_verified_gold(workspace, "dpa").review_context.annotation_status == "frozen"
    approved = workspace / "proposed/dpa.v2.json"
    assert (workspace / EVIDENCE / "frozen/approved/dpa.v2.json").read_bytes() == approved.read_bytes()


@pytest.mark.parametrize("file", ["data/nda_sample.md", "annotations/drafts/nda.candidate.v2.json", "annotations/reference-evidence/frozen/gold/nda.v2.json", "annotations/reference-evidence/frozen/decisions/nda.adjudication.json"])
def test_post_freeze_drift_revokes_eligibility(workspace, file):
    prepare_decisions(workspace)
    freeze(workspace)
    path = workspace / file
    path.write_bytes(path.read_bytes() + b"\n")
    assert not reference_status(workspace)["finalReleaseEligible"]
    assert reference_status(workspace)["stage"] == "invalid"


def test_setting_status_flags_alone_is_not_evidence(workspace):
    for case in ALL_CASES:
        path = workspace / "annotations/drafts" / f"{case}.candidate.v2.json"
        raw = json.loads(path.read_text())
        raw["review_context"].update(annotation_status="frozen", adjudication_status="complete")
        path.write_bytes(encoded(raw))
    assert not reference_status(workspace)["finalReleaseEligible"]


def _campaign_script(name, root, monkeypatch):
    spec = importlib.util.spec_from_file_location(name, PACK.parents[1] / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "ROOT", root)
    target = "OUT" if name == "generate_campaign_v2" else "CAMPAIGN"
    monkeypatch.setattr(module, target, root / "robustness" / "campaign.v2.candidate.json")
    return module


def test_the_campaign_is_rebuilt_from_the_frozen_gold(workspace, monkeypatch, capsys):
    """The adjudication renames an obligation; the campaign has to target the new id."""
    (workspace / "robustness").mkdir()
    generate = _campaign_script("generate_campaign_v2", workspace, monkeypatch)
    check = _campaign_script("check_campaign_v2", workspace, monkeypatch)
    campaign = workspace / "robustness" / "campaign.v2.candidate.json"

    assert generate.main() == 0 and check.main() == 0
    from_drafts = json.loads(campaign.read_text())
    assert from_drafts["status"] == "candidate"

    prepare_decisions(workspace)
    proposed = workspace / "proposed/nda.v2.json"
    gold = json.loads(proposed.read_text())
    old = gold["obligations"][0]["obligation_id"]
    new = gold["obligations"][0]["obligation_id"] = f"{old}_as_adjudicated"
    proposed.write_bytes(encoded(gold))
    decision = workspace / "decisions/nda.adjudication.json"
    raw = json.loads(decision.read_text())
    raw["approved_gold_sha256"] = digest(proposed.read_bytes())
    decision.write_bytes(encoded(raw))
    freeze(workspace)

    capsys.readouterr()
    assert check.main() == 1, "a campaign built from the drafts is stale once the gold is frozen"
    assert "the campaign is candidate and the gold is frozen" in capsys.readouterr().out

    assert generate.main() == 0 and check.main() == 0
    from_freeze = json.loads(campaign.read_text())
    assert from_freeze["status"] == "frozen"
    targets = {i for s in from_freeze["scenarios"] for i in s.get("target_obligation_ids", [])}
    assert new in targets and old not in targets
    frozen = workspace / EVIDENCE / "frozen/gold/nda.v2.json"
    assert from_freeze["gold_sha256"]["nda"] == digest(frozen.read_bytes())

    # A freeze that no longer verifies stops both; neither falls back to the drafts.
    frozen.write_bytes(frozen.read_bytes() + b"\n")
    for script in (generate, check):
        with pytest.raises(ValueError, match="Frozen reference evidence has changed"):
            script.main()
