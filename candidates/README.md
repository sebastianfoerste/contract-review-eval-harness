# Candidate cases

Two synthetic contracts that are not yet part of the evaluated suite:

| Case | Contract | Why it is a candidate |
|---|---|---|
| `nda_de` | German-language NDA, reviewed for the disclosing party | Tests extraction and grounding on German contract text |
| `spa` | English-language SPA excerpt under German law, reviewed for the purchaser | Adds a transactional document type to the NDA, SaaS and DPA cases |

Neither case appears in `ALL_CASES` in `src/contract_eval/cases.py`, so no score,
certificate or robustness run includes them.

`mycounsel/` holds the separate native My Counsel track, which is outside `ALL_CASES`
and every certificate; see [its README](mycounsel/README.md).

## What is missing

The answer sets in `candidates/expected/` are empty by design. The harness claims
hand-authored gold answers, so the clause types, risk flags, severity rationales, aliases
and verbatim anchors for these two contracts have to be written by the reviewing lawyer,
following the structure of `expected/nda.json`.

## Promotion checklist

1. Author `candidates/expected/<case>.json`, including `risk_appetite`.
2. Move the contract to `data/<case>_sample.md` and the answer set to `expected/<case>.json`.
3. Write `fixtures/<case>_stub.json` with deliberately imperfect output, as described in `data/README.md`.
4. Add the case to `ALL_CASES`.
5. Finish as in [Path 1 of the contributing guide](../CONTRIBUTING.md#path-1-add-a-case): add the robustness scenarios and the v2 draft, regenerate the committed artifacts and run `make check`. Review every changed file and commit them. If you have the `contract-eval-web` checkout, run `make web-export` after that commit: the export refuses uncommitted harness inputs, and `web-check`, the last step of `make check`, fails until it has run.
