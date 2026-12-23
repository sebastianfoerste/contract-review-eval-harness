"""The leaderboard is derived from committed outputs by the production scorer, not typed."""

import importlib.util
import json
import shutil
from pathlib import Path

import pytest

from contract_eval import ReviewOutput, load_case, score_review
from contract_eval.capture import read_capture
from contract_eval.cases import ALL_CASES

ROOT = Path(__file__).resolve().parents[1]


def _load_script():
    spec = importlib.util.spec_from_file_location("build_leaderboard", ROOT / "scripts" / "build_leaderboard.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


leaderboard = _load_script()


@pytest.fixture(scope="module")
def payload():
    return leaderboard.build(ROOT)


def _row(payload, tool):
    matches = [row for row in payload["rows"] if row["tool"] == tool]
    assert len(matches) == 1, f"expected one row for {tool!r}"
    return matches[0]


def test_captured_row_reproduces_score_review(payload):
    capture = read_capture(ROOT / "examples" / "captures" / "legacy-nda-2026-09-01.json")
    case = load_case("nda", root=ROOT)
    expected = score_review(case.source_text, case.expected, capture.output, alias_mode="on")

    row = _row(payload, "claude-opus-5")
    nda = next(item for item in row["per_case"] if item["case"] == "nda")
    for name, value in nda["scores"].items():
        assert value == expected[name], name
    # The capture is the manifest's raw output imported, so it joins that row rather
    # than counting the same generation twice.
    assert nda["origin"]["capture_ids"] == ["legacy-nda-2026-09-01"]
    assert row["date"] == "2026-09-01"
    assert row["metrics"]["clause_f1"] == pytest.approx(
        sum(item["scores"]["clause_f1"] for item in row["per_case"]) / len(row["per_case"])
    )


def test_stub_baseline_row_is_present_and_rescored(payload):
    row = _row(payload, leaderboard.STUB_LABEL)
    assert row["kind"] == "baseline"
    assert row["cases"] == sorted(ALL_CASES)
    case = load_case("saas", root=ROOT)
    review = ReviewOutput.model_validate_json((ROOT / "fixtures" / "saas_stub.json").read_bytes())
    expected = score_review(case.source_text, case.expected, review, alias_mode="on")
    saas = next(item for item in row["per_case"] if item["case"] == "saas")
    assert saas["scores"]["citation_grounding"] == expected["citation_grounding"]
    # The stub carries a fabricated citation on purpose, so it can never be eligible.
    assert row["metrics"]["hallucination_count"] > 0
    assert row["verdict"] == "REJECT"


def test_verdict_is_the_worst_case_decision(payload):
    for row in payload["rows"]:
        decisions = [item["decision"] for item in row["per_case"]]
        worst = next(str(v) for v in leaderboard.VERDICT_ORDER if str(v) in decisions)
        assert row["verdict"] == worst


def test_unrecorded_cost_and_latency_are_null_not_zero(payload):
    for row in payload["rows"]:
        assert row["cost_usd"] is None
        assert row["latency_ms"] is None
    markdown = leaderboard.render_markdown(payload)
    assert "| n/a | n/a |" in markdown


def test_harness_names_the_scoring_version_for_every_row(payload):
    # The 2026-09-01 output predates 0.7.0rc1; the column must not read as its origin.
    assert {row["harness_version"] for row in payload["rows"]} == {leaderboard.harness_version(ROOT)}
    markdown = leaderboard.render_markdown(payload)
    assert "Harness is the scorer version that" in markdown
    assert "it is not the version that produced the output" in markdown


def test_ordering_and_bytes_are_deterministic(payload):
    again = leaderboard.build(ROOT)
    assert leaderboard.render_json(again) == leaderboard.render_json(payload)
    assert leaderboard.render_markdown(again) == leaderboard.render_markdown(payload)
    assert payload["rows"] == sorted(payload["rows"], key=leaderboard._sort_key)
    # Best verdict first: a rejected row never ranks above one the policy did not reject.
    ranks = [leaderboard.VERDICT_ORDER.index(leaderboard.Verdict(row["verdict"])) for row in payload["rows"]]
    assert ranks == sorted(ranks, reverse=True)


def _copy_committed(tmp_path: Path) -> Path:
    for rel in leaderboard.OUTPUTS:
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, target)
    return tmp_path


def test_check_passes_on_the_committed_files(tmp_path, capsys):
    out = _copy_committed(tmp_path)
    assert leaderboard.main(["--check", "--out", str(out)]) == 0
    assert "check passed" in capsys.readouterr().out


def test_check_fails_after_tampering(tmp_path, capsys):
    out = _copy_committed(tmp_path)
    tampered = out / leaderboard.OUTPUT_JSON
    data = json.loads(tampered.read_text(encoding="utf-8"))
    data["rows"][0]["metrics"]["clause_f1"] = 1.0
    tampered.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    assert leaderboard.main(["--check", "--out", str(out)]) == 1
    assert f"{leaderboard.OUTPUT_JSON}: differs" in capsys.readouterr().out


def test_check_fails_when_a_file_is_missing(tmp_path):
    out = _copy_committed(tmp_path)
    (out / leaderboard.OUTPUT_MARKDOWN).unlink()
    assert leaderboard.check(out) == [f"{leaderboard.OUTPUT_MARKDOWN}: missing"]


def test_a_raw_output_that_no_longer_matches_its_manifest_is_refused(tmp_path):
    root = tmp_path / "repo"
    for name in ("data", "expected", "fixtures", "examples/raw-output", "examples/captures"):
        shutil.copytree(ROOT / name, root / name)
    shutil.copyfile(ROOT / "pyproject.toml", root / "pyproject.toml")
    raw = root / "examples" / "raw-output" / "nda-claude-opus-5-2026-09-01.json"
    raw.write_bytes(raw.read_bytes().replace(b"perpetuity", b"perpetuity!", 1))

    with pytest.raises(leaderboard.LeaderboardError, match="MANIFEST"):
        leaderboard.build(root)


def test_a_capture_records_cost_and_latency_into_its_own_row(tmp_path):
    from contract_eval.capture import CostEstimate, TokenPrices, text_sha256, write_capture

    root = tmp_path / "repo"
    for name in ("data", "expected", "fixtures", "examples/raw-output", "examples/captures"):
        shutil.copytree(ROOT / name, root / name)
    shutil.copyfile(ROOT / "pyproject.toml", root / "pyproject.toml")
    capture = read_capture(root / "examples" / "captures" / "legacy-nda-2026-09-01.json")
    # Different raw bytes, so the capture is its own run rather than a manifest entry.
    raw = capture.response.raw_text + "\n"
    prices = TokenPrices(usd_per_million_input_tokens=3.0, usd_per_million_output_tokens=15.0)
    measured = capture.model_copy(update={
        "capture_id": "measured-nda",
        "run_id": "measured-run",
        "response": capture.response.model_copy(update={"raw_text": raw, "raw_text_sha256": text_sha256(raw)}),
        "latency_seconds": 2.5,
        "cost": CostEstimate(prices=prices, input_tokens=1000, output_tokens=2000, estimated_cost=0.033),
    }).sealed()
    write_capture(measured, root / "examples" / "captures" / "measured-nda.json")

    rows = [row for row in leaderboard.build(root)["rows"] if row["per_case"][0]["origin"].get("capture_id") == "measured-nda"]

    assert len(rows) == 1
    assert (rows[0]["cost_usd"], rows[0]["latency_ms"]) == (0.033, 2500.0)
    assert "| 0.0330 | 2500 |" in leaderboard.render_markdown(leaderboard.build(root))


# --- Attempts by capture state ---------------------------------------------------------


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    for name in ("data", "expected", "fixtures", "examples/raw-output", "examples/captures"):
        shutil.copytree(ROOT / name, root / name)
    shutil.copyfile(ROOT / "pyproject.toml", root / "pyproject.toml")
    return root


def _add_capture(root: Path, capture_id: str, run_id: str, state: str = "completed", at: str = "2026-10-01T10:00:00.000+00:00"):
    """A capture of `run_id` in `state`, sealed and written where the leaderboard reads."""
    from contract_eval.capture import CaptureError, ProviderRequest, ProviderResponse, text_sha256, write_capture

    legacy = read_capture(ROOT / "examples" / "captures" / "legacy-nda-2026-09-01.json")
    # Different raw bytes from the manifest's, so the capture belongs to its own run.
    raw = f"{legacy.response.raw_text}\n{capture_id}"
    request = ProviderRequest(model="model-x", max_output_tokens=10, prompt="p", prompt_sha256=text_sha256("p"))
    response = ProviderResponse(raw_text=raw, raw_text_sha256=text_sha256(raw))
    changes = {
        "capture_id": capture_id, "run_id": run_id, "origin": "live", "state": state,
        "adapter_id": "openai-compatible:model-x@http://localhost", "started_at": at, "completed_at": at,
        "request": request, "response": response,
    }
    if state != "completed":
        changes |= {"output": None, "output_sha256": None, "error": CaptureError(kind=state, message=state)}
    if state in ("started", "configuration_error", "provider_error", "interrupted"):
        # The runner records the request only once the provider has answered.
        changes |= {"request": None, "response": ProviderResponse()}
    if state in ("started", "received"):
        changes |= {"completed_at": None, "error": None}
    return write_capture(legacy.model_copy(update=changes), root / "examples" / "captures" / f"{capture_id}.json")


def _model_rows(payload, tool="model-x"):
    return [row for row in payload["rows"] if row["tool"] == tool]


def test_a_row_counts_the_attempts_that_failed_beside_the_one_it_scores(repo):
    _add_capture(repo, "ok", "run-a")
    _add_capture(repo, "cut", "run-a", "truncated")
    _add_capture(repo, "down", "run-a", "provider_error")

    payload = leaderboard.build(repo)
    (row,) = _model_rows(payload)

    assert row["cases"] == ["nda"], "only the completed capture is scored"
    assert row["attempts"]["run_ids"] == ["run-a"]
    assert (row["attempts"]["completed"], row["attempts"]["attempted"]) == (1, 3)
    assert row["attempts"]["incomplete"] is True
    assert row["attempts"]["by_state"] == {
        "started": 0, "configuration_error": 0, "provider_error": 1, "received": 0,
        "truncated": 1, "parse_error": 0, "interrupted": 0, "completed": 1,
    }
    markdown = leaderboard.render_markdown(payload)
    assert "| model-x | captured | 2026-10-01 | 0.7.0rc1 | 1/3 † |" in markdown
    assert "| `run-a` | openai-compatible:model-x@http://localhost | 2026-10-01 | model-x | 3 | 1 | provider_error 1, truncated 1 | 0 |" in markdown


@pytest.mark.parametrize(
    "state",
    ["started", "configuration_error", "provider_error", "received", "truncated", "parse_error", "interrupted"],
)
def test_every_state_but_completed_marks_the_row_and_is_never_scored(repo, state):
    _add_capture(repo, "ok", "run-a")
    before = leaderboard.build(repo)
    _add_capture(repo, "other", "run-a", state)
    after = leaderboard.build(repo)

    (row,), (unmarked,) = _model_rows(after), _model_rows(before)
    assert unmarked["attempts"]["incomplete"] is False
    assert row["attempts"]["by_state"][state] == 1
    assert row["attempts"]["incomplete"] is True
    assert {**row, "attempts": None} == {**unmarked, "attempts": None}, "a failed attempt moves no score"


def test_a_run_with_no_completed_capture_has_no_row_and_is_still_accounted_for(repo):
    _add_capture(repo, "down", "run-dead", "provider_error")
    _add_capture(repo, "cut", "run-dead", "truncated", at="2026-10-02T10:00:00.000+00:00")

    payload = leaderboard.build(repo)

    assert _model_rows(payload) == []
    dead = next(run for run in payload["capture_runs"] if run["run_id"] == "run-dead")
    assert (dead["completed"], dead["attempted"], dead["incomplete"]) == (0, 2, True)
    assert dead["dates"] == ["2026-10-01", "2026-10-02"]
    markdown = leaderboard.render_markdown(payload)
    assert (
        "| `run-dead` | openai-compatible:model-x@http://localhost | 2026-10-01, 2026-10-02 | none | 2 | 0 "
        "| provider_error 1, truncated 1 | 0 |"
    ) in markdown


def test_both_rows_of_a_run_that_crosses_midnight_utc_show_the_whole_run(repo):
    _add_capture(repo, "before", "run-night", at="2026-10-01T23:59:00.000+00:00")
    _add_capture(repo, "cut", "run-night", "truncated", at="2026-10-01T23:59:30.000+00:00")
    _add_capture(repo, "after", "run-night", at="2026-10-02T00:01:00.000+00:00")

    payload = leaderboard.build(repo)
    rows = _model_rows(payload)

    assert sorted(row["date"] for row in rows) == ["2026-10-01", "2026-10-02"]
    assert rows[0]["attempts"] == rows[1]["attempts"]
    assert (rows[0]["attempts"]["completed"], rows[0]["attempts"]["attempted"]) == (2, 3)
    assert [run["run_id"] for run in payload["capture_runs"]].count("run-night") == 1


def test_two_runs_of_one_model_on_one_day_keep_separate_counts(repo):
    _add_capture(repo, "a-ok", "run-a")
    _add_capture(repo, "b-ok", "run-b")
    _add_capture(repo, "b-cut", "run-b", "truncated")

    counts = {
        row["attempts"]["run_ids"][0]: (row["attempts"]["completed"], row["attempts"]["attempted"])
        for row in _model_rows(leaderboard.build(repo))
    }
    assert counts == {"run-a": (1, 1), "run-b": (1, 2)}


def test_the_manifest_row_counts_the_run_its_outputs_were_captured_in(payload, repo):
    committed = _row(payload, "claude-opus-5")
    assert (committed["attempts"]["completed"], committed["attempts"]["attempted"]) == (3, 3)
    assert committed["attempts"]["incomplete"] is False
    assert "| claude-opus-5 | captured | 2026-09-01 | 0.7.0rc1 | 3/3 |" in leaderboard.render_markdown(payload)

    _add_capture(repo, "down", "legacy-2026-09-01", "provider_error")
    row = _row(leaderboard.build(repo), "claude-opus-5")
    assert (row["attempts"]["completed"], row["attempts"]["attempted"]) == (3, 4)
    assert row["metrics"] == committed["metrics"]


def test_imported_captures_are_disclosed_because_a_failed_attempt_left_no_record(payload, repo, report, tmp_path):
    assert _row(payload, "claude-opus-5")["attempts"]["imported"] == 3
    markdown = leaderboard.render_markdown(payload)
    assert "| `legacy-2026-09-01` | live | 2026-09-01 | claude-opus-5 | 3 | 3 | none | 3 |" in markdown
    assert "may have left no\nrecord" in markdown

    root = _report_repo(repo)
    _add_capture(root, "cut", "legacy-2026-09-01", "truncated")
    built = report.build(tmp_path / "out", root)
    assert (built["attempts"]["imported"], built["attempts"]["attempted"]) == (3, 4)
    assert "Captures imported after the run from preserved output: 3." in report.render(built)
    live_only = {**built, "attempts": {**built["attempts"], "imported": 0}}
    assert "imported after the run" not in report.render(live_only)


def test_a_row_without_captures_shows_no_count(payload, repo):
    assert _row(payload, leaderboard.STUB_LABEL)["attempts"] is None
    assert f"| {leaderboard.STUB_LABEL} | baseline | n/a | 0.7.0rc1 | n/a |" in leaderboard.render_markdown(payload)

    for path in (repo / "examples" / "captures").glob("*.json"):
        path.unlink()
    without = leaderboard.build(repo)
    assert _row(without, "claude-opus-5")["attempts"] is None
    assert without["capture_runs"] == []
    assert "No capture is committed." in leaderboard.render_markdown(without)


def test_a_row_with_a_case_no_capture_records_shows_no_count(repo):
    # Two captures for a row of three outputs: 2/2 would hide the unrecorded third.
    (repo / "examples" / "captures" / "legacy-dpa-2026-09-01.json").unlink()
    payload = leaderboard.build(repo)

    row = _row(payload, "claude-opus-5")
    assert row["cases"] == ["dpa", "nda", "saas"]
    assert row["attempts"] is None
    (run,) = payload["capture_runs"]
    assert (run["completed"], run["attempted"], run["rows"]) == (2, 2, ["claude-opus-5"])


def test_a_known_failure_marks_the_row_even_when_a_case_has_no_capture(repo):
    (repo / "examples" / "captures" / "legacy-dpa-2026-09-01.json").unlink()
    _add_capture(repo, "down", "legacy-2026-09-01", "provider_error")
    payload = leaderboard.build(repo)

    row = _row(payload, "claude-opus-5")
    assert (row["attempts"]["completed"], row["attempts"]["attempted"]) == (2, 3)
    assert f"| 2/3 {leaderboard.INCOMPLETE_MARK} |" in leaderboard.render_markdown(payload)


def test_a_failed_attempt_that_was_edited_is_refused(repo):
    path = _add_capture(repo, "down", "run-a", "provider_error")
    path.write_text(path.read_text(encoding="utf-8").replace('"provider_error"', '"interrupted"'), encoding="utf-8")

    with pytest.raises(leaderboard.LeaderboardError, match="capture_integrity_mismatch"):
        leaderboard.build(repo)


def test_attempts_written_by_the_capture_runner_are_counted(repo):
    from contract_eval.capture import ProviderRequest, ProviderResponse, text_sha256
    from contract_eval.capture_runner import CaptureFailure, capture_attempt

    review = (repo / "fixtures" / "nda_stub.json").read_text(encoding="utf-8")

    class Adapter:
        def __init__(self, stop_reason=None, error=None):
            self.stop_reason, self.error = stop_reason, error

        def capture(self, source_text, case):
            if self.error:
                raise self.error
            request = ProviderRequest(model="model-x", max_output_tokens=10, prompt="p", prompt_sha256=text_sha256("p"))
            response = ProviderResponse(raw_text=review, raw_text_sha256=text_sha256(review), stop_reason=self.stop_reason)
            return request, response, review

    def attempt(adapter):
        return capture_attempt(
            adapter, case="nda", run_id="run-live", out_dir=repo / "examples" / "captures",
            origin="live", adapter_id="model-x", root=repo,
        )

    attempt(Adapter())
    with pytest.raises(CaptureFailure):
        attempt(Adapter(stop_reason="max_tokens"))
    with pytest.raises(CaptureFailure):
        attempt(Adapter(error=RuntimeError("503")))

    payload = leaderboard.build(repo)
    run = next(run for run in payload["capture_runs"] if run["run_id"] == "run-live")
    assert (run["attempted"], run["completed"]) == (3, 1)
    assert (run["by_state"]["truncated"], run["by_state"]["provider_error"]) == (1, 1)


def test_a_pipe_in_a_recorded_name_cannot_split_a_table_cell(repo):
    _add_capture(repo, "down", "run|a", "provider_error")
    markdown = leaderboard.render_markdown(leaderboard.build(repo))
    line = next(line for line in markdown.splitlines() if line.startswith("| `run"))
    assert "run\\|a" in line


# --- The live-run report counts the same way -------------------------------------------


@pytest.fixture
def report(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import generate_live_run_report

    return generate_live_run_report


def _report_repo(root: Path) -> Path:
    (root / "robustness").mkdir()
    shutil.copyfile(ROOT / "robustness" / "replay-spec.v1.json", root / "robustness" / "replay-spec.v1.json")
    return root


def test_the_live_run_report_counts_the_runs_failed_attempts(repo, report, tmp_path):
    root = _report_repo(repo)
    complete = report.build(tmp_path / "complete", root)
    assert complete["attempts"]["run_ids"] == ["legacy-2026-09-01"]
    assert (complete["attempts"]["completed"], complete["attempts"]["attempted"]) == (3, 3)
    assert "- Completed captures: 3 of 3 attempts\n" in report.render(complete)

    _add_capture(root, "cut", "legacy-2026-09-01", "truncated")
    _add_capture(root, "other-run", "run-b", "provider_error")
    partial = report.build(tmp_path / "partial", root)

    assert (partial["attempts"]["completed"], partial["attempts"]["attempted"]) == (3, 4)
    assert partial["attempts"]["by_state"]["truncated"] == 1
    assert partial["attempts"]["by_state"]["provider_error"] == 0, "another run's attempt is not this run's"
    assert partial["rows"] == complete["rows"], "a failed attempt is never scored"
    markdown = report.render(partial)
    assert "- Completed captures: 3 of 4 attempts, so 1 did not complete\n" in markdown
    assert "| truncated | 1 |" in markdown


def test_the_live_run_report_refuses_an_edited_failed_attempt(repo, report, tmp_path):
    root = _report_repo(repo)
    path = _add_capture(root, "cut", "legacy-2026-09-01", "truncated")
    path.write_text(path.read_text(encoding="utf-8").replace('"truncated"', '"parse_error"'), encoding="utf-8")

    with pytest.raises(report.ReplayError, match="capture_integrity_mismatch"):
        report.build(tmp_path / "out", root)
