"""pass@k and pass^k over repeated reviews."""
import json

import pytest

from contract_eval.api import load_case
from contract_eval.cli import main
from contract_eval.consistency import measure_consistency, pass_at_k, pass_hat_k
from contract_eval.models import ReviewOutput

NDA = load_case("nda")


def _review(**changes) -> ReviewOutput:
    flags = {**NDA.expected.risk_flags, **changes}
    return ReviewOutput.model_validate({
        "clauses": [], "citations": [],
        "risk_flags": [{"clause_type": c, "severity": s, "rationale": "x"} for c, s in flags.items() if s],
    })


def test_draws_without_replacement():
    assert pass_hat_k(4, 5, 3) == pytest.approx(4 / 10)
    assert pass_at_k(1, 5, 3) == pytest.approx(6 / 10)
    assert (pass_at_k(5, 5, 3), pass_hat_k(5, 5, 3)) == (1, 1)
    assert (pass_at_k(0, 5, 3), pass_hat_k(0, 5, 3)) == (0, 0)


@pytest.mark.parametrize(("s", "n", "k"), [(1, 2, 3), (1, 2, 0), (3, 2, 1)])
def test_impossible_draws_are_refused(s, n, k):
    with pytest.raises(ValueError):
        pass_hat_k(s, n, k)


def test_wrong_severity_and_missed_risk_both_fail_a_run():
    runs = [("a", _review()), ("b", _review(term="low")), ("c", _review(assignment=None))]
    result = measure_consistency(NDA, runs, k=3)
    rows = {row["clause_type"]: row for row in result["risks"]}
    assert set(rows) == {"term", "residual_knowledge", "permitted_disclosure", "assignment"}
    assert rows["residual_knowledge"]["pass_hat_k"] == 1
    assert rows["term"]["successes"] == rows["assignment"]["successes"] == 2
    assert rows["term"]["pass_at_k"] == 1 and rows["term"]["pass_hat_k"] == 0
    assert result["all_risks"]["successes"] == 1


def test_a_self_contradicting_run_is_not_a_success():
    review = _review()
    review.risk_flags.append(review.risk_flags[0].model_copy(update={"severity": "low"}))
    name = review.risk_flags[0].clause_type
    result = measure_consistency(NDA, [("a", review)], k=1, severity="all")
    assert {r["clause_type"]: r["successes"] for r in result["risks"]}[name] == 0


def test_command_names_repeated_files(capsys):
    main(["consistency", *["fixtures/nda_stub.json"] * 3, "--case", "nda"])
    assert "2 of the 3 files repeat another file" in capsys.readouterr().out
    main(["consistency", *["fixtures/nda_stub.json"] * 3, "--case", "nda", "--format", "json"])
    assert json.loads(capsys.readouterr().out)["identical_files"] == 2


@pytest.mark.parametrize("argv", [
    ["fixtures/nda_stub.json", "--case", "nda"],
    ["missing.json", "--case", "nda", "-k", "1"],
    ["fixtures/nda_stub.json", "--case", "nope", "-k", "1"],
])
def test_command_errors_exit_2(argv, capsys):
    with pytest.raises(SystemExit) as stop:
        main(["consistency", *argv])
    assert stop.value.code == 2
    assert "Error:" in capsys.readouterr().err
