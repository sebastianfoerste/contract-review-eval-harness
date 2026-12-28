# Regression monitoring across model and tool versions

A new model or tool version is a new reviewer. Before anyone relies on it, score its
reviews of the bundled contracts again and compare them with the reviews of the version
before. `scripts/rescore_reviews.py` does that offline, with the production scorer and no
model call.

It is a diagnostic. It issues no certificate and changes no release decision, and it runs
from a checkout: the wheel does not ship `scripts/`.

## What the other checks cover

| Question | Command | What it compares |
|---|---|---|
| Did the scores of the bundled stub move? | `make regression-check`, also in CI | a fresh `evaluate --case all` run with `examples/regression-baseline.json`, on six metrics |
| Does one captured review still reproduce its number? | `contract-eval score-output --input <capture>.json` | one capture with the answer set embedded in it |
| Does one review pass the release policy? | [`contract-eval score`](score-your-own-tool.md), or the [GitHub Action](ci.md) | one review, no baseline |

None of them takes the saved reviews of two versions of a tool and says what moved.

## 1. Keep one directory of reviews per version

```text
reviews/
  tool-4.1/   nda.json   saas.json   dpa.json
  tool-4.2/   nda.json   saas.json   dpa.json
```

A directory holds `*.json` files of two kinds, at most one scoreable review per bundled
case (`nda`, `saas`, `dpa`):

- **A plain review**, the JSON that [`contract-eval score`](score-your-own-tool.md) takes.
  The file is named after its case: `nda.json`, `nda-2026-12-01.json` or `nda_stub.json`.
- **A captured review**, the envelope `capture_attempt` writes (see
  [live runs, capture and replay](live-runs-and-capture.md)). Its case and the identity of
  the tool are read from the capture, so the file name is free. The capture is verified
  before anything is scored, and a capture that fails verification stops the run. An
  attempt that did not complete is counted and never scored.

Any other `*.json` file in the directory stops the run with exit status 2, as do two
scoreable reviews of one case. A review that is silently skipped would hide the very drop
the comparison is for.

## 2. Re-score the new version against the old one

```bash
uv run python scripts/rescore_reviews.py reviews/tool-4.2 --baseline reviews/tool-4.1
```

Both directories are scored now, by the same scorer against the same answer sets, so a
difference in the report is a difference between the reviews. In this example the NDA
review of `tool-4.2` quotes one more sentence that is not in the contract than the review
of `tool-4.1` does. Both directories hold the bundled stub reviews, one of them edited to
show a regression.

```markdown
# Review drift: REGRESSION

Baseline `tool-4.1`, current `tool-4.2`. Both scored offline with scorer 0.7.0rc1 under `contract-review-eval.strict-legal-release-policy.v2.1`, clause aliases on.

## What the two runs record about the tool

| Field | Baseline | Current |
|---|---|---|
| label | tool-4.1 | tool-4.2 |

## nda: regression

Decision: REJECT -> REJECT (unchanged)

| Decision input | Baseline | Current | Change |
|---|---:|---:|---|
| citation_grounding | 0.889 | 0.800 | **worse** |
| hallucination_count | 1 | 2 | **worse** |
| citation_short_count | 0 | 0 | unchanged |
| clause_precision | 0.917 | 0.917 | unchanged |
| clause_recall | 1.000 | 1.000 | unchanged |
| risk_precision | 0.833 | 0.833 | unchanged |
| risk_recall | 0.833 | 0.833 | unchanged |
| risk_severity_accuracy | 0.600 | 0.600 | unchanged |
| risk_duplicate_flags | none | none | unchanged |
| risk_conflicting_flags | none | none | unchanged |
| risk_flags_without_evidence | none | none | unchanged |

## saas: stable
```

The report continues with the same table for `saas` and `dpa`. The command exits with
status 1, so it can gate a CI job: keep the reviews of the last accepted version in the
repository and compare every new export with them.

To try it on committed files, compare the stub reviews with the stored run CI already
compares against; it prints `# Review drift: STABLE`:

```bash
uv run python scripts/rescore_reviews.py fixtures --baseline examples/regression-baseline.json
```

`examples/captures` is a directory of captured reviews, the three of the 2026-09-01 run:

```bash
uv run python scripts/rescore_reviews.py examples/captures
```

## 3. Read the result

| Status | Meaning | Exit status |
|---|---|---|
| `STABLE` | no input of the release decision differs in any case the baseline records | 0 |
| `DRIFT` | something changed and nothing got worse | 0, or 1 with `--fail-on drift` |
| `REGRESSION` | an input or a decision got worse, or a case the baseline records has no scored review now | 1 |
| | a review, a capture or the baseline could not be read, trusted or compared | 2 |

- **What is compared.** Every input of the [release policy](metrics.md#release-policy),
  eleven today, and the decision itself, per case. The policy registry names the inputs
  and says which direction fails, so a rate that falls, a count that rises and a list that
  grows are `worse`. A list of the same length with other entries is `changed`.
- **A regression does not need the decision to move.** In the example the NDA review is
  rejected before and after. A case can also be a regression while its decision improves,
  when one input rises and another falls; the table shows both.
- **Which cases.** The baseline's. A case only the current run has is named under the
  report and not compared.
- **An older baseline** may lack an input the policy gained later. That input is shown as
  `not in baseline` and is not counted as a change. The baseline's decision cannot be
  rebuilt without it, so the decision is not compared either: a review that is now rejected
  because of that input alone is still `STABLE`. Pass the directory of the earlier reviews
  to have both compared.

| Option | Effect |
|---|---|
| `--baseline PATH` | the earlier version: a directory of its reviews, or a stored `rescored-run.json`. Without it the run is scored and printed, and nothing is compared |
| `--label TEXT` | name of the tool and version that wrote the reviews (default: the directory name) |
| `--out DIR` | also write `rescored-run.json` and, with `--baseline`, `drift-report.json` and `drift-report.md`. Not a directory of reviews: the files written would be read as reviews on the next run. Not the directory of the stored baseline either: its `rescored-run.json` would be overwritten |
| `--format markdown\|json` | what to print |
| `--fail-on regression\|drift` | what exits 1: a score that got worse (default), or any change |

Nothing in these files records when the script ran, so the same reviews give the same
bytes, and `run_sha256` and `report_sha256` seal each file as `result_sha256` seals a
`score` result. A stored run whose `run_sha256` no longer matches is refused as a baseline.

## What the reviews are scored against

- **The contract and the answer set in the checkout**, with the declared clause aliases on,
  as the release policy scores. Both sides of a comparison are measured against the same
  answers.
- **A capture is scored against today's answer set, not the one it embeds.** What has
  moved since the capture was written is listed under `input_drift` in `rescored-run.json`
  (`--out` writes it); the printed Markdown does not show it. To reproduce the number a
  capture had on the day it was written, use
  `contract-eval score-output --allow-input-drift`.
- **A capture of another contract text is refused.** If the text a capture reviewed differs
  from the contract in the checkout, its quotations cannot be checked against that
  contract.
- **A stored run is a baseline only while it was measured the same way.**
  `rescored-run.json` records the scorer version and the SHA-256 of each contract and
  answer set. If one of them differs from the current run, the script stops with exit
  status 2 and asks for the directory of the earlier reviews, because the comparison would
  show a change of scorer or answer set as a change of the tool. The scorer version is the
  package version, which does not move with every change to the scorer: a run stored at an
  earlier commit of the same version passes this check even if the scoring code has changed
  since. Keep the reviews, not only the run. If only the run file is left, `contract-eval
  compare --baseline <run> --candidate <run>` sets two run files side by side on its six
  metrics without that check; a `rescored-run.json` is a run file it reads.

## What the report says about the tool

A captured review records the adapter, the requested and the returned model, the reasoning
effort and the prompt and parser versions. When any of them differs between the two runs,
the report lists it in the table under its first heading, next to the two labels. A plain
review records nothing about the tool that wrote it, so for plain reviews the label is the
only identity: name the directory after the version, or pass `--label`.

## Limits

- **One review per case is one sample.** Model output varies from run to run, so a
  difference between two versions can be that variation and not the version. The script
  reports the difference and does not test it. [`contract-eval
  consistency`](judge-calibration-and-consistency.md#checking-how-reliably-repeated-runs-find-a-risk)
  measures how often repeated runs of one version find each expected risk.
- **Bundled cases only.** A review of your own contract is scored one at a time with
  `contract-eval score --contract <file> --gold <file>`; this script does not compare those.
- **No regression is not a pass.** Two versions that are both rejected can be `STABLE`. The
  release decision of each review is in the run, and
  [what passing means](ci.md#what-passing-means) still applies.
- **No command writes a capture yet.** `capture_attempt` is called from Python only, so most
  directories will hold plain reviews.
