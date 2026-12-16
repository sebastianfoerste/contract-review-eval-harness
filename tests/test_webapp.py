"""The web bench scores through the CLI and keeps its app-layer checks in Node."""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

from contract_eval.cases import ALL_CASES
from contract_eval.cli import score

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


bridge = _load("webapp_bridge", ROOT / "webapp" / "bridge.py")


def test_nda_stub_is_rejected_for_one_fabricated_citation():
    text = (ROOT / "fixtures" / "nda_stub.json").read_text(encoding="utf-8")
    payload = bridge.score_document(text, "nda")
    scores = payload["result"]["scores"]
    assert payload["result"]["decision"] == "REJECT"
    assert scores["hallucination_count"] == 1
    assert scores["citation_grounded"] == 8
    assert scores["citation_total"] == 9
    assert round(scores["clause_f1"], 2) == 0.96
    assert "unsupported_citation_detected" in payload["requirements"]
    assert "Traceback" not in payload["note"]


@pytest.mark.parametrize("case", ALL_CASES)
@pytest.mark.parametrize("alias_mode", ["on", "off"])
def test_bridge_matches_the_cli_result(case, alias_mode, tmp_path, monkeypatch):
    text = (ROOT / "fixtures" / f"{case}_stub.json").read_text(encoding="utf-8")
    folder = tmp_path / "cli"
    folder.mkdir()
    (folder / "review.json").write_text(text, encoding="utf-8")
    monkeypatch.chdir(folder)
    expected = score(Path("review.json"), case=case, alias_mode=alias_mode)
    monkeypatch.chdir(ROOT)

    payload = bridge.score_document(text, case, alias_mode)

    assert payload["result"] == expected
    assert "error" not in payload


def test_invalid_review_is_an_error_without_a_traceback():
    payload = bridge.score_document("{", "nda")
    assert "result" not in payload
    assert "Traceback" not in payload["error"]
    assert payload["error"]


def test_unknown_case_is_an_error():
    payload = bridge.score_document("{}", "not-a-case")
    assert "unknown case" in payload["error"]


def test_node_app_layer():
    """Handlers, history isolation and the live scorer, in the bench's own tests."""
    if not (ROOT / "node_modules" / "tsx").exists():
        command = ["npm", "ci"] if (ROOT / "package-lock.json").is_file() else ["npm", "install"]
        subprocess.run(command, cwd=ROOT, check=True)
    env = os.environ.copy()
    env.pop("DATABASE_URL", None)
    env.pop("CURSOR_APP_ID", None)
    env.pop("SCORE_ENGINE", None)
    subprocess.run(
        ["node", "--import", "tsx", "--test", "--test-concurrency=1", "webapp/test/handlers.test.ts"],
        cwd=ROOT,
        env=env,
        check=True,
    )
