# Case study — contract-review-eval-harness

> Legal AI quality should be measured, not asserted. Synthetic data only; not legal advice.

## Problem
Teams adopt AI contract review on vibes: a demo looks impressive, so it ships. But "looks good" is not a quality bar. The failures that matter to a lawyer — a risk flagged at the wrong severity, a citation to a clause that isn't in the document — are exactly the ones a quick read misses. Without measurement, a firm cannot tell a good model from a confident one.

## Users
A legal engineer, innovation lead, or GC evaluating an AI contract-review tool before rollout — and anyone who needs to defend that decision afterwards.

## Workflow
1. Three synthetic agreements — an NDA, a SaaS agreement and an Art. 28 GDPR data processing agreement — each with a **gold answer set** decided by one lawyer (expected clauses, risks with their severities and written reasons, and a verbatim anchor phrase for each clause).
2. The harness runs the AI output against the gold set.
3. It scores clause coverage (precision/recall), risk identification (precision/recall), severity accuracy and citation grounding, and counts hallucinated citations.
4. It writes a **scorecard** (committed copy: `examples/scorecard.md` + `.json`). The scorecard reports; the release policy decides.
5. An **adversarial campaign** replays eighteen minimal-pair mutations across the three agreements and asks whether the review moved when the contract did.
6. **Span coverage** asks, independently of what the review called anything, whether it quoted from inside every clause of the document.

## Controls
Grounding is checked against the actual document text, not the model's confidence. In the release certificate, any single ungrounded citation forces a **REJECT** regardless of other scores — the harness is deliberately conservative. The clause types, risks and severities in the gold sets are the author's own judgment. Four of the NDA's written severity reasons were redrafted with AI assistance in October 2026, and the author adopted them after a check against the statutes. Every answer is committed, so the benchmark itself is reviewable.

## Evaluation
The bundled NDA run finds every expected clause but **catches a fabricated citation**: a quote saying notices are "deemed received three business days after posting", which appears nowhere in the NDA (citation grounding 8/9). It also rates the free assignment to a competitor LOW and the consent condition on compelled disclosure MEDIUM, where the answer set says HIGH (severity accuracy 0.60). The scorecard reports these failures and says the fabricated citation must be rejected; the release certificate rejects the output. The point of the demo is to catch quietly plausible output a tired reviewer would pass.

Every case makes that gap explicit. The offline stub fixture reaches **0.95 to 0.96 clause F1** across all three, finding every expected clause, against 0.57 to 0.60 severity accuracy. Those figures describe the bundled fixture, not a model. On the DPA it rates an excluded on-site inspection right and a transfer clause carrying no Chapter V mechanism as low risk. On the SaaS agreement it rates a perpetual licence to train models on Customer Personal Data, and an indemnity requiring the customer to cover the provider's own IP infringement, as low risk. A reviewer reading only the coverage number would approve all three.

The adversarial campaign returns **REJECT** against the bundled adapter, and the release certificate rejects all three cases. An instrument that cannot fail proves nothing; this one fails on its own baseline.

## What testing the evaluator found
Two defects sat in the harness and would have been read as facts about the model.

- **Labels.** One captured model output scored 0.522 clause F1 on the NDA with label aliasing off and 0.783 with it on. The bytes were identical. The scorer compared clause names as strings, so a correct review that wrote `definition_of_confidential_information` counted as a miss for `definition`. The harness now also reports span coverage, which ignores labels ([live run](examples/live-run-claude-opus-5-2026-09-01.md)).
- **Quotations.** A review that quoted only the word "the" for every clause scored 1.0 on citation grounding, because grounding is a substring match, and release policy v2 found it eligible for a pilot. Policy v2.1 rejects it: a quotation needs at least three words, and a flagged clause without a quotation from inside it goes to human review ([metrics](docs/metrics.md#short-and-partial-quotes)).

A three-word floor is crude. A real quotation can still stop just before the exception that decides the point, so `contract-eval quote-check` names such quotations as a diagnostic. It matches a list of qualifier words and does not judge what the omitted words mean.

## Beyond issue spotting
Finding a risk and fixing it are scored separately. `contract-eval redline` checks whether an edit closes the risk, how many tokens it changes relative to a gold redline, and whether it touches clauses that needed no change. The NDA's gold redlines were drafted with AI assistance, then reviewed and adopted by the annotator. They are one lawyer's judgment on one contract, and no product has been measured against them ([details](docs/redlines-and-quote-context.md)).

`contract-eval judge-check` measures a team's own pass/fail judge against human labels, and `contract-eval consistency` measures how often repeated runs find each expected risk. Neither has produced a published result: no human labels for a judge exist, and the review output of only one live run per contract is committed ([details](docs/judge-calibration-and-consistency.md)).

## Limitations
It evaluates against structured gold sets for three synthetic agreements totalling thirty-two expected clauses of twenty-nine types; it is not a general contract-understanding benchmark, and it does not read arbitrary contracts end to end. The gold sets encode one reviewer's judgment. A second annotator has agreed to annotate the three contracts blind and was sent the annotation pack on 2026-09-06, but that annotation has not come back. The repository therefore holds the first annotator's candidate obligations and the blind pack, and no second annotation, adjudication or agreement statistic (see [annotations/README.md](annotations/README.md)). Each severity carries a written rationale that can be challenged.

Rationales are not scored. The harness compares severities, not reasoning, so a review that reaches the right severity for the wrong reason scores as correct. The bundled NDA stub does this: it calls the perpetual term "unenforceable in substance", a claim the answer set's rationale deliberately does not make, and still earns the severity point.

Label-based clause scoring still matches on taxonomy names, and an alias map written after observing one run does not transfer to the next. `span_coverage` measures the same output without labels: each gold clause carries a verbatim anchor, owns the region up to the next anchor, and counts as covered when a grounded citation lands inside it. Read the two together, since span coverage measures citation placement rather than comprehension.

Each gold set now states whose review it encodes: party, governing law, objective and risk appetite. All three are conservative reviews for Northwind Materials GmbH under German law, with the GDPR also governing the DPA and the data-protection points of the SaaS agreement: as Disclosing Party to the NDA, as Customer under the SaaS agreement and as Controller under the DPA. A reviewer for the other side (the receiving party, the provider, the processor) or a commercially-minded one would defend different severities on the same clauses, and the gold sets do not yet contain that second perspective. Two NDA scenarios in the adversarial campaign, `nda-term-shortened` and `nda-one-way-definition`, were written before the NDA answer set named the Disclosing Party as its perspective and still encode receiving-side expectations; they await the maintainer (see [annotations/README.md](annotations/README.md)).

## Next steps
Complete the blind second annotation already issued, adjudicate every disagreement in writing and report agreement statistics; add a provider-side gold set over the same SaaS agreement so the effect of perspective on severity is measurable; extend the adversarial campaign to the newly added clause types; decide releases on findings bound to the text they cite, which policy v3 already defines but refuses to do until the gold sets are adjudicated; record repeated live runs so that consistency can be reported.

Three earlier next steps have shipped: the DPA is the third evaluated agreement type, the gold sets carry written severity rationales under a documented annotation guideline, and CI checks that the committed certificate and robustness report still reproduce, so a change to a decision needs a regenerated file in the same diff.
