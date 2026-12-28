"""Re-score a directory of saved reviews offline and flag score drift against a baseline.

A new model or tool version is a new reviewer. Its saved reviews of the bundled
contracts are scored again here by the production scorer and compared with the reviews
of the version before it, so a change of version shows as a change of score before
anyone relies on the new one.

    python scripts/rescore_reviews.py reviews/tool-4.1 --out build/monitor/tool-4.1
    python scripts/rescore_reviews.py reviews/tool-4.2 --baseline reviews/tool-4.1
    python scripts/rescore_reviews.py reviews/tool-4.2 \
        --baseline build/monitor/tool-4.1/rescored-run.json

A directory holds its reviews as `*.json` files of two kinds, at most one scoreable
review per bundled case:

    captured review   the envelope `capture_attempt` writes. It is verified before
                      anything is scored, and its case and the tool's identity are
                      read from it. An attempt that did not complete is counted and
                      never scored.
    plain review      what `contract-eval score` takes, named after its case:
                      nda.json, nda-<anything>.json or nda_<anything>.json

Every review is scored against the contract and the answer set in this checkout, with
the declared clause aliases on, as the release policy scores. Both sides of a
comparison are therefore measured against the same answers. `contract-eval
score-output` does the opposite: it reproduces a capture's historical number against
the answers embedded in the capture.

Drift is measured on the inputs of the release decision. The policy registry names
them and says which direction is worse, so a requirement added there is monitored
without a change here.

Exit status: 0 no regression, 1 a regression (with `--fail-on drift`, any change),
2 an input that cannot be read, trusted or compared.

Nothing here records when it ran, so the same inputs produce the same bytes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pydantic import ValidationError  # noqa: E402

from contract_eval import decide, evaluate_review, load_case  # noqa: E402
from contract_eval.capture import (  # noqa: E402
    CAPTURE_SCHEMA,
    CapturedReview,
    canonical_sha256,
    text_sha256,
)
from contract_eval.cases import ALL_CASES  # noqa: E402
from contract_eval.provenance import run_provenance  # noqa: E402
from contract_eval.release_certificate import POLICY_ID, REQUIREMENTS, Requirement  # noqa: E402
from contract_eval.replay import verify_capture  # noqa: E402

RUN_SCHEMA = "contract-review-eval.rescored-run.v1"
DRIFT_SCHEMA = "contract-review-eval.review-drift.v1"
RUN_FILE = "rescored-run.json"
REPORT_JSON = "drift-report.json"
REPORT_MARKDOWN = "drift-report.md"
ALIAS_MODE = "on"

# For a numeric input of the release decision, whether a higher value is the better
# one. An `empty` requirement holds a list and is compared by its length instead. A
# comparator missing here stops the comparison rather than being skipped.
HIGHER_IS_BETTER: dict[str, bool] = {"gte": True, "lte": False, "zero": False}

# The release decisions, best first.
DECISION_RANK: dict[str, int] = {"PILOT_ELIGIBLE": 0, "HUMAN_REVIEW_REQUIRED": 1, "REJECT": 2}

# What a capture records about the tool that wrote the review.
IDENTITY_FIELDS: tuple[str, ...] = (
    "adapter_id",
    "requested_model",
    "returned_model",
    "effort",
    "prompt_version",
    "parser_version",
)


class RescoreError(ValueError):
    """A review, a capture or a baseline cannot be read, trusted or compared."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def case_of(stem: str) -> str | None:
    """The bundled case a plain review file is named after, or None."""
    matches = [
        case
        for case in ALL_CASES
        if stem == case or stem.startswith((f"{case}-", f"{case}_", f"{case}."))
    ]
    return max(matches, key=len) if matches else None


def _tool_identity(capture: CapturedReview) -> dict[str, str | None]:
    request = capture.request
    return {
        "adapter_id": capture.adapter_id,
        "requested_model": request.model if request else None,
        "returned_model": capture.response.returned_model,
        "effort": request.effort if request else None,
        "prompt_version": capture.prompt_version,
        "parser_version": capture.parser_version,
    }


def _score_file(path: Path, root: Path) -> tuple[str, dict[str, Any], dict[str, Any] | None]:
    """One file's case, its record, and its scores (None for an attempt without a review)."""
    name = path.name
    try:
        data = path.read_bytes()
        document = json.loads(data)
    except (OSError, ValueError) as exc:
        raise RescoreError(f"{name}: cannot be read as JSON: {exc}") from exc
    record: dict[str, Any] = {"path": name, "sha256": _sha256(data)}

    if isinstance(document, dict) and document.get("schema") == CAPTURE_SCHEMA:
        try:
            capture = CapturedReview.model_validate_json(data)
        except ValidationError as exc:
            raise RescoreError(f"{name}: not a valid captured review:\n{exc}") from exc
        verification = verify_capture(capture, root=root)
        if not verification["authentic"]:
            raise RescoreError(
                f"{name}: the capture failed verification: " + ", ".join(verification["errors"])
            )
        record.update({
            "kind": "captured_review",
            "capture_id": capture.capture_id,
            "run_id": capture.run_id,
            "state": capture.state,
            "output_generated_at": capture.completed_at,
            "tool": _tool_identity(capture),
        })
        output = capture.output
        if not capture.is_scoreable() or output is None:
            return capture.case, record, None
        try:
            case = load_case(capture.case, root=root)
        except ValueError as exc:
            raise RescoreError(f"{name}: {exc}") from exc
        if capture.source.sha256 != text_sha256(case.source_text):
            raise RescoreError(
                f"{name}: the capture reviewed a text that differs from {case.source_path} in "
                "this checkout, so its review cannot be scored against that contract"
            )
        # What has moved since the capture was written, in replay's words. After the
        # check above this is the answer set at most: the review is scored against
        # today's answers, not the ones the capture embeds.
        record["input_drift"] = verification["input_drift"]
        result = evaluate_review(output, case, alias_mode=ALIAS_MODE)
    else:
        case_name = case_of(path.stem)
        if case_name is None:
            raise RescoreError(
                f"{name}: neither a captured review nor a plain review named after a bundled "
                f"case ({', '.join(ALL_CASES)}), such as nda.json or nda-2026-12-01.json"
            )
        case = load_case(case_name, root=root)
        try:
            result = evaluate_review(path, case, alias_mode=ALIAS_MODE)
        except ValidationError as exc:
            raise RescoreError(
                f"{name}: not a plain review JSON (see schemas/review-output.schema.json):\n{exc}"
            ) from exc
        record.update({"kind": "review_json", "tool": None})

    record.update({
        "parsed_sha256": result.review_sha256,
        "decision": str(result.verdict),
        "blockers": list(result.blockers),
        "review_items": list(result.review_items),
    })
    return case.name, record, result.scores


def rescore(directory: Path, *, label: str | None = None, root: Path = ROOT) -> dict[str, Any]:
    """Score every review in `directory` and return the run, sealed with its digest.

    The run keeps the shape `contract-eval compare` reads (`scores` by case), so it is
    also a valid `--baseline` or `--candidate` there.
    """
    if not directory.is_dir():
        raise RescoreError(f"{directory} is not a directory")
    files = sorted(directory.glob("*.json"))
    if not files:
        raise RescoreError(f"{directory} holds no *.json review")

    reviews: dict[str, dict[str, Any]] = {}
    scores: dict[str, dict[str, Any]] = {}
    not_scored: list[dict[str, Any]] = []
    for path in files:
        case, record, case_scores = _score_file(path, root)
        if case_scores is None:
            not_scored.append({"case": case, **record})
            continue
        if case in reviews:
            raise RescoreError(
                f"{reviews[case]['path']} and {record['path']} are both reviews of {case}; "
                "a directory holds one scoreable review per case"
            )
        reviews[case] = record
        scores[case] = case_scores

    name = label if label is not None else directory.resolve().name
    cases = tuple(case for case in ALL_CASES if case in scores)
    payload: dict[str, Any] = {
        "schema": RUN_SCHEMA,
        "label": name,
        "policy": POLICY_ID,
        "alias_mode": ALIAS_MODE,
        # No dates: a plain review does not say when it was written, and recording when
        # this ran would give the same reviews a different file every time.
        "provenance": run_provenance(cases, adapter=name, root=root),
        "attempts": {"files": len(files), "scored": len(scores), "not_scored": len(not_scored)},
        "reviews": {case: reviews[case] for case in cases},
        "not_scored": not_scored,
        "scores": {case: scores[case] for case in cases},
    }
    return {**payload, "run_sha256": canonical_sha256(payload)}


def load_baseline(path: Path, *, root: Path = ROOT) -> dict[str, Any]:
    """A baseline run: a directory of reviews scored now, or a stored run file."""
    if path.is_dir():
        run = rescore(path, root=root)
        if not run["scores"]:
            raise RescoreError(
                f"{path}: no attempt in the baseline directory completed, so there is no "
                "scored review to compare with"
            )
        return run
    try:
        run = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RescoreError(f"{path}: cannot be read as a baseline run: {exc}") from exc
    scores = run.get("scores") if isinstance(run, dict) else None
    if not isinstance(scores, dict) or not scores or not all(
        isinstance(case_scores, dict)
        and any(requirement.metric in case_scores for requirement in REQUIREMENTS)
        for case_scores in scores.values()
    ):
        raise RescoreError(
            f"{path}: not a run with scores per case; pass a {RUN_FILE}, a run that "
            "`contract-eval evaluate` wrote, or a directory of reviews"
        )
    # A run this script wrote is sealed; one that `contract-eval evaluate` wrote is not.
    if (run.get("schema") == RUN_SCHEMA or "run_sha256" in run) and not _seal_holds(run):
        raise RescoreError(
            f"{path}: run_sha256 does not match the run, so the file was changed after it "
            "was written"
        )
    return run


def _seal_holds(run: dict[str, Any]) -> bool:
    payload = {key: value for key, value in run.items() if key != "run_sha256"}
    try:
        return run.get("run_sha256") == canonical_sha256(payload)
    except UnicodeEncodeError:
        # Text that is not valid UTF-8 was never sealed.
        return False


def _mapping(value: Any) -> dict[str, Any]:
    """A field of a stored run as a mapping; anything else in its place reads as empty."""
    return value if isinstance(value, dict) else {}


def measured_differently(baseline: dict[str, Any], current: dict[str, Any]) -> list[str]:
    """Why a stored baseline was not measured the way the current run is; empty if it was.

    A stored run keeps the numbers of the scorer and the answer sets of its day. Set
    against today's scores it would show their changes as if the tool had changed.
    """
    then = _mapping(baseline.get("provenance"))
    now = current["provenance"]
    reasons = []
    if then.get("scorer_version") != now["scorer_version"]:
        reasons.append(
            f"scorer version {then.get('scorer_version')!r}, now {now['scorer_version']!r}"
        )
    if baseline.get("alias_mode", ALIAS_MODE) != ALIAS_MODE:
        reasons.append(f"alias mode {baseline['alias_mode']!r}, now {ALIAS_MODE!r}")
    for field, what in (
        ("source_contract_sha256", "contract"),
        ("gold_set_sha256", "answer set"),
    ):
        recorded = _mapping(then.get(field))
        for case, digest in now[field].items():
            if case in baseline["scores"] and recorded.get(case) != digest:
                reasons.append(f"another {what} for {case}")
    return reasons


def _change(requirement: Requirement, before: Any, after: Any) -> str:
    """unchanged, better, worse, or changed: other items in a list of the same length."""
    if requirement.comparator == "empty":
        if sorted(before) == sorted(after):
            return "unchanged"
        if len(before) == len(after):
            return "changed"
        return "worse" if len(after) > len(before) else "better"
    if requirement.comparator not in HIGHER_IS_BETTER:
        raise ValueError(f"unknown comparator: {requirement.comparator}")
    if before == after:
        return "unchanged"
    return "better" if (after > before) == HIGHER_IS_BETTER[requirement.comparator] else "worse"


def _decision(scores: dict[str, Any]) -> str | None:
    """The release decision for one case's scores; None when a decision input is absent."""
    try:
        return str(decide(scores)[0])
    except (KeyError, TypeError, ValueError):
        return None


def _identity(run: dict[str, Any]) -> dict[str, list[str]]:
    """The run's label and every value its captures record for each identity field."""
    identity: dict[str, list[str]] = {"label": [str(run["label"])] if run.get("label") else []}
    not_scored = run.get("not_scored")
    reviews = [
        *_mapping(run.get("reviews")).values(),
        *(not_scored if isinstance(not_scored, list) else []),
    ]
    for field in IDENTITY_FIELDS:
        values = [_mapping(_mapping(review).get("tool")).get(field) for review in reviews]
        identity[field] = sorted({str(value) for value in values if value is not None})
    return identity


def _compare_case(case: str, before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    inputs = []
    for requirement in REQUIREMENTS:
        metric = requirement.metric
        if metric not in before:
            # An older run can lack an input the policy has gained since.
            change, baseline_value = "not_in_baseline", None
        else:
            baseline_value = before[metric]
            try:
                change = _change(requirement, baseline_value, after[metric])
            except TypeError as exc:
                raise RescoreError(
                    f"the baseline's {metric} for {case} is {baseline_value!r}, which cannot be "
                    f"compared with {after[metric]!r}"
                ) from exc
        inputs.append({
            "requirement_id": requirement.requirement_id,
            "metric": metric,
            "baseline": baseline_value,
            "current": after[metric],
            "change": change,
        })
    # Each side is decided from its own scores, so a baseline that stores no decision,
    # such as a run `contract-eval evaluate` wrote, is compared as well.
    decision_before, decision_after = _decision(before), _decision(after)
    if decision_before is None or decision_after is None:
        decision_change = "not_in_baseline"
    elif decision_before == decision_after:
        decision_change = "unchanged"
    else:
        worse = DECISION_RANK[decision_after] > DECISION_RANK[decision_before]
        decision_change = "worse" if worse else "better"
    changes = {item["change"] for item in inputs} | {decision_change}
    if "worse" in changes:
        status = "regression"
    elif changes & {"better", "changed"}:
        status = "drift"
    else:
        status = "stable"
    return {
        "status": status,
        "decision": {
            "baseline": decision_before,
            "current": decision_after,
            "change": decision_change,
        },
        "inputs": inputs,
    }


def drift(
    baseline: dict[str, Any], current: dict[str, Any], *, baseline_name: str | None = None
) -> dict[str, Any]:
    """Compare a re-scored run with a baseline run, case by case.

    The cases are the baseline's: a case it records and the current run did not score
    is a regression, because a review that is missing cannot be shown to be as good.
    """
    reasons = measured_differently(baseline, current)
    if reasons:
        raise RescoreError(
            "the baseline run was not measured like the current one ("
            + "; ".join(reasons)
            + "). Score the earlier reviews again by passing their directory to "
            "--baseline; if only the run file is left, `contract-eval compare` sets two "
            "run files side by side without this check"
        )
    cases = []
    for case, before in baseline["scores"].items():
        after = current["scores"].get(case)
        if after is None:
            cases.append({"case": case, "status": "regression", "missing": True})
        else:
            cases.append({"case": case, "missing": False, **_compare_case(case, before, after)})

    statuses = {item["status"] for item in cases}
    if "regression" in statuses:
        status = "REGRESSION"
    elif "drift" in statuses:
        status = "DRIFT"
    else:
        status = "STABLE"

    before_identity = _identity({**baseline, "label": baseline.get("label") or baseline_name})
    after_identity = _identity(current)
    payload: dict[str, Any] = {
        "schema": DRIFT_SCHEMA,
        "status": status,
        "policy": POLICY_ID,
        "alias_mode": ALIAS_MODE,
        "scorer_version": current["provenance"]["scorer_version"],
        "baseline": {
            "label": baseline.get("label") or baseline_name,
            "run_sha256": baseline.get("run_sha256"),
        },
        "current": {"label": current["label"], "run_sha256": current["run_sha256"]},
        "tool_changes": [
            {"field": field, "baseline": before_identity[field], "current": after_identity[field]}
            for field in ("label", *IDENTITY_FIELDS)
            if before_identity[field] != after_identity[field]
        ],
        "cases": cases,
        "not_compared": sorted(set(current["scores"]) - set(baseline["scores"])),
        "not_scored": current["not_scored"],
    }
    return {**payload, "report_sha256": canonical_sha256(payload)}


def _fmt(value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, list):
        return ", ".join(str(item) for item in value) if value else "none"
    if isinstance(value, bool) or isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def _not_scored_lines(not_scored: list[dict[str, Any]]) -> list[str]:
    if not not_scored:
        return []
    return [
        "## Attempts without a review",
        "",
        "Counted, never scored:",
        "",
        *(f"- `{item['path']}`: {item['case']}, state `{item['state']}`" for item in not_scored),
        "",
    ]


def render_run(run: dict[str, Any]) -> str:
    """The re-scored run as Markdown: one row per case."""
    attempts = run["attempts"]
    lines = [
        f"# Re-scored reviews: {run['label']}",
        "",
        f"{attempts['scored']} of {attempts['files']} files scored offline with scorer "
        f"{run['provenance']['scorer_version']} under `{run['policy']}`, clause aliases "
        f"{run['alias_mode']}.",
        "",
        "| Case | Review | Decision | Clause F1 | Risk F1 | Citation grounding | Hallucinations |",
        "|---|---|---|---:|---:|---:|---:|",
    ]
    for case, scores in run["scores"].items():
        review = run["reviews"][case]
        lines.append(
            f"| {case} | `{review['path']}` | **{review['decision']}** | {scores['clause_f1']:.3f} "
            f"| {scores['risk_f1']:.3f} | {scores['citation_grounding']:.3f} "
            f"| {scores['hallucination_count']} |"
        )
    return "\n".join([*lines, "", *_not_scored_lines(run["not_scored"])])


def render_drift(report: dict[str, Any]) -> str:
    """The drift report as Markdown: every input of the release decision, per case."""
    lines = [
        f"# Review drift: {report['status']}",
        "",
        f"Baseline `{report['baseline']['label']}`, current `{report['current']['label']}`. "
        f"Both scored offline with scorer {report['scorer_version']} under "
        f"`{report['policy']}`, clause aliases {report['alias_mode']}.",
        "",
    ]
    if report["tool_changes"]:
        lines += [
            "## What the two runs record about the tool",
            "",
            "| Field | Baseline | Current |",
            "|---|---|---|",
            *(
                f"| {item['field']} | {_fmt(item['baseline'])} | {_fmt(item['current'])} |"
                for item in report["tool_changes"]
            ),
            "",
        ]
    else:
        lines += ["The two runs record the same label and tool identity.", ""]
    for case in report["cases"]:
        lines += [f"## {case['case']}: {case['status']}", ""]
        if case["missing"]:
            lines += ["The baseline records this case and the current run has no scored review of it.", ""]
            continue
        decision = case["decision"]
        lines += [
            f"Decision: {_fmt(decision['baseline'])} -> {_fmt(decision['current'])} "
            f"({decision['change'].replace('_', ' ')})",
            "",
            "| Decision input | Baseline | Current | Change |",
            "|---|---:|---:|---|",
        ]
        for item in case["inputs"]:
            change = item["change"].replace("_", " ")
            mark = f"**{change}**" if item["change"] == "worse" else change
            lines.append(
                f"| {item['metric']} | {_fmt(item['baseline'])} | {_fmt(item['current'])} | {mark} |"
            )
        lines.append("")
    if report["not_compared"]:
        lines += [
            "Not in the baseline, so not compared: " + ", ".join(report["not_compared"]) + ".",
            "",
        ]
    return "\n".join([*lines, *_not_scored_lines(report["not_scored"])])


def exit_code(status: str, fail_on: str = "regression") -> int:
    """1 when the report fails the gate: a regression always, any drift on request."""
    failing = {"REGRESSION"} if fail_on == "regression" else {"REGRESSION", "DRIFT"}
    return 1 if status in failing else 0


def _dump(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Re-score a directory of saved reviews offline and flag score drift against a "
            "baseline. Exit status: 0 no regression, 1 a regression (or any change with "
            "--fail-on drift), 2 unreadable input."
        )
    )
    parser.add_argument(
        "reviews", type=Path,
        help="directory of review JSON files: captured reviews, or plain reviews named after their case",
    )
    parser.add_argument(
        "--baseline", default=None, type=Path,
        help=f"the earlier version: a directory of its reviews, or a stored {RUN_FILE}",
    )
    parser.add_argument(
        "--label", default=None,
        help="name of the tool and version that wrote the reviews (default: the directory name)",
    )
    parser.add_argument(
        "--out", default=None, type=Path,
        help=f"also write {RUN_FILE} here and, with --baseline, {REPORT_JSON} and {REPORT_MARKDOWN}",
    )
    parser.add_argument("--format", default="markdown", choices=["markdown", "json"], help="what to print")
    parser.add_argument(
        "--fail-on", default="regression", choices=["regression", "drift"],
        help="what exits 1: a score that got worse (default), or any change",
    )
    args = parser.parse_args(argv)

    try:
        if args.out is not None:
            inputs = [args.reviews, *([args.baseline] if args.baseline and args.baseline.is_dir() else [])]
            if any(args.out.resolve() == directory.resolve() for directory in inputs):
                raise RescoreError(
                    "--out is a directory of reviews; the files written there would be read "
                    "as reviews on the next run"
                )
            target = args.out / RUN_FILE
            if (
                args.baseline is not None
                and target.exists()
                and args.baseline.exists()
                and target.samefile(args.baseline)
            ):
                raise RescoreError(
                    f"--out would overwrite the baseline {args.baseline}, and the next run would "
                    "compare the new version with itself"
                )
        current = rescore(args.reviews, label=args.label)
        report = None
        if args.baseline is not None:
            baseline = load_baseline(args.baseline)
            report = drift(baseline, current, baseline_name=args.baseline.resolve().name)
    except RescoreError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except UnicodeEncodeError:
        # The run and the report record names and are hashed as UTF-8, which cannot hold such text.
        print(
            "Error: a file name, a directory name, --label or a text in the baseline is not valid "
            "UTF-8, so the result cannot record it",
            file=sys.stderr,
        )
        return 2

    if args.out is not None:
        args.out.mkdir(parents=True, exist_ok=True)
        written = {RUN_FILE: _dump(current)}
        if report is not None:
            written[REPORT_JSON] = _dump(report)
            written[REPORT_MARKDOWN] = render_drift(report)
        for name, text in written.items():
            (args.out / name).write_text(text, encoding="utf-8")
            print(f"wrote {args.out / name}", file=sys.stderr)

    if report is None:
        print(_dump(current) if args.format == "json" else render_run(current), end="")
        return 0
    print(_dump(report) if args.format == "json" else render_drift(report), end="")
    return exit_code(report["status"], args.fail_on)


if __name__ == "__main__":
    raise SystemExit(main())
