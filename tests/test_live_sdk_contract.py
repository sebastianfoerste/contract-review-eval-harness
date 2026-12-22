"""The live adapter's call surface against the installed Anthropic SDK.

The SDK is an optional extra, so this module is skipped where it is absent. CI
installs `--all-extras`, so it runs there, at the locked version. The same file run
against the declared floor in pyproject.toml is what makes that floor honest:

    uv run --isolated --no-project --with "anthropic==<floor>" --with pydantic \\
        --with pytest --with-editable . pytest -q tests/test_live_sdk_contract.py

Nothing here touches the network. The client is replaced with a recorder, so the
test sees the keyword arguments the adapter really passes rather than a copy of them,
and binds those to the real `Messages.create` signature. One test sends the request
through the real client into a transport that answers locally, and compares its body
with the one `Messages.parse` builds from the same model.
"""

from __future__ import annotations

import importlib
import inspect
import json
import re
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

anthropic = pytest.importorskip("anthropic")

from contract_eval.adapters import live  # noqa: E402
from contract_eval.adapters.live import LiveAdapter, request_kwargs  # noqa: E402
from contract_eval.capture_runner import CaptureFailure, capture_attempt  # noqa: E402
from contract_eval.matter import MatterReview  # noqa: E402
from contract_eval.models import ReviewOutput  # noqa: E402
from contract_eval.review_v2 import ReviewOutputV2  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CREATE = anthropic.resources.messages.Messages.create
# Captured before any test replaces `anthropic.Anthropic` with the recorder below.
REAL_CLIENT = anthropic.Anthropic
KEYWORDS = ("model", "max_tokens", "thinking", "output_config", "messages")


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split(".")[:3])


def _declared_floor() -> str:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    (requirement,) = pyproject["project"]["optional-dependencies"]["live"]
    match = re.fullmatch(r"anthropic>=(\d+\.\d+\.\d+)", requirement)
    assert match, f"the live extra must pin a plain floor, got {requirement!r}"
    return match.group(1)


def test_the_installed_sdk_satisfies_the_declared_floor() -> None:
    assert _version(anthropic.__version__) >= _version(_declared_floor())
    # The schema helper and the keyword that carries its result, both non-beta.
    assert callable(getattr(anthropic, "transform_schema", None))
    assert "output_config" in inspect.signature(CREATE).parameters


def test_create_takes_no_catch_all_keywords() -> None:
    """A `**kwargs` on `create` would make the binding test below vacuous."""
    kinds = {p.kind for p in inspect.signature(CREATE).parameters.values()}
    assert inspect.Parameter.VAR_KEYWORD not in kinds


@pytest.mark.parametrize("output_model", [ReviewOutput, ReviewOutputV2, MatterReview])
def test_every_keyword_the_adapter_passes_binds_to_create(output_model: type) -> None:
    kwargs = request_kwargs("claude-test", "CONTRACT: ...", output_model)
    assert set(kwargs) == set(KEYWORDS)

    parameters = inspect.signature(CREATE).parameters
    missing = sorted(key for key in kwargs if key not in parameters)
    assert not missing, f"the installed anthropic {anthropic.__version__} has no {missing}"
    # `bind` also fails if the SDK has grown a required keyword the adapter omits.
    inspect.signature(CREATE).bind(object(), **kwargs)


def _local_client(text: str, sent: list[dict], stop_reason: str = "end_turn"):
    """The real client over a transport that answers locally with `text`."""
    # The SDK's own HTTP library: httpx before 1.0, httpx2 from there on.
    http = importlib.import_module("httpx2" if _version(anthropic.__version__) >= (1,) else "httpx")

    def respond(request):
        sent.append(json.loads(request.content))
        return http.Response(200, json={
            "id": "msg_test", "type": "message", "role": "assistant",
            "model": "claude-test-returned", "stop_reason": stop_reason, "stop_sequence": None,
            "content": [{"type": "text", "text": text}],
            "usage": {"input_tokens": 11, "output_tokens": 7},
        })

    return REAL_CLIENT(
        api_key="test-key", max_retries=0, timeout=live._TIMEOUT_SECONDS,
        http_client=http.Client(transport=http.MockTransport(respond)),
    )


@pytest.mark.parametrize("output_model, text", [
    (ReviewOutput, '{"clauses": [], "risk_flags": [], "citations": []}'),
    (ReviewOutputV2, '{"clauses": [], "risk_flags": [], "citations": []}'),
    (MatterReview, "{}"),
])
def test_the_request_is_the_one_parse_would_send(output_model: type, text: str) -> None:
    """Moving off `parse` changes when the reply is validated, not what is asked."""
    sent: list[dict] = []
    client = _local_client(text, sent)
    kwargs = request_kwargs("claude-test", "CONTRACT: ...", output_model)
    client.messages.create(**kwargs)
    client.messages.parse(
        **{**kwargs, "output_config": {"effort": live._EFFORT}}, output_format=output_model
    )
    by_create, by_parse = sent
    assert by_create == by_parse
    assert by_create["output_config"]["format"]["type"] == "json_schema"


def _fake_message(text: str) -> SimpleNamespace:
    return SimpleNamespace(
        id="msg_test",
        model="claude-test-returned",
        stop_reason="end_turn",
        content=[SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(input_tokens=11, output_tokens=7),
    )


class _RecordingClient:
    """Stands in for `anthropic.Anthropic`: records the call, returns a reply.

    The constructor keyword arguments are passed to the real client, so a release
    that drops `max_retries` or `timeout` fails here rather than on the first live run.
    """

    calls: list[dict] = []
    constructed: list[dict] = []

    def __init__(self, **kwargs: object) -> None:
        self.constructed.append(kwargs)
        REAL_CLIENT(api_key="test-key", **kwargs)
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs: object) -> SimpleNamespace:
        self.calls.append(kwargs)
        payload = {
            "clauses": [{"clause_type": "term", "text": "perpetual"}],
            "risk_flags": [],
            "citations": [{"quote": "shall remain in effect in perpetuity", "clause_type": "term"}],
            "abstentions": [],
        }
        return _fake_message(json.dumps(payload))


@pytest.fixture
def recording_client(monkeypatch: pytest.MonkeyPatch) -> type[_RecordingClient]:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(anthropic, "Anthropic", _RecordingClient)
    _RecordingClient.calls = []
    _RecordingClient.constructed = []
    return _RecordingClient


def test_capture_sends_exactly_the_helper_kwargs(recording_client: type[_RecordingClient]) -> None:
    adapter = LiveAdapter(model="claude-test")
    request, response, raw_text = adapter.capture("CONTRACT TEXT", "nda")

    assert recording_client.constructed == [{"max_retries": 0, "timeout": live._TIMEOUT_SECONDS}]
    (call,) = recording_client.calls
    assert call == request_kwargs("claude-test", live._PROMPT.format(source="CONTRACT TEXT"), ReviewOutput)
    inspect.signature(CREATE).bind(object(), **call)

    assert request.model == "claude-test"
    assert response.returned_model == "claude-test-returned"
    assert response.input_tokens == 11 and response.output_tokens == 7
    assert ReviewOutput.model_validate_json(raw_text).clauses[0].clause_type == "term"


def test_review_v2_asks_for_the_v2_schema(recording_client: type[_RecordingClient]) -> None:
    adapter = LiveAdapter(model="claude-test")
    with pytest.raises(Exception):
        # The recorder's v1 reply does not validate as v2; the call itself is what is checked.
        adapter.review_v2("CONTRACT TEXT", "nda")
    (call,) = recording_client.calls
    assert call["output_config"]["format"]["schema"] == anthropic.transform_schema(ReviewOutputV2)
    assert call["messages"] == [{"role": "user", "content": live._PROMPT_V2.format(source="CONTRACT TEXT")}]


EMPTY_REVIEW = '{"clauses": [], "risk_flags": [], "citations": []}'


@pytest.mark.parametrize("text, stop_reason, state", [
    ('{"clauses": [{"clause_type": "te', "max_tokens", "truncated"),
    ("I cannot review this contract.", "end_turn", "parse_error"),
    ('{"clauses": "none"}', "end_turn", "parse_error"),
    (f"I cannot review this. An empty review would be {EMPTY_REVIEW}.", "end_turn", "parse_error"),
    (f"{EMPTY_REVIEW} I have to stop here.", "refusal", "parse_error"),
])
def test_a_reply_that_is_no_review_is_kept_in_the_capture(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, text: str, stop_reason: str, state: str
) -> None:
    """Through the real client: `parse` raised on these before any text was recorded."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    sent: list[dict] = []
    client = _local_client(text, sent, stop_reason)
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kwargs: client)
    with pytest.raises(CaptureFailure) as failure:
        capture_attempt(
            LiveAdapter(model="claude-test"), case="nda", run_id="run-test",
            out_dir=tmp_path, origin="live", adapter_id="anthropic", root=ROOT,
        )
    assert len(sent) == 1
    record = json.loads(failure.value.path.read_text(encoding="utf-8"))
    assert record["state"] == state
    assert record["response"]["raw_text"] == text
    assert record["response"]["stop_reason"] == stop_reason
    assert record["response"]["output_tokens"] == 7
    assert record["request"]["prompt"].startswith("You are a contract review assistant.")


def test_missing_sdk_message_names_both_install_forms() -> None:
    assert "uv sync --extra live" in live._MISSING_SDK
    assert 'pip install "contract-eval[live]"' in live._MISSING_SDK
