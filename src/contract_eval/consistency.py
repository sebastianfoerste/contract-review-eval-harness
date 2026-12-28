"""How reliably repeated reviews of one contract find the same risks.

One good run shows that a reviewer can find a risk. A lawyer relies on it finding the
risk every time. Two figures separate the two, for k runs drawn from n recorded ones:

- **pass@k**: the chance that at least one of k runs gets it right (capability);
- **pass^k**: the chance that all k runs get it right (consistency).

Both are computed exactly from the recorded runs, by counting draws without
replacement: with s successes in n runs, pass^k is C(s, k) / C(n, k). Raising s / n to
the power k instead would overstate consistency when n is small.

A run gets a risk right when it flags the clause at the answer set's severity and does
not contradict itself about that clause. Agreement between runs does not count on its
own: a program that returns the same wrong answer every time has a pass^k of 0.
"""

from __future__ import annotations

from math import comb
from typing import Any

from contract_eval.api import Case, canonicalise_risk_flags
from contract_eval.models import ReviewOutput

CONSISTENCY_SCHEMA = "contract-eval.consistency.v1"
DEFAULT_K = 3


def _check(successes: int, n: int, k: int) -> None:
    if not 1 <= k <= n:
        raise ValueError(f"k must lie between 1 and the number of runs ({n}), got {k}")
    if not 0 <= successes <= n:
        raise ValueError("successes must lie between 0 and the number of runs")


def pass_at_k(successes: int, n: int, k: int) -> float:
    """The chance that at least one of k runs drawn from n succeeded."""
    _check(successes, n, k)
    return 1 - comb(n - successes, k) / comb(n, k)


def pass_hat_k(successes: int, n: int, k: int) -> float:
    """The chance that all k runs drawn from n succeeded."""
    _check(successes, n, k)
    return comb(successes, k) / comb(n, k)


def _risks_right(case: Case, review: ReviewOutput) -> dict[str, bool]:
    flagged, _, conflicts = canonicalise_risk_flags(review.risk_flags, case.expected.clause_aliases)
    return {
        clause: flagged.get(clause) == severity and clause not in conflicts
        for clause, severity in case.expected.risk_flags.items()
    }


def measure_consistency(
    case: Case, runs: list[tuple[str, ReviewOutput]], *, k: int = DEFAULT_K, severity: str = "high"
) -> dict[str, Any]:
    """Score the expected risks of one severity ("all" for every one) across repeated runs."""
    n = len(runs)
    _check(0, n, k)
    clauses = [c for c, s in case.expected.risk_flags.items() if severity in ("all", s)]
    if not clauses:
        raise ValueError(f"the answer set for {case.name} has no {severity} risk")
    outcomes = [_risks_right(case, review) for _, review in runs]
    digests = [digest for digest, _ in runs]
    rows = []
    for clause in clauses:
        successes = sum(outcome[clause] for outcome in outcomes)
        rows.append({
            "clause_type": clause,
            "severity": case.expected.risk_flags[clause],
            "successes": successes,
            "pass_at_k": round(pass_at_k(successes, n, k), 4),
            "pass_hat_k": round(pass_hat_k(successes, n, k), 4),
        })
    complete = sum(all(outcome[c] for c in clauses) for outcome in outcomes)
    return {
        "schema": CONSISTENCY_SCHEMA,
        "case": case.name,
        "runs": n,
        "k": k,
        "severity": severity,
        "identical_files": n - len(set(digests)),
        "review_sha256": digests,
        "risks": rows,
        "all_risks": {
            "successes": complete,
            "pass_at_k": round(pass_at_k(complete, n, k), 4),
            "pass_hat_k": round(pass_hat_k(complete, n, k), 4),
        },
    }


def render_consistency(result: dict[str, Any]) -> str:
    n, k = result["runs"], result["k"]
    lines = [
        f"# Consistency: {result['case']}", "",
        f"{n} runs, k = {k}, risks: {result['severity']}.", "",
        f"| Risk | Severity | Right in | pass@{k} | pass^{k} |", "| --- | --- | ---: | ---: | ---: |",
    ]
    for row in result["risks"]:
        lines.append(
            f"| {row['clause_type']} | {row['severity']} | {row['successes']}/{n} "
            f"| {row['pass_at_k']:.2f} | {row['pass_hat_k']:.2f} |"
        )
    total = result["all_risks"]
    lines.append(
        f"| **All of them in one run** | | {total['successes']}/{n} "
        f"| {total['pass_at_k']:.2f} | {total['pass_hat_k']:.2f} |"
    )
    if result["identical_files"]:
        lines += ["", f"{result['identical_files']} of the {n} files repeat another file byte for byte. "
                  "Copies are not independent runs and can distort both figures."]
    lines += ["", "Consistency is not correctness, and no release decision reads these figures."]
    return "\n".join([*lines, ""])
