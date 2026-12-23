"""Render a `contract-eval score` result as a JUnit XML test report.

One suite per review and one test case per requirement of the release policy, so a CI
system that reads JUnit XML lists each unmet requirement by name. The report restates
the result: a case fails exactly when the result carries that requirement's failure
code, and nothing is scored or decided here. `risk.evidence` is skipped when the answer
set anchors no clause, because the scorecard then reports it as not checked.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any

from contract_eval.release_certificate import REQUIREMENTS, Requirement
from contract_eval.scorecard import NOT_CHECKED_REASON, clauses_not_anchored

# The characters XML 1.0 cannot represent, escaped or not. Clause names come from the
# review under test and paths from the file system, so either can hold one.
_NOT_XML = re.compile("[^\t\n\r\u0020-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def _text(value: str) -> str:
    return _NOT_XML.sub("\ufffd", value)


def _condition(requirement: Requirement) -> str:
    if requirement.comparator == "gte":
        return f"at least {requirement.threshold}"
    if requirement.comparator == "lte":
        return f"at most {requirement.threshold}"
    return requirement.comparator


def _failure_text(requirement: Requirement, value: Any) -> str:
    shown = ", ".join(value) if isinstance(value, list) else str(value)
    # The condition has its own line: after a comma it would read as one more clause name.
    return f"{requirement.description}\n{requirement.metric}: {shown}\nrequired: {_condition(requirement)}"


def render_junit(result: dict[str, Any]) -> str:
    """The JUnit XML report of one result, as `ReviewResult.to_dict` returns it.

    The suite is named after the review's path, as the JSON result records it.
    """
    failed = {*result["blockers"], *result["review_items"]}
    not_checked = {"risk.evidence"} if clauses_not_anchored(result["scores"]) else set()
    suites = ET.Element("testsuites")
    suite = ET.SubElement(suites, "testsuite", {
        "name": _text(result["inputs"]["review_output"]["path"] or "review"),
        "tests": str(len(REQUIREMENTS)),
        "failures": str(sum(r.failure_code in failed for r in REQUIREMENTS)),
        "errors": "0",
        "skipped": str(len(not_checked)),
    })
    properties = ET.SubElement(suite, "properties")
    for name, value in (
        ("case", result["case"]),
        ("policy", result["policy"]),
        ("decision", result["decision"]),
        ("alias_mode", result["alias_mode"]),
        ("comparison_only", str(result["comparison_only"]).lower()),
        ("result_sha256", result["result_sha256"]),
    ):
        ET.SubElement(properties, "property", {"name": name, "value": _text(value)})
    for requirement in REQUIREMENTS:
        case = ET.SubElement(suite, "testcase", {
            "classname": _text(f"contract-eval.{result['case']}"),
            "name": requirement.requirement_id,
        })
        if requirement.failure_code in failed:
            failure = ET.SubElement(case, "failure", {
                "type": requirement.failure_class,
                "message": requirement.failure_code,
            })
            failure.text = _text(_failure_text(requirement, result["scores"][requirement.metric]))
        elif requirement.requirement_id in not_checked:
            ET.SubElement(case, "skipped", {"message": NOT_CHECKED_REASON})
    ET.indent(suites)
    # ASCII with character references: standard output may not be UTF-8, and this text
    # stays valid under the declaration whatever encoding it is written in.
    body = ET.tostring(suites, encoding="us-ascii").decode("ascii")
    return f'<?xml version="1.0" encoding="utf-8"?>\n{body}\n'
