# Overview

Moved from the README, which keeps the pitch, a quick start and a short scorecard
excerpt. This page holds the rest: why the harness exists, what it checks, more ways to
run it, how it compares and its limitations.

## Why this exists

"The AI reviews contracts" is a demo, not a claim a reviewer can rely on. This harness scores review output against an expected answer set and counts the failures that matter most in legal work: wrong severity, missed risk, and a citation to text that is not in the document.

One finding from the committed [2026-09-01 live run](../examples/live-run-claude-opus-5-2026-09-01.md): the same captured output scored 0.522 and 0.783 clause F1 on the NDA depending on whether clause labels were aliased, because labels were compared by string equality. The harness now also reports `span_coverage`, which ignores labels. Details in [live runs and capture](live-runs-and-capture.md).

## Other ways to run it

The harness needs [uv](https://docs.astral.sh/uv/) and Python 3.11+.

`make install && make test && make demo` does what the README's quick start does, plus the test suite.

Or skip the clone. The package carries the bundled cases, so `uvx` can run it straight from GitHub:

```bash
uvx --from git+https://github.com/sebastianfoerste/contract-review-eval-harness contract-eval evaluate --case nda
```

PyPI: **coming**. The `contract-eval` package is not published yet.

## Score your own tool

Export your tool's review as plain JSON in the shape of [`schemas/review-output.schema.json`](../schemas/review-output.schema.json), then score it against a bundled contract:

```bash
uv run contract-eval score my-review.json --case nda   # exit 1 on REJECT
```

Or against your own contract and answer set, which never leave your machine:

```bash
uv run contract-eval score my-review.json --contract my-nda.md --gold my-nda.json
```

The scorer is the same either way. A result on your own answer set is marked *comparison only, not certifiable*, because the harness has not reviewed that answer set. See [score your own tool](score-your-own-tool.md).

To gate a pull request, use the repository's GitHub Action, which fails the job on `REJECT` and writes every scorecard to the job summary. See [CI](ci.md).

## The example output, explained

The README shows selected rows of a real run of `evaluate --case nda` (the offline stub adapter, NDA case). The full scorecard is in [`examples/scorecard.md`](../examples/scorecard.md) and `.json`, and each row's formula, denominator and edge cases are defined in [metrics.md](metrics.md).

The citation that fails is the stub's claim, in [`fixtures/nda_stub.json`](../fixtures/nda_stub.json), for the `notices` clause:

> `"notices shall be deemed received three business days after posting"`

That sentence is not in [`data/nda_sample.md`](../data/nda_sample.md), so it counts as a hallucination. Any ungrounded citation is a hard `REJECT` under the release policy. The other eight quotes (for example `"shall remain in effect in perpetuity"` for the `term` clause) match exact spans of the contract.

The same stub reaches 0.95 to 0.96 clause F1 on all three bundled contracts, against 0.57 to 0.60 severity accuracy. It finds every expected clause but under-rates real risks, so a reviewer reading only the coverage number would approve it.

## What it checks

- Clause precision and recall, and clause coverage by source span independent of the review's vocabulary.
- Risk precision, recall and F1 (over-flagging is penalised), severity accuracy with the number of risks rated too low and too high, and duplicate or self-contradicting flags.
- Citation grounding as an exact span of the normalised source; unsupported or fabricated citations.
- Adversarial minimal-pair changes: critical false reassurance, required abstention, instruction injection, semantic invariance, repeated-run consistency.
- Input drift and suite-level release eligibility (`PILOT_ELIGIBLE`, `HUMAN_REVIEW_REQUIRED`, `REJECT`).
- Redline edits against gold redlines (NDA only), and quotations that stop before an exception. See [redlines and quote context](redlines-and-quote-context.md).
- Your own pass/fail judge against human labels, and how often repeated runs find each expected risk. See [judge calibration and consistency](judge-calibration-and-consistency.md).
- Matter review: several documents read for one client, scored on conflicts between them, the position to take on each term, and the questions the file cannot answer. It runs from a checkout, and the first matter's answers are drafts. See [matter evaluation](MATTER_EVALUATION.md).

`make test` is a regression gate, not an approval: a green CI run is not an approved benchmark result. The release policy is the eligibility decision, and the release certificate records it for the bundled reviews. See [certificate and robustness](certificate-and-robustness.md).

## More commands

```bash
uv run python -m contract_eval evaluate --case saas   # nda | saas | dpa | all
make certificate && make certificate-verify           # release certificate
make robustness && make robustness-check              # adversarial campaign
make matter-demo                                      # matter pipeline on a toy matter
```

Optional live-model run (needs `uv sync --extra live` and `ANTHROPIC_API_KEY`; see [live runs](live-runs-and-capture.md)). Other providers run through `--adapter openai-compatible --base-url <url> --model <id>` (OpenAI, Azure, Mistral, vLLM, Ollama), and `--adapter command --command 'python my_wrapper.py'` wraps your own product. Captures written by `capture_attempt` (Python only; no command calls it yet) record the latency and, when `CONTRACT_EVAL_USD_PER_MTOK_INPUT` and `_OUTPUT` are both set and the provider reports token counts, a cost estimate.

## Demo and links

- Actual output of `make demo`, rendered as an image: [`docs/demo.png`](demo.png)
- [Leaderboard](../examples/leaderboard.md): every committed review output re-scored by the production scorer and decided by the release policy (`make leaderboard`)
- [Quickstart notebook](../examples/quickstart.ipynb) [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/sebastianfoerste/contract-review-eval-harness/blob/main/examples/quickstart.ipynb), no install needed
- [Results site](https://sebastianfoerste.github.io/contract-review-eval-harness/): the scorecard, release certificate, live run, leaderboard and robustness report as web pages, rebuilt from the committed evidence on every push to `main`. Read-only, nothing to install.
- [Playground](https://sebastianfoerste.github.io/contract-review-eval-harness/playground/): paste your tool's review JSON, pick a bundled contract and score it in the browser, or score redlines of the NDA. It runs the package wheel through Pyodide, so the exported JSON matches `contract-eval score` byte for byte, and nothing you paste leaves the tab.
- [Release certificate](../examples/release-certificate.md)
- [Adversarial robustness report](../examples/adversarial-robustness-report.md) and its [HTML view](../examples/adversarial-robustness-report.html)
- [Live-run snapshot, 2026-09-01](../examples/live-run-claude-opus-5-2026-09-01.md)
- [Case study](../CASE_STUDY.md), [verification manifest](verification-manifest.json), [reviewer guide](reviewer-guide.md), [annotation guideline](ANNOTATION_GUIDELINE.md), [project architecture](PROJECT_ARCHITECTURE.md), [customer workflow](customer-workflow.md)
- Web explorer (Evidence Lab): [`contract-eval-web`](https://github.com/sebastianfoerste/contract-eval-web), a separate public repository. It has no hosted demo; its README describes running the app locally. See [evidence-lab.md](evidence-lab.md).

## More detail

- [Metric reference: formulas, denominators and release impact](metrics.md)
- [Score your own tool](score-your-own-tool.md) and [gate CI on it](ci.md)
- [Release certificate, gates and robustness lab](certificate-and-robustness.md), and [verifying the certificate offline](certificate-verification.md)
- [Live runs, capture and replay](live-runs-and-capture.md)
- [Regression monitoring across model and tool versions](regression-monitoring.md)
- [Redlines and quote context](redlines-and-quote-context.md)
- [Judge calibration and run consistency](judge-calibration-and-consistency.md)
- [Gold sets, v1/v2 upgrade, evidence-bound scoring, gold schema v2](gold-sets-and-evidence.md)
- [Evidence Lab and parity vectors](evidence-lab.md)
- [Matter evaluation: several documents, rounds and conditions for one client](MATTER_EVALUATION.md)

## How this compares

| Project | What it is | How answers are graded | Test data |
|---|---|---|---|
| [Vals Legal AI Report](https://www.vals.ai/industry-reports/vlair-2-27-25) (Vals AI) | A published report comparing legal AI tools with a lawyer baseline | An LLM graded the answers | Mostly private; a selection of question-answer pairs is published |
| [DeepEval](https://deepeval.com/docs/metrics-hallucination) | A generic evaluation framework for LLM applications | Its `HallucinationMetric` uses an LLM as the judge by default; its docs also offer a `system_one` eval mode in which no LLM is called | Your own |
| [LegalBench](https://github.com/HazyResearch/legalbench) and [CUAD](https://github.com/The-Atticus-Project/cuad) | Datasets for testing model capability | Against the dataset's labels | Public |
| This harness | A release gate for a contract-review product | Deterministic code, no LLM grader: citations must be exact spans of the contract (any miss is an automatic `REJECT`), and over-flagging lowers risk precision | Open synthetic answer sets, plus your own private ones |

The Vals row describes the February 2025 report, which covers seven tasks, among them redlining and document Q&A, and so comes closest to contract review. A newer [legal-research edition](https://www.vals.ai/industry-reports/vlair-10-14-25), updated 14 October 2025, covers legal research only: four products against a lawyer baseline, with the answers graded blind by lawyers and law librarians rather than by an automated system.

Not to be confused with this package: [ContractEval](https://arxiv.org/abs/2508.03080) (arXiv 2508.03080, August 2025) is an unrelated benchmark paper that assesses 4 proprietary and 15 open-source LLMs on clause-level legal risk identification in commercial contracts using CUAD. Its [full text](https://arxiv.org/html/2508.03080) scores correctness with F1 and F2, output effectiveness with the average Jaccard similarity on positive cases, and a "laziness" rate, the share of cases where the model answers "no related clause" although a relevant clause exists; the abstract reports that open-source models do this more often. It measures model capability on a public dataset; it is not a release gate.

LegalBench and CUAD measure what a model can do. They are not a release gate for a review product. This harness also writes a [release certificate](certificate-and-robustness.md) that records the decision and the inputs it was made on.

Mathias Bock's [critique of the Vals report](https://bockster.substack.com/p/reviewing-the-review-a-critical-look) raises, among other points, the use of an LLM grader, the lack of a penalty for false positives, and the missing coverage of civil-law and non-English contracts. The design answers the first two: no LLM grades a review here, and a false positive lowers risk precision and sends the case to human review. The third is open work: a German-language NDA and an SPA under German law are waiting in [`candidates/`](../candidates/README.md), with answer sets still to be written.

## Part of the EU regulation as code suite

Open tools by [@sebastianfoerste](https://github.com/sebastianfoerste) that treat EU financial and AI regulation as code:

- [awesome-eu-fintech-regulation](https://github.com/sebastianfoerste/awesome-eu-fintech-regulation)
- **contract-review-eval-harness** (this repo)
- [legal-function-operating-system](https://github.com/sebastianfoerste/legal-function-operating-system)
- [eu-ai-act-classifier](https://github.com/sebastianfoerste/eu-ai-act-classifier)
- [micar-whitepaper-linter](https://github.com/sebastianfoerste/micar-whitepaper-linter)
- [eu-reg-mcp](https://github.com/sebastianfoerste/eu-reg-mcp)
- [micar-register-observatory](https://github.com/sebastianfoerste/micar-register-observatory)

## Limitations and safety

- **Synthetic data.** Every contract under `data/` and every matter document under `matters/` is fabricated for evaluation. No real agreement, client or personal data.
- **Single annotator.** The gold sets encode one reviewer's judgment; no second-annotator review or blind adjudication yet. The blind pack was sent on 2026-09-06 and has not come back. That reviewer is a hard external dependency for gold schema v2.
- **Bounded scope.** Three contract types (NDA, SaaS, DPA), thirty-two expected clauses of twenty-nine types and eighteen perturbations. Not a general contract-understanding benchmark.
- **Review-gated, not legal advice.** Every flagged risk and citation must be confirmed by a qualified lawyer. Pilot eligibility never authorizes autonomous contract reliance.
- Live-model output is non-deterministic; a committed live run is a dated snapshot, not a stable benchmark.
- [Legal currency ledger](legal-currency.md): the provisions the gold sets and documentation cite, each with its source and the date it was last verified.

Human-authored legal judgment: AI tools assisted the implementation. The gold answer sets, risk taxonomy, clause types and grounding rules are the author's. Four NDA severity rationales were redrafted with AI assistance in October 2026, and the author adopted them after a check against the statutes. The NDA's gold redlines were drafted with AI assistance, and the author reviewed and adopted them, with no second review ([details](redlines-and-quote-context.md#redline-scoring)). The six documents written for the first matter were drafted with AI assistance, as [matter evaluation](MATTER_EVALUATION.md) records. Stack: Python, Pydantic, pytest, uv. See [SECURITY.md](../SECURITY.md), [PRIVACY.md](../PRIVACY.md), [CONTRIBUTING.md](../CONTRIBUTING.md), [LICENSE](../LICENSE).
