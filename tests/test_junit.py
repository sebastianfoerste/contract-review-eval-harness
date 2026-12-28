"""`contract-eval score --format junit`: the release policy as a JUnit XML test report."""

from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from contract_eval import evaluate_review, load_case
from contract_eval.cli import main
from contract_eval.junit import render_junit
from contract_eval.release_certificate import REQUIREMENTS

ROOT = Path(__file__).resolve().parents[1]
STUB = ROOT / "fixtures" / "nda_stub.json"


def _oracle(case_name: str = "nda") -> dict:
    """A review that meets every requirement."""
    gold = load_case(case_name).expected
    return {
        "clauses": [{"clause_type": name, "text": name} for name in gold.clause_types],
        "risk_flags": [
            {"clause_type": name, "severity": severity, "rationale": "restated"}
            for name, severity in gold.risk_flags.items()
        ],
        "citations": [{"quote": gold.clause_anchors[name], "clause_type": name} for name in gold.clause_types],
    }


def _write(path: Path, review: dict) -> Path:
    path.write_text(json.dumps(review), encoding="utf-8")
    return path


def _run(capsys, *argv) -> tuple[int, str, str]:
    try:
        main(["score", *map(str, argv)])
        code = 0
    except SystemExit as exc:
        code = exc.code
    out, err = capsys.readouterr()
    return code, out, err


def _suite(xml: str) -> ET.Element:
    root = ET.fromstring(xml.encode("utf-8"))
    assert root.tag == "testsuites"
    (suite,) = root
    assert suite.tag == "testsuite"
    return suite


def _failures(suite: ET.Element) -> dict[str, tuple[str, str]]:
    return {
        case.attrib["name"]: (case[0].attrib["type"], case[0].attrib["message"])
        for case in suite.iter("testcase")
        if len(case)
    }


def _properties(suite: ET.Element) -> dict[str, str]:
    return {item.attrib["name"]: item.attrib["value"] for item in suite.iter("property")}


def test_one_suite_with_one_case_per_requirement_in_registry_order(capsys):
    _, out, _ = _run(capsys, STUB, "--case", "nda", "--format", "junit")
    suite = _suite(out)

    assert out.startswith('<?xml version="1.0" encoding="utf-8"?>\n<testsuites>')
    assert [case.attrib["name"] for case in suite.iter("testcase")] == [r.requirement_id for r in REQUIREMENTS]
    assert suite.attrib["tests"] == str(len(REQUIREMENTS))
    assert {case.attrib["classname"] for case in suite.iter("testcase")} == {"contract-eval.nda"}


def test_failures_carry_the_code_and_the_class_the_policy_gives_them(capsys):
    _, out, _ = _run(capsys, STUB, "--case", "nda", "--format", "junit")
    _, encoded, _ = _run(capsys, STUB, "--case", "nda", "--format", "json")
    suite, result = _suite(out), json.loads(encoded)

    failures = _failures(suite)
    assert failures["citation.unsupported"] == ("blocker", "unsupported_citation_detected")
    assert failures["risk.severity"] == ("review_item", "risk_severity_mismatch")
    assert "citation.length" not in failures
    # Exactly the codes the sealed result lists, so the two reports cannot disagree.
    by_class = {"blocker": result["blockers"], "review_item": result["review_items"]}
    for failure_class, codes in by_class.items():
        assert [code for kind, code in failures.values() if kind == failure_class] == codes
    assert suite.attrib["failures"] == str(len(failures))
    assert (suite.attrib["errors"], suite.attrib["skipped"]) == ("0", "0")


def test_a_failure_states_the_requirement_the_value_and_the_condition(capsys):
    _, out, _ = _run(capsys, STUB, "--case", "nda", "--format", "junit")
    text = {case.attrib["name"]: case[0].text for case in _suite(out).iter("testcase") if len(case)}

    assert text["citation.unsupported"] == (
        "No citation may be unsupported by the source document.\nhallucination_count: 1\nrequired: zero"
    )
    assert text["risk.severity"].endswith("\nrisk_severity_accuracy: 0.6\nrequired: at least 1.0")


def test_a_list_requirement_names_the_clauses_that_break_it(tmp_path):
    review = _oracle()
    review["citations"] = [c for c in review["citations"] if c["clause_type"] not in ("term", "assignment")]
    result = evaluate_review(_write(tmp_path / "r.json", review), "nda").to_dict()

    (case,) = [c for c in _suite(render_junit(result)).iter("testcase") if c.attrib["name"] == "risk.evidence"]
    # The condition stands apart from the list, where it would read as a third clause.
    assert case[0].text.splitlines()[1:] == ["risk_flags_without_evidence: assignment, term", "required: empty"]


def test_the_suite_names_the_review_and_carries_the_sealed_results_identity(capsys, tmp_path):
    review = _write(tmp_path / "vendor.json", _oracle())
    _, encoded, _ = _run(capsys, review, "--case", "nda", "--format", "json")
    _, out, _ = _run(capsys, review, "--case", "nda", "--format", "junit")
    suite, result = _suite(out), json.loads(encoded)

    assert suite.attrib["name"] == str(review) == result["inputs"]["review_output"]["path"]
    assert _properties(suite) == {
        "case": "nda",
        "policy": result["policy"],
        "decision": "PILOT_ELIGIBLE",
        "alias_mode": "on",
        "comparison_only": "false",
        "result_sha256": result["result_sha256"],
    }


def test_a_review_without_a_file_still_gets_a_suite_name():
    suite = _suite(render_junit(evaluate_review(_oracle(), "nda").to_dict()))
    assert suite.attrib["name"] == "review"


def test_your_own_answer_set_stays_marked_comparison_only(capsys, tmp_path):
    contract = tmp_path / "msa.md"
    contract.write_bytes((ROOT / "data" / "nda_sample.md").read_bytes())
    gold = tmp_path / "msa.json"
    gold.write_bytes((ROOT / "expected" / "nda.json").read_bytes())
    review = _write(tmp_path / "review.json", _oracle())

    code, out, _ = _run(capsys, review, "--contract", contract, "--gold", gold, "--format", "junit")

    assert code == 0
    assert _properties(_suite(out))["comparison_only"] == "true"


def test_a_requirement_the_answer_set_cannot_check_is_skipped_and_not_passed(capsys, tmp_path):
    """Without `clause_anchors` the scorecard says "Not checked: `risk.evidence`"."""
    contract = tmp_path / "msa.md"
    contract.write_bytes((ROOT / "data" / "nda_sample.md").read_bytes())
    gold = json.loads((ROOT / "expected" / "nda.json").read_text(encoding="utf-8"))
    review = _write(tmp_path / "review.json", _oracle())

    def skipped(answer_set: dict) -> tuple[str, list[str]]:
        path = _write(tmp_path / "msa.json", answer_set)
        code, out, _ = _run(capsys, review, "--contract", contract, "--gold", path, "--format", "junit")
        assert code == 0
        suite = _suite(out)
        assert suite.attrib["failures"] == "0"
        return suite.attrib["skipped"], [
            case.attrib["name"] for case in suite.iter("testcase") if case.find("skipped") is not None
        ]

    assert skipped(gold) == ("0", [])
    del gold["clause_anchors"]
    assert skipped(gold) == ("1", ["risk.evidence"])


def test_exit_codes_are_those_of_the_other_formats(capsys, tmp_path):
    good = _write(tmp_path / "good.json", _oracle())
    underrated = _oracle()
    underrated["risk_flags"][0]["severity"] = "low"
    human = _write(tmp_path / "human.json", underrated)
    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")

    for review, extra, expected in [
        (good, (), 0),
        (good, ("--fail-on", "human-review"), 0),
        (human, (), 0),
        (human, ("--fail-on", "human-review"), 1),
        (STUB, (), 1),
        (broken, (), 2),
        (tmp_path / "absent.json", (), 2),
    ]:
        codes = {
            fmt: _run(capsys, review, "--case", "nda", *extra, "--format", fmt)[0]
            for fmt in ("markdown", "json", "junit")
        }
        assert set(codes.values()) == {expected}, (review.name, extra, codes)


def test_an_unmet_review_item_is_a_failure_even_when_the_command_exits_0(capsys, tmp_path):
    underrated = _oracle()
    underrated["risk_flags"][0]["severity"] = "low"
    code, out, _ = _run(capsys, _write(tmp_path / "r.json", underrated), "--case", "nda", "--format", "junit")

    assert code == 0
    assert _failures(_suite(out)) == {"risk.severity": ("review_item", "risk_severity_mismatch")}


def test_unreadable_input_prints_no_report(capsys, tmp_path):
    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    code, out, err = _run(capsys, broken, "--case", "nda", "--format", "junit")
    assert (code, out) == (2, "")
    assert "is not a plain review JSON" in err


def test_markup_in_a_name_is_escaped():
    review = _oracle()
    hostile = 'x"/><script>&\'</script>'
    review["risk_flags"] += [
        {"clause_type": hostile, "severity": severity, "rationale": "x"} for severity in ("low", "high")
    ]
    result = evaluate_review(review, "nda").to_dict()
    result["inputs"]["review_output"]["path"] = f"{hostile}.json"

    xml = render_junit(result)
    suite = _suite(xml)
    assert "<script>" not in xml
    assert suite.attrib["name"] == f"{hostile}.json"
    texts = [case[0].text for case in suite.iter("testcase") if len(case)]
    assert any(hostile in text for text in texts)


def test_characters_xml_cannot_hold_are_replaced():
    # A JSON string may hold a control character or a lone surrogate; XML 1.0 may not.
    review = _oracle()
    name = "nul\u0000 bell\u0007 fffe\ufffe umlaut\u00fc astral\U0001f4c4"
    review["risk_flags"] += [
        {"clause_type": name, "severity": severity, "rationale": "x"} for severity in ("low", "high")
    ]
    result = evaluate_review(review, "nda").to_dict()
    result["inputs"]["review_output"]["path"] = "caf\udce9.json"

    xml = render_junit(result)
    suite = _suite(xml)
    assert xml.isascii(), "a redirect through a console that is not UTF-8 must not break the file"
    assert suite.attrib["name"] == "caf\ufffd.json"
    texts = " ".join(case[0].text for case in suite.iter("testcase") if len(case))
    assert "nul\ufffd bell\ufffd fffe\ufffd umlaut\u00fc astral\U0001f4c4" in texts


def test_out_adds_the_xml_file_only_when_the_format_is_junit(capsys, tmp_path):
    code, printed, err = _run(capsys, STUB, "--case", "nda", "--format", "junit", "--out", tmp_path / "junit")
    assert code == 1
    assert sorted(p.name for p in (tmp_path / "junit").iterdir()) == ["score-nda.json", "score-nda.md", "score-nda.xml"]
    assert (tmp_path / "junit" / "score-nda.xml").read_bytes() == printed.encode("utf-8")
    assert "score-nda.xml" in err

    _run(capsys, STUB, "--case", "nda", "--out", tmp_path / "plain")
    assert sorted(p.name for p in (tmp_path / "plain").iterdir()) == ["score-nda.json", "score-nda.md"]


def test_the_report_is_deterministic(capsys):
    first = _run(capsys, STUB, "--case", "nda", "--format", "junit")[1]
    assert _run(capsys, STUB, "--case", "nda", "--format", "junit")[1] == first


@pytest.mark.skipif(sys.platform != "linux", reason="other systems refuse a file name that is not UTF-8")
@pytest.mark.parametrize("fmt", ["junit", "markdown", "json"])
def test_a_file_name_that_is_not_utf8_is_an_input_error(capsys, tmp_path, fmt):
    review = _write(tmp_path / "caf\udce9.json", _oracle())
    code, out, err = _run(capsys, review, "--case", "nda", "--format", fmt)
    assert code == 2
    assert out == ""
    assert "not valid UTF-8" in err


@pytest.mark.skipif(sys.platform != "linux", reason="other systems refuse a file name that is not UTF-8")
def test_the_message_names_the_file_whose_name_is_not_utf8(capsys, tmp_path):
    review = _write(tmp_path / "review.json", _oracle())
    answers = json.loads((ROOT / "expected" / "nda.json").read_text(encoding="utf-8"))
    gold = _write(tmp_path / "caf\udce9.json", answers)
    code, _, err = _run(capsys, review, "--contract", ROOT / "data" / "nda_sample.md", "--gold", gold)
    assert code == 2
    assert "caf\\udce9.json'" in err
    assert "review.json" not in err
