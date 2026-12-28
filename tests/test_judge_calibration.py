"""The judge calibration arithmetic, its refusals and the command."""
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from contract_eval.cli import main
from contract_eval.judge_calibration import (
    Confusion, JudgeLabels, assign_splits, calibrate, corrected_interval, render_calibration,
    rogan_gladen, wilson,
)

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "judge" / "labels-worked-example.json"


def _labels(tp, fn, fp, tn, *, origin="human", split="test"):
    pairs = [("pass", "pass")] * tp + [("pass", "fail")] * fn + [("fail", "pass")] * fp + [("fail", "fail")] * tn
    return JudgeLabels.model_validate({
        "question": "q", "origin": origin,
        "labels": [{"id": str(i), "human": h, "judge": j, "split": split} for i, (h, j) in enumerate(pairs)],
    })


def test_worked_example_by_hand():
    counts = Confusion(tp=60, fn=10, fp=6, tn=24)
    assert counts.accuracy == pytest.approx(0.84)
    # Chance agreement: 0.70 * 0.66 + 0.30 * 0.34 = 0.564.
    assert counts.kappa == pytest.approx((0.84 - 0.564) / (1 - 0.564))
    corrected = rogan_gladen(0.72, counts.tpr, counts.tnr)
    assert corrected == pytest.approx(0.52 / (60 / 70 + 0.8 - 1))
    # Feeding the corrected rate back through the judge returns the observed rate.
    assert corrected * counts.tpr + (1 - corrected) * (1 - counts.tnr) == pytest.approx(0.72)


def test_an_always_pass_judge_is_accurate_and_useless():
    result = calibrate(_labels(270, 0, 30, 0))
    assert result["accuracy"] == 0.9 and result["kappa"] == 0.0
    assert result["decision"] == "NOT_CALIBRATED" and result["issues"] == ["tnr_not_above_minimum"]
    with pytest.raises(ValueError, match="no better than chance"):
        calibrate(_labels(270, 0, 30, 0), observed_passes=9, observed_n=10)


def test_a_good_held_out_judge_is_calibrated():
    result = calibrate(_labels(65, 5, 3, 37), observed_passes=720, observed_n=1000)
    assert (result["decision"], result["issues"]) == ("CALIBRATED", [])
    low, high = result["corrected"]["interval_95"]
    assert low < result["corrected"]["corrected_pass_rate"] < high


def test_a_rate_of_exactly_the_minimum_does_not_pass():
    assert calibrate(_labels(60, 10, 6, 24))["issues"] == ["tnr_not_above_minimum"]


@pytest.mark.parametrize(("data", "issue"), [
    (_labels(65, 5, 3, 37, origin="synthetic"), "synthetic_labels"),
    (_labels(65, 5, 3, 37, split=None), "no_held_out_split"),
    (_labels(65, 5, 0, 29), "too_few_labels_per_class"),
])
def test_each_missing_precondition_blocks_on_its_own(data, issue):
    result = calibrate(data)
    assert result["decision"] == "NOT_CALIBRATED" and result["issues"] == [issue]


def test_only_the_test_split_is_scored():
    data = _labels(65, 5, 3, 37)
    for row in data.labels[:10]:
        row.split = "dev"
    assert calibrate(data)["counts"]["n"] == 100


def test_kappa_is_undefined_when_everything_has_one_label():
    assert Confusion(tp=10, fn=0, fp=0, tn=0).kappa is None
    assert Confusion(tp=10, fn=0, fp=0, tn=0).tnr is None


def test_corrected_rate_is_limited_and_validated():
    assert rogan_gladen(0.0, 0.9, 0.9) == 0.0
    assert rogan_gladen(1.0, 0.9, 0.9) == 1.0
    with pytest.raises(ValueError):
        rogan_gladen(1.1, 0.9, 0.9)


def test_the_interval_is_deterministic():
    counts = Confusion(60, 10, 6, 24)
    assert corrected_interval(720, 1000, counts) == corrected_interval(720, 1000, counts)


def test_a_judge_without_errors_still_has_an_uncertain_corrected_rate():
    result = calibrate(_labels(30, 0, 0, 30), observed_passes=720, observed_n=1000)
    low, high = result["corrected"]["interval_95"]
    # The unlabelled sample alone leaves 0.691 to 0.747 open; thirty labels per class add to that.
    alone = wilson(720, 1000)
    assert low < alone[0] and high > alone[1] + 0.01


def test_a_perfect_observed_rate_still_has_an_interval():
    result = calibrate(_labels(30, 0, 0, 30), observed_passes=10, observed_n=10)
    low, high = result["corrected"]["interval_95"]
    assert low < 0.9 and high == 1.0


def test_labels_without_a_test_split_are_not_held_out():
    result = calibrate(_labels(40, 0, 0, 40, split="dev"))
    assert result["issues"] == ["no_held_out_split", "too_few_labels_per_class"]
    assert result["accuracy"] is None
    assert "| Accuracy, never decisive | not defined |" in render_calibration(result)


def test_a_rate_nobody_measured_is_not_reported_as_too_low():
    assert calibrate(_labels(40, 0, 0, 0))["issues"] == ["too_few_labels_per_class"]


def test_wilson_interval_against_a_known_value():
    low, high = wilson(24, 30)
    assert (round(low, 3), round(high, 3)) == (0.627, 0.905)
    assert wilson(0, 0) is None


def test_splits_are_stratified_stable_and_complete():
    human = {f"p{i}": "pass" for i in range(100)} | {f"f{i}": "fail" for i in range(40)}
    splits = assign_splits(human)
    assert splits == assign_splits(dict(reversed(human.items())))
    assert splits.keys() == human.keys()
    for prefix, sizes in (("p", (15, 40, 45)), ("f", (6, 16, 18))):
        assert tuple(sum(s == name for i, s in splits.items() if i[0] == prefix)
                     for name in ("train", "dev", "test")) == sizes


def test_duplicate_ids_and_partial_splits_are_refused():
    row = {"id": "a", "human": "pass", "judge": "pass"}
    head = {"question": "q", "origin": "human"}
    with pytest.raises(ValidationError, match="duplicate label ids"):
        JudgeLabels.model_validate({**head, "labels": [row, row]})
    with pytest.raises(ValidationError, match="names its split"):
        JudgeLabels.model_validate({**head, "labels": [row, {**row, "id": "b", "split": "test"}]})


def test_command_reports_the_synthetic_example_as_not_calibrated(capsys):
    with pytest.raises(SystemExit) as stop:
        main(["judge-check", str(EXAMPLE), "--observed", "720/1000", "--format", "json"])
    assert stop.value.code == 1
    result = json.loads(capsys.readouterr().out)
    assert result["issues"] == ["synthetic_labels", "tnr_not_above_minimum"]
    assert result["kappa"] == 0.633 and result["corrected"]["corrected_pass_rate"] == 0.7913


@pytest.mark.parametrize("observed", ["72%", "720", "11/10", "0/0", "²/3", "2/³"])
def test_command_rejects_a_bad_observed_rate(observed, capsys):
    with pytest.raises(SystemExit) as stop:
        main(["judge-check", str(EXAMPLE), "--observed", observed])
    assert stop.value.code == 2
    assert "Error:" in capsys.readouterr().err
