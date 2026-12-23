# Contract review leaderboard

**Generated from committed review outputs. Do not edit by hand.**

Regenerate with `make leaderboard`. Leaderboard digest: `059204f54e8e8ea47cabd198ad9094399586a1d002268e0287229e8115be7917`.

- Release policy: `contract-review-eval.strict-legal-release-policy.v2.1`
- Declared clause aliases: on
- Date is when the output was produced. Harness is the scorer version that
  computed the row, the same for every row; it is not the version that produced the output.
- Scores are means across a row's cases; hallucinations are summed.
- Verdict is the worst case decision; per-case decisions are in `leaderboard.json`.
- Attempts is completed out of attempted captures of the row's run. Only completed
  captures are scored. † marks a row whose run has an attempt that did not complete.
  The count covers the whole run, even when it crosses midnight UTC and fills two
  dated rows. It reads n/a when a case of the row has no capture, unless an attempt
  of the run did not complete.
- Cost is the run's total across its cases and latency the mean per case; both
  read n/a unless every capture in the row records them.
- Synthetic contracts only. A verdict here ranks committed outputs for comparison;
  it is not a release certificate and establishes no fitness for contract review.

| Rank | Tool / model | Kind | Date | Harness | Attempts | Clause F1 | Span coverage | Risk F1 | Severity accuracy | Citation grounding | Hallucinations | Cost (USD) | Latency (ms) | Verdict |
|---:|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | claude-opus-5 | captured | 2026-09-01 | 0.7.0rc1 | 3/3 | 0.692 | 0.967 | 0.560 | 0.889 | 1.000 | 0 | n/a | n/a | HUMAN_REVIEW_REQUIRED |
| 2 | stub adapter (deterministic baseline) | baseline | n/a | 0.7.0rc1 | n/a | 0.955 | 0.718 | 0.922 | 0.590 | 0.884 | 3 | n/a | n/a | REJECT |

## Per-case decisions

| Tool / model | Date | Case | Decision | Blockers | Review items |
|---|---|---|---|---:|---:|
| claude-opus-5 | 2026-09-01 | dpa | HUMAN_REVIEW_REQUIRED | 0 | 4 |
| claude-opus-5 | 2026-09-01 | nda | HUMAN_REVIEW_REQUIRED | 0 | 4 |
| claude-opus-5 | 2026-09-01 | saas | HUMAN_REVIEW_REQUIRED | 0 | 5 |
| stub adapter (deterministic baseline) | n/a | dpa | REJECT | 2 | 3 |
| stub adapter (deterministic baseline) | n/a | nda | REJECT | 2 | 4 |
| stub adapter (deterministic baseline) | n/a | saas | REJECT | 2 | 4 |

## Capture attempts

Every committed capture is one attempt. A run in which no attempt completed has no
row in the ranking; the Row column then reads none. Imported captures were made after
the run from preserved output, so an attempt that failed in that run may have left no
record.

| Run | Adapter | Date | Row | Attempted | Completed | Not completed | Imported |
|---|---|---|---|---:|---:|---|---:|
| `legacy-2026-09-01` | live | 2026-09-01 | claude-opus-5 | 3 | 3 | none | 3 |
