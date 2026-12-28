"""The browser playground scores through the CLI's own path and labels findings truthfully."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from contract_eval.cases import ALL_CASES
from contract_eval.cli import score
from contract_eval.redline import DECISION_NOTES
from contract_eval.scorer import normalize_text

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


bridge = _load("playground_score", ROOT / "playground" / "score.py")
site = _load("build_site", ROOT / "scripts" / "build_site.py")
SAMPLES = site.playground_samples()


@pytest.fixture(autouse=True)
def _workdir(tmp_path, monkeypatch):
    monkeypatch.setattr(bridge, "WORKDIR", tmp_path / "bridge")


def _score(review: dict, case: str, aliases: str = "on", name: str = "") -> dict:
    return json.loads(bridge.score_text(json.dumps(review, indent=2), case, aliases, name))


@pytest.mark.parametrize("case", ALL_CASES)
@pytest.mark.parametrize("aliases", ["on", "off"])
def test_bridge_result_is_the_cli_result_for_the_same_file(case, aliases, tmp_path, monkeypatch):
    text = json.dumps(SAMPLES["cases"][case]["reviews"]["stub"], indent=2)
    folder = tmp_path / "cli"
    folder.mkdir()
    (folder / "my-review.json").write_text(text, encoding="utf-8")
    monkeypatch.chdir(folder)
    expected = score(Path("my-review.json"), case=case, alias_mode=aliases)
    monkeypatch.chdir(ROOT)

    payload = json.loads(bridge.score_text(text, case, aliases, "C:\\exports\\my-review.json"))

    assert payload["result"] == expected
    assert payload["result_json"] == json.dumps(expected, indent=2, ensure_ascii=False) + "\n"
    assert payload["result"]["inputs"]["review_output"]["path"] == "my-review.json"


@pytest.mark.parametrize("case", ALL_CASES)
def test_each_example_reaches_its_decision(case):
    reviews = SAMPLES["cases"][case]["reviews"]
    decisions = {name: _score(review, case)["result"]["decision"] for name, review in reviews.items()}
    expected = {
        "stub": "REJECT",
        "grounded": "HUMAN_REVIEW_REQUIRED",
        "answer_key": "PILOT_ELIGIBLE",
        "one_word": "REJECT",
    }
    if case in site.HIDDEN_EXCEPTION:
        expected["hidden_exception"] = "HUMAN_REVIEW_REQUIRED"
    assert decisions == expected


@pytest.mark.parametrize("case", ALL_CASES)
@pytest.mark.parametrize("example", ["stub", "grounded", "answer_key"])
def test_findings_agree_with_the_decision(case, example):
    payload = _score(SAMPLES["cases"][case]["reviews"][example], case)
    result, rows = payload["result"], payload["findings"]
    blockers = [row for row in rows if row["status"] == "blocker"]
    review_keys = {row["key"] for row in rows if row["status"] == "review"}

    # One blocker row per ungrounded citation and one per grounded quote under the floor.
    assert len(blockers) == result["scores"]["hallucination_count"] + result["scores"]["citation_short_count"]
    assert bool(blockers) == bool(result["blockers"])
    assert review_keys == set(result["review_items"])
    assert review_keys <= set(payload["requirements"])


def test_a_short_quote_is_a_blocker_finding_and_an_unquoted_flag_a_review_finding():
    review = json.loads(json.dumps(SAMPLES["cases"]["nda"]["reviews"]["answer_key"]))
    # Every flag keeps its anchor quote except the first, which is cut to one word.
    flagged = review["risk_flags"][0]["clause_type"]
    for citation in review["citations"]:
        if citation["clause_type"] == flagged:
            citation["quote"] = citation["quote"].split()[0]
    payload = _score(review, "nda")
    result, rows = payload["result"], payload["findings"]

    assert result["decision"] == "REJECT"
    assert result["blockers"] == ["degenerate_citation_detected"]
    assert "risk_flag_without_evidence" in result["review_items"]
    short = [row for row in rows if row["key"] == "degenerate_citation_detected"]
    assert [row["status"] for row in short] == ["blocker"]
    assert short[0]["span"] is not None
    unquoted = [row for row in rows if row["key"] == "risk_flag_without_evidence"]
    assert [row["label"] for row in unquoted] == [flagged]
    assert payload["note"].startswith("Every citation is an exact span of the contract, but")


@pytest.mark.parametrize("case", ALL_CASES)
def test_highlighted_spans_are_the_quoted_text(case):
    payload = _score(SAMPLES["cases"][case]["reviews"]["stub"], case)
    contract = SAMPLES["cases"][case]["contract"]
    grounded = [row for row in payload["findings"] if row["key"] == "citation_grounded"]
    assert grounded
    for row in grounded:
        start, end = row["span"]
        assert normalize_text(contract[start:end]) == normalize_text(row["label"].strip("“”"))


def test_a_review_without_citations_is_named_as_such():
    review = {"clauses": [], "risk_flags": [], "citations": []}
    payload = _score(review, "nda")
    assert payload["result"]["decision"] == "REJECT"
    assert [row["label"] for row in payload["findings"] if row["status"] == "blocker"] == ["The review cites nothing"]


def test_invalid_review_returns_the_cli_message_and_no_traceback():
    payload = json.loads(bridge.score_text('{"clauses": []}', "nda", "on", ""))
    assert set(payload) == {"error"}
    assert payload["error"].startswith("review.json is not a plain review JSON")
    assert "Traceback" not in payload["error"]


def test_site_build_with_a_wheel_adds_the_playground(tmp_path):
    wheel = tmp_path / "contract_eval-9.9.9-py3-none-any.whl"
    wheel.write_bytes(b"wheel")
    written = site.build(tmp_path / "site", wheel=wheel)
    playground = tmp_path / "site" / "playground"

    page = (playground / "index.html").read_text(encoding="utf-8")
    assert site.WHEEL_MARKER not in page
    assert f'data-wheel="{wheel.name}"' in page
    assert (playground / wheel.name).read_bytes() == b"wheel"
    for name in (*site.PLAYGROUND_FILES, "samples.json"):
        assert playground / name in written
    assert 'href="playground/"' in (tmp_path / "site" / "index.html").read_text(encoding="utf-8")


def test_site_build_without_a_wheel_leaves_the_playground_out(tmp_path):
    site.build(tmp_path)
    assert not (tmp_path / "playground").exists()
    assert "playground/" not in (tmp_path / "index.html").read_text(encoding="utf-8")


def test_the_page_renders_the_scorecard_rows_in_the_scorecard_order():
    """`scoreRows` in app.mjs is the Python scorecard table, label for label."""
    import re

    from contract_eval.scorecard import render_score

    app = (ROOT / "playground" / "app.mjs").read_text(encoding="utf-8")
    body = app[app.index("function scoreRows(s) {"):]
    body = body[: body.index("\n}\n")]
    page_labels = re.findall(r'^\s*\["([^"]+)",', body, flags=re.MULTILINE)

    result = _score(SAMPLES["cases"]["nda"]["reviews"]["stub"], "nda")["result"]
    markdown = render_score(result)
    table = markdown[markdown.index("## Scores") :]
    next_heading = table.find("\n## ", 1)
    table = table if next_heading == -1 else table[:next_heading]
    python_labels = [
        line.split("|")[1].strip()
        for line in table.splitlines()
        if line.startswith("| ") and not line.startswith("| Dimension")
    ]

    assert page_labels == python_labels
    assert "Short citations" in page_labels and "Risk flags without evidence" in page_labels


@pytest.mark.parametrize("case", ALL_CASES)
def test_the_one_word_review_passed_policy_v2_and_fails_the_current_policy(case):
    payload = _score(SAMPLES["cases"][case]["reviews"]["one_word"], case)
    policies = {row["policy"]: row for row in payload["policies"]}
    assert policies["v2"]["decision"] == "PILOT_ELIGIBLE"
    assert policies["v2"]["blockers"] == [] and policies["v2"]["review_items"] == []
    current = payload["policies"][-1]
    assert current["policy"] == "v2.1"
    assert current["decision"] == payload["result"]["decision"] == "REJECT"
    assert "degenerate_citation_detected" in current["blockers"]


@pytest.mark.parametrize("case", ALL_CASES)
@pytest.mark.parametrize("example", ["stub", "grounded", "answer_key"])
def test_the_policy_comparison_ends_with_the_decision_the_result_records(case, example):
    payload = _score(SAMPLES["cases"][case]["reviews"][example], case)
    current = payload["policies"][-1]
    assert current["decision"] == payload["result"]["decision"]
    assert current["blockers"] == payload["result"]["blockers"]
    assert current["review_items"] == payload["result"]["review_items"]


@pytest.mark.parametrize("case", sorted(site.HIDDEN_EXCEPTION))
def test_a_hidden_exception_is_a_diagnostic_finding_on_its_quote(case):
    spec = site.HIDDEN_EXCEPTION[case]
    payload = _score(SAMPLES["cases"][case]["reviews"]["hidden_exception"], case)
    notes = [row for row in payload["findings"] if row["key"] == "quote_omits_qualifier"]
    hidden = [row for row in notes if row["label"].strip("“”") == spec["quote"]]
    assert len(hidden) == 1
    assert hidden[0]["status"] == "note" and hidden[0]["span"] is not None
    # The quote itself passes every citation rule; only the severity call is caught.
    assert payload["result"]["blockers"] == []
    assert payload["result"]["review_items"] == ["risk_severity_mismatch"]


def test_the_hidden_exception_quote_is_verbatim_and_long_enough():
    from contract_eval.scorer import MIN_QUOTE_WORDS, grounded_span, quote_word_count

    for case, spec in site.HIDDEN_EXCEPTION.items():
        contract = SAMPLES["cases"][case]["contract"]
        assert grounded_span(contract, spec["quote"]) is not None
        assert quote_word_count(spec["quote"]) >= MIN_QUOTE_WORDS


def test_quote_notes_never_change_the_decision_or_the_export():
    review = SAMPLES["cases"]["nda"]["reviews"]["hidden_exception"]
    payload = _score(review, "nda")
    assert "quote_omits_qualifier" not in payload["result"]["review_items"]
    assert "quote_omits_qualifier" not in json.dumps(payload["result"])


def test_redline_examples_reach_their_decisions():
    examples = SAMPLES["cases"]["nda"]["redlines"]["examples"]
    decisions = {
        name: json.loads(bridge.redline_text(json.dumps(example), "nda"))["result"]["decision"]
        for name, example in examples.items()
    }
    assert decisions == {"gold": "SURGICAL", "heavy": "NEEDS_EDIT", "risk_open": "RISK_OPEN"}
    assert SAMPLES["cases"]["nda"]["redlines"]["status"] == "reviewed"
    assert SAMPLES["cases"]["saas"]["redlines"] is None


def test_the_bench_names_a_clause_that_was_redlined_twice():
    edits = json.loads(json.dumps(SAMPLES["cases"]["nda"]["redlines"]["examples"]["gold"]))
    edits["redlines"].append(next(e for e in edits["redlines"] if e["clause_type"] == "notices"))
    result = json.loads(bridge.redline_text(json.dumps(edits), "nda"))["result"]
    assert result["decision"] == "NEEDS_EDIT"
    # No row of the table carries this issue, so the page has to read it from the summary.
    assert not any(clause["issues"] for clause in result["clauses"])
    assert result["summary"]["duplicate_redlines"] == ["notices"]
    assert "s.duplicate_redlines" in (ROOT / "playground" / "app.mjs").read_text(encoding="utf-8")


def test_the_bench_explains_each_decision_as_the_scorecard_does():
    page = (ROOT / "playground" / "app.mjs").read_text(encoding="utf-8")
    for decision, note in DECISION_NOTES.items():
        assert f'{decision}: "{note}"' in page


def test_redline_errors_are_messages_without_tracebacks():
    assert json.loads(bridge.redline_text('{"redlines": []}', "saas")) == {
        "error": "No gold redlines exist for the saas contract yet."
    }
    error = json.loads(bridge.redline_text('{"clauses": []}', "nda"))["error"]
    assert error.startswith('The redlines must be a JSON object with a "redlines" list')
    assert "Traceback" not in error


def test_the_page_offers_every_example_the_samples_carry():
    page = (ROOT / "playground" / "index.html").read_text(encoding="utf-8")
    names = {name for info in SAMPLES["cases"].values() for name in info["reviews"]}
    for name in names:
        assert f'<option value="{name}">' in page
    for name in SAMPLES["cases"]["nda"]["redlines"]["examples"]:
        assert f'<option value="{name}">' in page


@pytest.mark.parametrize("case", ALL_CASES)
def test_the_page_gets_the_severity_direction_counts_the_scorecard_prints(case):
    payload = _score(SAMPLES["cases"][case]["reviews"]["stub"], case)
    counts = payload["severity_direction"]
    assert counts["under_calls"] > 0, "every stub under-rates a risk"
    assert f"| Severity under-calls | {counts['under_calls']} |" in payload["markdown"]
    assert f"| Severity over-calls | {counts['over_calls']} |" in payload["markdown"]
    app = (ROOT / "playground" / "app.mjs").read_text(encoding="utf-8")
    assert "String(direction.under_calls)" in app and "String(direction.over_calls)" in app
