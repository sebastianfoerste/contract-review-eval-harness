"""Re-scoring a directory of saved reviews, and flagging drift against a baseline.

`scripts/rescore_reviews.py` has no scorer of its own. These tests pin its numbers to
`score_review` and to the committed regression baseline, then walk the comparison
through a regression, an improvement, a missing review and every input it must refuse.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path

import pytest

from contract_eval import ReviewOutput, load_case, score_review
from contract_eval.adapters import get_adapter
from contract_eval.capture import canonical_sha256, read_capture, text_sha256, write_capture
from contract_eval.capture_runner import capture_attempt
from contract_eval.cases import ALL_CASES
from contract_eval.cli import compare_runs
from contract_eval.release_certificate import REQUIREMENTS
from contract_eval.replay import verify_capture
from contract_eval.scorer import count_hallucinations

ROOT = Path(__file__).resolve().parents[1]
BASELINE_RUN = ROOT / "examples" / "regression-baseline.json"
FABRICATED = {
    "quote": "This sentence appears nowhere in any of the bundled agreements",
    "clause_type": "governing_law",
}


def _load_script():
    spec = importlib.util.spec_from_file_location(
        "rescore_reviews", ROOT / "scripts" / "rescore_reviews.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rescore_reviews = _load_script()


def _stub_reviews(directory: Path, cases=ALL_CASES) -> Path:
    """The committed stub reviews as plain files named after their case."""
    directory.mkdir(parents=True)
    for case in cases:
        shutil.copy(ROOT / "fixtures" / f"{case}_stub.json", directory / f"{case}.json")
    return directory


def _edit(path: Path, change) -> None:
    review = json.loads(path.read_text(encoding="utf-8"))
    change(review)
    path.write_text(json.dumps(review, indent=2) + "\n", encoding="utf-8")


def _edit_run(path: Path, change) -> None:
    """Change a stored run and seal it again, as if it had been written that way."""
    _edit(path, change)
    run = json.loads(path.read_text(encoding="utf-8"))
    payload = {key: value for key, value in run.items() if key != "run_sha256"}
    _edit(path, lambda document: document.update(run_sha256=canonical_sha256(payload)))


def _drop_fabricated_citation(review: dict, case: str = "nda") -> None:
    """Remove the one quotation the stub invents, leaving every grounded one."""
    source = load_case(case, root=ROOT).source_text
    parsed = ReviewOutput.model_validate(review)
    grounded = [
        citation.model_dump()
        for citation in parsed.citations
        if count_hallucinations(source, [citation]) == 0
    ]
    assert len(grounded) == len(parsed.citations) - 1
    review["citations"] = grounded


def _stub_captures(directory: Path, cases=ALL_CASES, run_id: str = "run-a") -> dict:
    directory.mkdir(parents=True, exist_ok=True)
    return {
        case: capture_attempt(
            get_adapter(False), case=case, run_id=run_id, out_dir=directory,
            origin="stub", adapter_id="stub", root=ROOT,
        )
        for case in cases
    }


def _case(report: dict, name: str) -> dict:
    return next(item for item in report["cases"] if item["case"] == name)


def _input(report: dict, case: str, metric: str) -> dict:
    return next(item for item in _case(report, case)["inputs"] if item["metric"] == metric)


def _report(capsys) -> dict:
    return json.loads(capsys.readouterr().out)


# --- the numbers are the production scorer's ---------------------------------------


def test_rescoring_the_stub_reproduces_score_review_and_the_committed_baseline():
    run = rescore_reviews.rescore(ROOT / "fixtures")

    assert list(run["scores"]) == list(ALL_CASES)
    for case in ALL_CASES:
        loaded = load_case(case, root=ROOT)
        review = ReviewOutput.model_validate_json(
            (ROOT / "fixtures" / f"{case}_stub.json").read_bytes()
        )
        assert run["scores"][case] == score_review(
            loaded.source_text, loaded.expected, review, alias_mode="on"
        )
    committed = json.loads(BASELINE_RUN.read_text(encoding="utf-8"))
    assert json.loads(json.dumps(run["scores"])) == committed["scores"]


def test_a_rescored_run_records_what_it_scored_and_how(tmp_path):
    run = rescore_reviews.rescore(_stub_reviews(tmp_path / "tool-1"))

    assert run["schema"] == rescore_reviews.RUN_SCHEMA
    assert run["label"] == "tool-1"
    assert run["alias_mode"] == "on"
    assert run["attempts"] == {"files": 3, "scored": 3, "not_scored": 0}
    assert run["provenance"]["gold_set_sha256"].keys() == set(ALL_CASES)
    nda = run["reviews"]["nda"]
    assert nda["path"] == "nda.json"
    assert nda["kind"] == "review_json"
    assert nda["tool"] is None
    assert nda["decision"] == "REJECT"
    assert "unsupported_citation_detected" in nda["blockers"]
    payload = {key: value for key, value in run.items() if key != "run_sha256"}
    assert run["run_sha256"] == canonical_sha256(payload)


def test_the_same_reviews_give_the_same_bytes(tmp_path):
    reviews = _stub_reviews(tmp_path / "tool-1")
    first, second = tmp_path / "out-1", tmp_path / "out-2"

    assert rescore_reviews.main([str(reviews), "--out", str(first)]) == 0
    assert rescore_reviews.main([str(reviews), "--out", str(second)]) == 0

    name = rescore_reviews.RUN_FILE
    assert (first / name).read_bytes() == (second / name).read_bytes()


def test_a_rescored_run_is_a_run_contract_eval_compare_reads(tmp_path, capsys):
    reviews = _stub_reviews(tmp_path / "tool-1")
    assert rescore_reviews.main([str(reviews), "--out", str(tmp_path / "out")]) == 0

    regressed = compare_runs(
        baseline=BASELINE_RUN, candidate=tmp_path / "out" / rescore_reviews.RUN_FILE
    )

    assert regressed is False
    assert "No regressions detected" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("stem", "case"),
    [
        ("nda", "nda"),
        ("nda_stub", "nda"),
        ("saas-2026-12-01", "saas"),
        ("dpa.tool-4.2", "dpa"),
        ("ndax", None),
        ("MANIFEST", None),
        ("review-nda", None),
    ],
)
def test_a_plain_review_is_named_after_its_case(stem, case):
    assert rescore_reviews.case_of(stem) == case


# --- drift against a baseline -------------------------------------------------------


def test_identical_reviews_are_stable(tmp_path, capsys):
    baseline = _stub_reviews(tmp_path / "tool-1")
    current = _stub_reviews(tmp_path / "tool-2")

    code = rescore_reviews.main([str(current), "--baseline", str(baseline), "--format", "json"])

    report = _report(capsys)
    assert code == 0
    assert report["schema"] == rescore_reviews.DRIFT_SCHEMA
    assert report["status"] == "STABLE"
    assert [item["status"] for item in report["cases"]] == ["stable"] * len(ALL_CASES)
    assert report["tool_changes"] == [
        {"field": "label", "baseline": ["tool-1"], "current": ["tool-2"]}
    ]


def test_a_worse_review_is_a_regression_and_exits_1(tmp_path, capsys):
    baseline = _stub_reviews(tmp_path / "tool-1")
    current = _stub_reviews(tmp_path / "tool-2")
    _edit(current / "nda.json", lambda review: review["citations"].append(FABRICATED))

    code = rescore_reviews.main([str(current), "--baseline", str(baseline), "--format", "json"])

    report = _report(capsys)
    assert code == 1
    assert report["status"] == "REGRESSION"
    assert _case(report, "nda")["status"] == "regression"
    assert _case(report, "saas")["status"] == "stable"
    hallucinations = _input(report, "nda", "hallucination_count")
    assert (hallucinations["baseline"], hallucinations["current"]) == (1, 2)
    assert hallucinations["change"] == "worse"
    assert _input(report, "nda", "citation_grounding")["change"] == "worse"
    assert _input(report, "nda", "clause_recall")["change"] == "unchanged"
    # Rejected before and after: a regression does not need the decision to move.
    assert _case(report, "nda")["decision"]["change"] == "unchanged"


def test_the_markdown_report_marks_what_got_worse(tmp_path, capsys):
    baseline = _stub_reviews(tmp_path / "tool-1")
    current = _stub_reviews(tmp_path / "tool-2")
    _edit(current / "nda.json", lambda review: review["citations"].append(FABRICATED))

    assert rescore_reviews.main([str(current), "--baseline", str(baseline)]) == 1

    text = capsys.readouterr().out
    assert text.startswith("# Review drift: REGRESSION\n")
    assert "Baseline `tool-1`, current `tool-2`." in text
    assert "## nda: regression" in text
    assert "| hallucination_count | 1 | 2 | **worse** |" in text
    assert "## saas: stable" in text


def test_an_improvement_is_drift_and_fails_only_on_request(tmp_path, capsys):
    baseline = _stub_reviews(tmp_path / "tool-1")
    current = _stub_reviews(tmp_path / "tool-2")
    _edit(current / "nda.json", _drop_fabricated_citation)
    arguments = [str(current), "--baseline", str(baseline), "--format", "json"]

    assert rescore_reviews.main(arguments) == 0
    report = _report(capsys)
    assert report["status"] == "DRIFT"
    nda = _case(report, "nda")
    assert nda["status"] == "drift"
    assert nda["decision"] == {
        "baseline": "REJECT", "current": "HUMAN_REVIEW_REQUIRED", "change": "better",
    }
    assert {item["change"] for item in nda["inputs"]} == {"better", "unchanged"}

    assert rescore_reviews.main([*arguments, "--fail-on", "drift"]) == 1


def test_a_decision_that_gets_worse_is_a_regression(tmp_path, capsys):
    baseline = _stub_reviews(tmp_path / "tool-1")
    _edit(baseline / "nda.json", _drop_fabricated_citation)
    current = _stub_reviews(tmp_path / "tool-2")

    code = rescore_reviews.main([str(current), "--baseline", str(baseline), "--format", "json"])

    report = _report(capsys)
    assert code == 1
    assert _case(report, "nda")["decision"] == {
        "baseline": "HUMAN_REVIEW_REQUIRED", "current": "REJECT", "change": "worse",
    }


def test_a_case_the_current_run_did_not_score_is_a_regression(tmp_path, capsys):
    baseline = _stub_reviews(tmp_path / "tool-1")
    current = _stub_reviews(tmp_path / "tool-2", cases=("nda", "saas"))

    code = rescore_reviews.main([str(current), "--baseline", str(baseline), "--format", "json"])

    report = _report(capsys)
    assert code == 1
    assert _case(report, "dpa") == {"case": "dpa", "status": "regression", "missing": True}
    assert rescore_reviews.main([str(current), "--baseline", str(baseline)]) == 1
    assert "no scored review of it" in capsys.readouterr().out


def test_a_case_only_the_current_run_has_is_named_and_not_compared(tmp_path, capsys):
    baseline = _stub_reviews(tmp_path / "tool-1", cases=("nda", "saas"))
    current = _stub_reviews(tmp_path / "tool-2")

    code = rescore_reviews.main([str(current), "--baseline", str(baseline), "--format", "json"])

    report = _report(capsys)
    assert code == 0
    assert report["status"] == "STABLE"
    assert report["not_compared"] == ["dpa"]


def test_out_writes_the_run_and_the_report(tmp_path, capsys):
    baseline = _stub_reviews(tmp_path / "tool-1")
    current = _stub_reviews(tmp_path / "tool-2")
    out = tmp_path / "out"

    assert rescore_reviews.main([str(current), "--baseline", str(baseline), "--out", str(out)]) == 0

    printed = capsys.readouterr().out
    assert sorted(path.name for path in out.iterdir()) == [
        rescore_reviews.REPORT_JSON, rescore_reviews.REPORT_MARKDOWN, rescore_reviews.RUN_FILE,
    ]
    assert (out / rescore_reviews.REPORT_MARKDOWN).read_text(encoding="utf-8") == printed
    report = json.loads((out / rescore_reviews.REPORT_JSON).read_text(encoding="utf-8"))
    run = json.loads((out / rescore_reviews.RUN_FILE).read_text(encoding="utf-8"))
    assert report["current"] == {"label": "tool-2", "run_sha256": run["run_sha256"]}
    payload = {key: value for key, value in report.items() if key != "report_sha256"}
    assert report["report_sha256"] == canonical_sha256(payload)


def test_a_label_names_the_tool_version(tmp_path, capsys):
    reviews = _stub_reviews(tmp_path / "exported")

    assert rescore_reviews.main([str(reviews), "--label", "tool 4.2", "--format", "json"]) == 0

    run = _report(capsys)
    assert run["label"] == "tool 4.2"
    assert run["provenance"]["adapter"] == "tool 4.2"


# --- a stored run as the baseline ---------------------------------------------------


def _stored_run(tmp_path: Path) -> Path:
    reviews = _stub_reviews(tmp_path / "tool-1")
    assert rescore_reviews.main([str(reviews), "--out", str(tmp_path / "stored")]) == 0
    return tmp_path / "stored" / rescore_reviews.RUN_FILE


def test_a_stored_run_is_a_baseline_while_it_was_measured_the_same_way(tmp_path, capsys):
    stored = _stored_run(tmp_path)
    current = _stub_reviews(tmp_path / "tool-2")
    capsys.readouterr()

    code = rescore_reviews.main([str(current), "--baseline", str(stored), "--format", "json"])

    report = _report(capsys)
    assert code == 0
    assert report["status"] == "STABLE"
    assert report["baseline"]["label"] == "tool-1"


def test_the_committed_evaluate_run_is_a_baseline_for_the_stub(capsys):
    code = rescore_reviews.main(
        [str(ROOT / "fixtures"), "--baseline", str(BASELINE_RUN), "--format", "json"]
    )

    report = _report(capsys)
    assert code == 0
    assert report["status"] == "STABLE"
    assert report["baseline"] == {"label": BASELINE_RUN.name, "run_sha256": None}


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda run: run["provenance"].update(scorer_version="0.0.1"), "scorer version '0.0.1'"),
        (lambda run: run["provenance"]["gold_set_sha256"].update(nda="0" * 64), "another answer set for nda"),
        (lambda run: run["provenance"]["source_contract_sha256"].update(dpa="0" * 64), "another contract for dpa"),
        (lambda run: run.update(alias_mode="off"), "alias mode 'off'"),
        (lambda run: run.pop("provenance"), "scorer version None"),
    ],
    ids=["scorer", "answer-set", "contract", "aliases", "no-provenance"],
)
def test_a_stored_run_measured_differently_is_refused(tmp_path, capsys, change, reason):
    stored = _stored_run(tmp_path)
    _edit_run(stored, change)
    current = _stub_reviews(tmp_path / "tool-2")
    capsys.readouterr()

    code = rescore_reviews.main([str(current), "--baseline", str(stored)])

    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert "was not measured like the current one" in captured.err
    assert reason in captured.err
    assert "passing their directory to --baseline" in captured.err


@pytest.mark.parametrize(
    "content",
    [
        '{"scores": {}}', '{"scores": {"nda": {}}}', '{"scores": {"nda": {"clause_f1": 1.0}}}',
        '{"scores": {"nda": 0.9}}', '{"scores": ["nda"]}', "[]", '"nda"',
    ],
    ids=[
        "no-cases", "empty-case", "case-without-a-decision-input", "score-not-a-mapping",
        "scores-a-list", "a-list", "a-string",
    ],
)
def test_a_baseline_without_scores_per_case_is_refused(tmp_path, capsys, content):
    current = _stub_reviews(tmp_path / "tool-2")
    not_a_run = tmp_path / "run.json"
    not_a_run.write_text(content, encoding="utf-8")

    assert rescore_reviews.main([str(current), "--baseline", str(not_a_run)]) == 2
    assert "not a run with scores per case" in capsys.readouterr().err


def test_a_baseline_that_cannot_be_read_is_refused(tmp_path, capsys):
    current = _stub_reviews(tmp_path / "tool-2")
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")

    for baseline in (tmp_path / "absent.json", broken):
        assert rescore_reviews.main([str(current), "--baseline", str(baseline)]) == 2
        assert "cannot be read as a baseline run" in capsys.readouterr().err


def test_a_baseline_value_of_the_wrong_kind_is_refused_and_named(tmp_path, capsys):
    stored = _stored_run(tmp_path)
    _edit_run(stored, lambda run: run["scores"]["nda"].update(citation_grounding="high"))
    current = _stub_reviews(tmp_path / "tool-2")
    capsys.readouterr()

    assert rescore_reviews.main([str(current), "--baseline", str(stored)]) == 2
    assert "the baseline's citation_grounding for nda is 'high'" in capsys.readouterr().err


def test_a_stored_run_with_fields_of_the_wrong_kind_is_refused_not_crashed_on(tmp_path, capsys):
    stored = _stored_run(tmp_path)
    _edit_run(stored, lambda run: run.update(provenance=["0.7"], reviews=["nda"], not_scored="none"))
    current = _stub_reviews(tmp_path / "tool-2")
    capsys.readouterr()

    assert rescore_reviews.main([str(current), "--baseline", str(stored)]) == 2
    assert "was not measured like the current one" in capsys.readouterr().err


# --- captured reviews ---------------------------------------------------------------


def test_captured_reviews_are_verified_and_scored_like_the_plain_files(tmp_path):
    captures = _stub_captures(tmp_path / "captures")

    run = rescore_reviews.rescore(tmp_path / "captures")

    assert run["scores"] == rescore_reviews.rescore(ROOT / "fixtures")["scores"]
    for case, capture in captures.items():
        review = run["reviews"][case]
        assert review["kind"] == "captured_review"
        assert review["capture_id"] == capture.capture_id
        assert review["state"] == "completed"
        assert review["input_drift"] == []
        assert review["tool"]["adapter_id"] == "stub"
        assert review["parsed_sha256"] == capture.output_sha256


def test_the_committed_captures_are_scored_against_the_answers_in_the_checkout(tmp_path):
    directory = tmp_path / "legacy"
    directory.mkdir()
    committed = sorted((ROOT / "examples" / "captures").glob("legacy-*-2026-09-01.json"))
    assert len(committed) == len(ALL_CASES)
    for path in committed:
        shutil.copy(path, directory / path.name)

    run = rescore_reviews.rescore(directory)

    for path in committed:
        capture = read_capture(path)
        loaded = load_case(capture.case, root=ROOT)
        assert run["scores"][capture.case] == score_review(
            loaded.source_text, loaded.expected, capture.output, alias_mode="on"
        )
        review = run["reviews"][capture.case]
        assert review["input_drift"] == verify_capture(capture, root=ROOT)["input_drift"]
        assert review["tool"]["adapter_id"] == capture.adapter_id
        assert review["output_generated_at"] == capture.completed_at


def test_a_change_of_tool_identity_between_captures_is_reported(tmp_path, capsys):
    baseline = tmp_path / "before"
    current = tmp_path / "after"
    _stub_captures(baseline)
    for capture in _stub_captures(tmp_path / "scratch").values():
        renamed = capture.model_copy(update={"adapter_id": "stub-next", "prompt_version": "p2"})
        write_capture(renamed, current / f"{capture.capture_id}.json")

    code = rescore_reviews.main([str(current), "--baseline", str(baseline), "--format", "json"])

    report = _report(capsys)
    assert code == 0
    assert report["status"] == "STABLE"
    changes = {item["field"]: (item["baseline"], item["current"]) for item in report["tool_changes"]}
    assert changes["adapter_id"] == (["stub"], ["stub-next"])
    assert changes["prompt_version"][1] == ["p2"]
    assert "parser_version" not in changes

    assert rescore_reviews.main([str(current), "--baseline", str(baseline)]) == 0
    assert "| adapter_id | stub | stub-next |" in capsys.readouterr().out


def test_an_attempt_without_a_review_is_counted_and_never_scored(tmp_path, capsys):
    directory = tmp_path / "captures"
    captures = _stub_captures(directory)
    dpa = captures["dpa"]
    truncated = dpa.model_copy(update={"state": "truncated", "output": None, "output_sha256": None})
    write_capture(truncated, directory / f"{dpa.capture_id}.json")

    run = rescore_reviews.rescore(directory)

    assert run["attempts"] == {"files": 3, "scored": 2, "not_scored": 1}
    assert list(run["scores"]) == ["nda", "saas"]
    assert [(item["case"], item["state"]) for item in run["not_scored"]] == [("dpa", "truncated")]

    code = rescore_reviews.main([str(directory), "--baseline", str(ROOT / "fixtures")])
    text = capsys.readouterr().out
    assert code == 1
    assert "## dpa: regression" in text
    assert "## Attempts without a review" in text
    assert f"- `{dpa.capture_id}.json`: dpa, state `truncated`" in text


def test_a_retry_beside_a_failed_attempt_is_scored(tmp_path):
    directory = tmp_path / "captures"
    captures = _stub_captures(directory)
    failed = captures["nda"].model_copy(update={
        "capture_id": "nda-failed", "state": "provider_error", "output": None, "output_sha256": None,
    })
    write_capture(failed, directory / "nda-failed.json")

    run = rescore_reviews.rescore(directory)

    assert run["attempts"] == {"files": 4, "scored": 3, "not_scored": 1}
    assert run["reviews"]["nda"]["capture_id"] == captures["nda"].capture_id


# --- inputs it refuses ----------------------------------------------------------------


def test_a_tampered_capture_is_refused(tmp_path, capsys):
    directory = tmp_path / "captures"
    capture = _stub_captures(directory, cases=("nda",))["nda"]
    path = directory / f"{capture.capture_id}.json"
    _edit(path, lambda document: document["output"]["risk_flags"][0].update(severity="low"))

    assert rescore_reviews.main([str(directory)]) == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "the capture failed verification" in captured.err
    assert "capture_integrity_mismatch" in captured.err


def test_a_capture_of_another_text_is_refused(tmp_path):
    directory = tmp_path / "captures"
    capture = _stub_captures(directory, cases=("nda",))["nda"]
    text = capture.source.text + "\nAn added clause.\n"
    other = capture.model_copy(update={
        "source": capture.source.model_copy(update={"text": text, "sha256": text_sha256(text)}),
    })
    write_capture(other, directory / f"{capture.capture_id}.json")

    with pytest.raises(rescore_reviews.RescoreError, match="differs from data/nda_sample.md"):
        rescore_reviews.rescore(directory)


def test_two_reviews_of_one_case_are_refused(tmp_path):
    reviews = _stub_reviews(tmp_path / "tool-1")
    shutil.copy(reviews / "nda.json", reviews / "nda-second.json")

    with pytest.raises(rescore_reviews.RescoreError, match="both reviews of nda"):
        rescore_reviews.rescore(reviews)


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("notes.json", "{}", "neither a captured review nor a plain review named after"),
        ("nda.json", "{not json", "cannot be read as JSON"),
        ("nda.json", '{"clauses": "none"}', "not a plain review JSON"),
        (
            "nda.json",
            '{"schema": "contract-review-eval.captured-review.v1", "state": "completed"}',
            "not a valid captured review",
        ),
    ],
    ids=["unknown-name", "broken-json", "wrong-shape", "broken-capture"],
)
def test_a_file_that_is_not_a_review_is_refused(tmp_path, capsys, name, content, message):
    reviews = tmp_path / "tool-1"
    reviews.mkdir()
    (reviews / name).write_text(content, encoding="utf-8")

    assert rescore_reviews.main([str(reviews)]) == 2
    assert message in capsys.readouterr().err


def test_an_empty_or_missing_directory_is_refused(tmp_path, capsys):
    (tmp_path / "empty").mkdir()

    assert rescore_reviews.main([str(tmp_path / "empty")]) == 2
    assert "holds no *.json review" in capsys.readouterr().err
    assert rescore_reviews.main([str(tmp_path / "absent")]) == 2
    assert "is not a directory" in capsys.readouterr().err


def test_out_may_not_be_a_directory_of_reviews(tmp_path, capsys):
    baseline = _stub_reviews(tmp_path / "tool-1")
    current = _stub_reviews(tmp_path / "tool-2")

    for out in (current, baseline):
        code = rescore_reviews.main([str(current), "--baseline", str(baseline), "--out", str(out)])
        assert code == 2
        assert "--out is a directory of reviews" in capsys.readouterr().err
        assert sorted(path.name for path in out.iterdir()) == ["dpa.json", "nda.json", "saas.json"]


def test_text_that_is_not_utf8_is_an_input_error_and_not_a_regression(tmp_path, capsys):
    current = _stub_reviews(tmp_path / "tool-2")
    unsealed = tmp_path / "run.json"
    shutil.copy(BASELINE_RUN, unsealed)
    _edit(unsealed, lambda run: run.update(label="\ud800"))

    for option in (["--label", "x\udcff"], ["--baseline", str(unsealed)]):
        code = rescore_reviews.main([str(current), *option])
        out, err = capsys.readouterr()
        assert (code, out) == (2, "")
        assert "not valid UTF-8" in err


@pytest.mark.parametrize("name", [rescore_reviews.RUN_FILE, "tool-1.json"])
def test_out_may_not_overwrite_the_stored_baseline(tmp_path, capsys, name):
    stored = _stored_run(tmp_path)
    # Reached through a link, so that comparing the two paths is not enough.
    baseline = tmp_path / "accepted" / name
    baseline.parent.mkdir()
    baseline.symlink_to(stored)
    before = stored.read_bytes()
    current = _stub_reviews(tmp_path / "tool-2")
    _edit(current / "nda.json", lambda review: review["citations"].append(FABRICATED))
    capsys.readouterr()

    code = rescore_reviews.main(
        [str(current), "--baseline", str(baseline), "--out", str(stored.parent)]
    )

    out, err = capsys.readouterr()
    assert (code, out) == (2, "")
    assert "would overwrite the baseline" in err
    assert stored.read_bytes() == before
    assert [path.name for path in stored.parent.iterdir()] == [rescore_reviews.RUN_FILE]


def test_a_directory_without_a_completed_review_is_not_a_baseline(tmp_path, capsys):
    baseline = tmp_path / "tool-1"
    dpa = _stub_captures(baseline, cases=("dpa",))["dpa"]
    failed = dpa.model_copy(update={"state": "truncated", "output": None, "output_sha256": None})
    write_capture(failed, baseline / f"{dpa.capture_id}.json")
    current = _stub_reviews(tmp_path / "tool-2")

    code = rescore_reviews.main([str(current), "--baseline", str(baseline)])

    out, err = capsys.readouterr()
    assert (code, out) == (2, "")
    assert "no scored review to compare with" in err


@pytest.mark.parametrize(
    "change",
    [
        lambda run: run["scores"]["nda"].update(citation_grounding=0.5, hallucination_count=5),
        lambda run: run.update(run_sha256=None),
        lambda run: run.pop("run_sha256"),
        lambda run: run.pop("schema"),
        lambda run: run.update(label="\ud800"),
    ],
    ids=["score", "empty-seal", "no-seal", "no-schema", "not-utf8"],
)
def test_a_stored_run_changed_after_it_was_written_is_refused(tmp_path, capsys, change):
    stored = _stored_run(tmp_path)
    _edit(stored, change)
    current = _stub_reviews(tmp_path / "tool-2")
    capsys.readouterr()

    code = rescore_reviews.main([str(current), "--baseline", str(stored)])

    out, err = capsys.readouterr()
    assert (code, out) == (2, "")
    assert "run_sha256 does not match" in err


def test_an_identity_field_of_the_wrong_kind_is_shown_and_does_not_crash(tmp_path, capsys):
    stored = _stored_run(tmp_path)
    _edit_run(stored, lambda run: run["reviews"]["nda"].update(tool={"adapter_id": ["stub"]}))
    current = _stub_reviews(tmp_path / "tool-2")
    capsys.readouterr()

    assert rescore_reviews.main([str(current), "--baseline", str(stored)]) == 0
    assert "['stub']" in capsys.readouterr().out


# --- the direction of every decision input comes from the policy registry ------------


def test_every_decision_input_of_the_policy_has_a_direction():
    for requirement in REQUIREMENTS:
        assert (
            requirement.comparator == "empty"
            or requirement.comparator in rescore_reviews.HIGHER_IS_BETTER
        ), requirement.requirement_id


def _requirement(metric: str):
    return next(item for item in REQUIREMENTS if item.metric == metric)


@pytest.mark.parametrize(
    ("metric", "before", "after", "change"),
    [
        ("citation_grounding", 0.9, 0.8, "worse"),
        ("citation_grounding", 0.8, 0.9, "better"),
        ("citation_grounding", 1.0, 1.0, "unchanged"),
        ("hallucination_count", 0, 1, "worse"),
        ("hallucination_count", 2, 1, "better"),
        ("risk_duplicate_flags", [], ["indemnity"], "worse"),
        ("risk_duplicate_flags", ["indemnity", "notices"], ["notices"], "better"),
        ("risk_duplicate_flags", ["indemnity"], ["notices"], "changed"),
        ("risk_duplicate_flags", ["indemnity", "notices"], ["notices", "indemnity"], "unchanged"),
    ],
)
def test_a_change_is_worse_in_the_direction_the_requirement_fails(metric, before, after, change):
    assert rescore_reviews._change(_requirement(metric), before, after) == change


def test_an_input_the_baseline_lacks_is_named_and_not_counted_as_a_change(tmp_path, capsys):
    stored = _stored_run(tmp_path)
    _edit_run(stored, lambda run: [scores.pop("citation_short_count") for scores in run["scores"].values()])
    current = _stub_reviews(tmp_path / "tool-2")
    capsys.readouterr()

    code = rescore_reviews.main([str(current), "--baseline", str(stored), "--format", "json"])

    report = _report(capsys)
    assert code == 0
    assert report["status"] == "STABLE"
    short = _input(report, "nda", "citation_short_count")
    assert (short["baseline"], short["change"]) == (None, "not_in_baseline")
    assert _case(report, "nda")["decision"]["change"] == "not_in_baseline"


# --- the documented example is the script's output ----------------------------------


def test_the_documented_report_is_what_the_script_prints(tmp_path, capsys):
    """docs/regression-monitoring.md shows a report; every line of it must be printed."""
    doc = (ROOT / "docs" / "regression-monitoring.md").read_text(encoding="utf-8")
    block = doc.split("```markdown\n", 1)[1].split("```", 1)[0]
    documented = [line for line in block.splitlines() if line.strip()]
    assert len(documented) > 15, "the example block was not found"

    baseline = _stub_reviews(tmp_path / "tool-4.1")
    current = _stub_reviews(tmp_path / "tool-4.2")
    _edit(current / "nda.json", lambda review: review["citations"].append(FABRICATED))
    assert rescore_reviews.main([str(current), "--baseline", str(baseline)]) == 1

    printed = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    missing = [line for line in documented if line not in printed]
    assert not missing, f"docs/regression-monitoring.md shows lines the script does not print: {missing}"
    # The example is the head of the report, in order, up to where the page cuts it off.
    assert printed[: len(documented)] == documented
