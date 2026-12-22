"""The adapter protocol.

`review()` is the original contract and stays: the robustness campaign calls it for
every base and mutated contract, once per run, and has no use for capture envelopes.

`capture()` is the provenance-carrying path. It returns what was asked, what came
back, and the raw text, so the caller can persist evidence before parsing. `review()`
is a thin wrapper over it, which keeps one provider integration rather than two.
"""

from typing import Protocol

from contract_eval.capture import ProviderRequest, ProviderResponse
from contract_eval.models import ReviewOutput
from contract_eval.review_v2 import ReviewOutputV2


class Adapter(Protocol):
    def review(self, source_text: str, case: str) -> ReviewOutput: ...

    def review_v2(self, source_text: str, case: str) -> ReviewOutputV2: ...

    def capture(
        self, source_text: str, case: str
    ) -> tuple[ProviderRequest, ProviderResponse, str]: ...
