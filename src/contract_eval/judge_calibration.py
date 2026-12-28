"""Measuring an automated pass/fail judge against human labels before trusting its rates.

No model grades anything in this harness. A team that adds an LLM judge for a question
code cannot answer, such as whether a redline's tone is market standard, needs to know
how often that judge is wrong. This module answers that from labels a human wrote.

PASS is the positive class:

- **TPR**: the share of outputs the human passed that the judge also passed;
- **TNR**: the share of outputs the human failed that the judge also failed;
- **Cohen's kappa**: agreement beyond what the two sets of labels would reach by chance.

Accuracy is reported and never decides. A judge that answers PASS every time is 90
percent accurate on a set with 90 percent good outputs and catches no failure at all.

A judge with known error rates still reports a biased pass rate on unlabelled outputs.
The Rogan-Gladen estimator removes that bias: (observed + TNR - 1) / (TPR + TNR - 1).
It is not applied when TPR + TNR is 1 or less, because such a judge does no better than
chance.
"""

from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

CALIBRATION_SCHEMA = "contract-eval.judge-calibration.v1"
MIN_RATE = 0.80
MIN_PER_CLASS = 30
REPLICATES = 50_000
SPLIT_SHARES = (("train", 0.15), ("dev", 0.40), ("test", 0.45))

Label = Literal["pass", "fail"]
Split = Literal["train", "dev", "test"]


class JudgeLabel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    human: Label
    judge: Label
    split: Split | None = None


class JudgeLabels(BaseModel):
    """Paired labels for one question. `origin` says where the human labels come from."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, description="The one pass/fail question the judge answers.")
    origin: Literal["human", "synthetic"] = Field(
        description="synthetic marks invented labels that only show how the arithmetic works."
    )
    comment: str = ""
    labels: list[JudgeLabel] = Field(min_length=1)

    @model_validator(mode="after")
    def _check_rows(self) -> "JudgeLabels":
        ids = [row.id for row in self.labels]
        repeated = sorted({i for i in ids if ids.count(i) > 1})
        if repeated:
            raise ValueError(f"duplicate label ids: {', '.join(repeated)}")
        with_split = sum(row.split is not None for row in self.labels)
        if with_split not in (0, len(self.labels)):
            raise ValueError("either every label names its split or none does")
        return self


@dataclass(frozen=True)
class Confusion:
    """Counts with PASS as the positive class."""

    tp: int
    fn: int
    fp: int
    tn: int

    @property
    def n(self) -> int:
        return self.tp + self.fn + self.fp + self.tn

    @property
    def tpr(self) -> float | None:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else None

    @property
    def tnr(self) -> float | None:
        return self.tn / (self.tn + self.fp) if self.tn + self.fp else None

    @property
    def accuracy(self) -> float:
        return (self.tp + self.tn) / self.n if self.n else 0.0

    @property
    def kappa(self) -> float | None:
        """None when chance agreement is already complete, rather than a made-up number."""
        if not self.n:
            return None
        human_pass = (self.tp + self.fn) / self.n
        judge_pass = (self.tp + self.fp) / self.n
        expected = human_pass * judge_pass + (1 - human_pass) * (1 - judge_pass)
        if expected >= 1.0:
            return None
        return (self.accuracy - expected) / (1 - expected)


def confusion(rows: list[JudgeLabel]) -> Confusion:
    pairs = [(row.human, row.judge) for row in rows]
    return Confusion(
        tp=pairs.count(("pass", "pass")),
        fn=pairs.count(("pass", "fail")),
        fp=pairs.count(("fail", "pass")),
        tn=pairs.count(("fail", "fail")),
    )


def wilson(successes: int, n: int, z: float = 1.959964) -> tuple[float, float] | None:
    """95 percent Wilson score interval for a proportion."""
    if not n:
        return None
    p = successes / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def rogan_gladen(observed_pass_rate: float, tpr: float, tnr: float) -> float:
    """The pass rate corrected for the judge's error rates, limited to 0 to 1."""
    if not 0 <= observed_pass_rate <= 1:
        raise ValueError("the observed pass rate must lie between 0 and 1")
    informative = tpr + tnr - 1
    if informative <= 1e-9:
        raise ValueError("TPR + TNR must exceed 1: this judge does no better than chance")
    return min(1.0, max(0.0, (observed_pass_rate + tnr - 1) / informative))


def _draw_rate(rng: random.Random, successes: int, n: int) -> float:
    """One plausible true rate behind `successes` in `n`, from Beta(s + 1/2, n - s + 1/2)."""
    return rng.betavariate(successes + 0.5, n - successes + 0.5)


def corrected_interval(
    observed_passes: int, observed_n: int, counts: Confusion, *, seed: int = 0
) -> tuple[float, float, int]:
    """95 percent simulation interval, and how many replicates were unusable.

    It carries the sampling error of the labelled set as well as of the unlabelled one.
    Resampling the measured rates would not: a judge without an error in 30 labels would
    be perfect in every replicate. Each rate is therefore drawn from its own uncertainty,
    a Beta distribution with a Jeffreys prior.
    A replicate whose TPR and TNR sum to 1 or less has no estimate and is dropped.
    """
    if counts.tpr is None or counts.tnr is None:
        raise ValueError("both human classes need at least one label")
    rng = random.Random(seed)
    good, bad = counts.tp + counts.fn, counts.tn + counts.fp
    estimates: list[float] = []
    for _ in range(REPLICATES):
        tpr = _draw_rate(rng, counts.tp, good)
        tnr = _draw_rate(rng, counts.tn, bad)
        rate = _draw_rate(rng, observed_passes, observed_n)
        if tpr + tnr - 1 > 1e-9:
            estimates.append(rogan_gladen(rate, tpr, tnr))
    if not estimates:
        raise ValueError("no usable replicate: the judge is too close to chance")
    estimates.sort()
    last = len(estimates) - 1
    return (
        estimates[round(0.025 * last)],
        estimates[round(0.975 * last)],
        REPLICATES - len(estimates),
    )


def assign_splits(human_labels: dict[str, Label], *, salt: str = "v1") -> dict[str, Split]:
    """Assign 15/40/45 train/dev/test per human class, by hashed id.

    The assignment depends only on the ids, the labels and the salt, so running it again
    on the same labels shows whether an example was moved out of the test split.
    `judge-check` does not make that comparison.
    """
    assigned: dict[str, Split] = {}
    for label in ("pass", "fail"):
        ids = sorted(
            (i for i, value in human_labels.items() if value == label),
            key=lambda i: hashlib.sha256(f"{salt}:{i}".encode("utf-8")).hexdigest(),
        )
        train_end = round(len(ids) * SPLIT_SHARES[0][1])
        dev_end = train_end + round(len(ids) * SPLIT_SHARES[1][1])
        for position, item in enumerate(ids):
            assigned[item] = "train" if position < train_end else "dev" if position < dev_end else "test"
    return assigned


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 4)


def calibrate(
    data: JudgeLabels, *, observed_passes: int | None = None, observed_n: int | None = None
) -> dict[str, Any]:
    """Judge the judge on its held-out labels; returns a JSON-ready result."""
    if (observed_passes is None) != (observed_n is None):
        raise ValueError("give both the observed passes and the observed total, or neither")
    if observed_passes is not None and observed_n is not None and not 0 <= observed_passes <= observed_n:
        raise ValueError("observed passes must lie between 0 and the observed total")
    if observed_n == 0:
        raise ValueError("the observed total must be at least 1")

    has_splits = data.labels[0].split is not None
    rows = [row for row in data.labels if row.split == "test"] if has_splits else data.labels
    counts = confusion(rows)
    issues: list[str] = []
    if data.origin == "synthetic":
        issues.append("synthetic_labels")
    if not any(row.split == "test" for row in data.labels):
        issues.append("no_held_out_split")
    if min(counts.tp + counts.fn, counts.tn + counts.fp) < MIN_PER_CLASS:
        issues.append("too_few_labels_per_class")
    # A rate that is not defined has no label in its class, which the check above reports.
    if counts.tpr is not None and counts.tpr <= MIN_RATE:
        issues.append("tpr_not_above_minimum")
    if counts.tnr is not None and counts.tnr <= MIN_RATE:
        issues.append("tnr_not_above_minimum")

    corrected: dict[str, Any] | None = None
    if observed_passes is not None and observed_n is not None:
        if counts.tpr is None or counts.tnr is None:
            raise ValueError("a corrected rate needs human labels of both classes")
        rate = observed_passes / observed_n
        estimate = rogan_gladen(rate, counts.tpr, counts.tnr)
        low, high, dropped = corrected_interval(observed_passes, observed_n, counts)
        corrected = {
            "observed_n": observed_n,
            "observed_pass_rate": _round(rate),
            "corrected_pass_rate": _round(estimate),
            "interval_95": [_round(low), _round(high)],
            "dropped_replicates": dropped,
        }
    tpr_interval = wilson(counts.tp, counts.tp + counts.fn)
    tnr_interval = wilson(counts.tn, counts.tn + counts.fp)
    return {
        "schema": CALIBRATION_SCHEMA,
        "question": data.question,
        "origin": data.origin,
        "decision": "NOT_CALIBRATED" if issues else "CALIBRATED",
        "issues": issues,
        "scored_split": "test" if has_splits else "all",
        "counts": {"n": counts.n, "tp": counts.tp, "fn": counts.fn, "fp": counts.fp, "tn": counts.tn},
        "tpr": _round(counts.tpr),
        "tpr_interval_95": None if tpr_interval is None else [_round(v) for v in tpr_interval],
        "tnr": _round(counts.tnr),
        "tnr_interval_95": None if tnr_interval is None else [_round(v) for v in tnr_interval],
        "accuracy": _round(counts.accuracy if counts.n else None),
        "kappa": _round(counts.kappa),
        "corrected": corrected,
        "settings": {"min_rate": MIN_RATE, "min_per_class": MIN_PER_CLASS},
    }


ISSUE_TEXT = {
    "synthetic_labels": "the labels are invented and say nothing about a real judge",
    "no_held_out_split": "no label is marked as held out, so the judge may have been tuned on these rows",
    "too_few_labels_per_class": f"fewer than {MIN_PER_CLASS} human labels in one class",
    "tpr_not_above_minimum": f"the judge does not pass more than {MIN_RATE:.0%} of the good outputs",
    "tnr_not_above_minimum": f"the judge does not catch more than {MIN_RATE:.0%} of the failures",
}


def _cell(value: float | None, interval: list[float] | None = None) -> str:
    if value is None:
        return "not defined"
    return f"{value:.3f}" + (f" (95% interval {interval[0]:.3f} to {interval[1]:.3f})" if interval else "")


def render_calibration(result: dict[str, Any]) -> str:
    c = result["counts"]
    lines = ["# Judge calibration", "", f"Question: {result['question']}", ""]
    if result["origin"] == "synthetic":
        lines += ["> **Synthetic labels.** They show the arithmetic. No judge was measured.", ""]
    lines += [
        f"**Decision: {result['decision']}**, on {c['n']} labels (split: {result['scored_split']}).", "",
        "| Measure | Value |", "| --- | --- |",
        f"| TPR, good outputs the judge passes | {_cell(result['tpr'], result['tpr_interval_95'])} |",
        f"| TNR, failures the judge catches | {_cell(result['tnr'], result['tnr_interval_95'])} |",
        f"| Cohen's kappa | {_cell(result['kappa'])} |",
        f"| Accuracy, never decisive | {_cell(result['accuracy'])} |",
        f"| Counts | TP {c['tp']}, FN {c['fn']}, FP {c['fp']}, TN {c['tn']} |",
    ]
    corrected = result["corrected"]
    if corrected:
        low, high = corrected["interval_95"]
        lines += [
            f"| Observed pass rate on {corrected['observed_n']} unlabelled outputs | {corrected['observed_pass_rate']:.3f} |",
            f"| Corrected pass rate (Rogan-Gladen) | {corrected['corrected_pass_rate']:.3f} "
            f"(95% interval {low:.3f} to {high:.3f}) |",
        ]
    if result["issues"]:
        lines += ["", "Issues:", *(f"- `{code}`: {ISSUE_TEXT[code]}" for code in result["issues"])]
    return "\n".join([*lines, ""])
