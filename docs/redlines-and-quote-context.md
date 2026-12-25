# Redlines and quote context

Two additions beside the release policy. Neither changes a release decision.

- **Redline scoring** measures stage two of contract review, the edit itself, against gold redlines.
- **Quote context** names grounded quotations that stop short of an exception or condition.

## Redline scoring

Finding the right risk is stage one. A review can pass it and still fail at the edit: a rewrite of three clean paragraphs to fix one liability cap shows the counterparty a wall of red ink, stalls the negotiation and teaches the lawyer to switch the tool off. `contract-eval redline` scores the edit.

```bash
contract-eval redline redlines/examples/nda_heavy.json --case nda
```

The input is one revised clause per edit, in full and without its section heading (`schemas/redline-review.schema.json`):

```json
{"redlines": [{"clause_type": "notices", "revised": "Notices under this Agreement are effective on receipt by email at the address stated in the signature block."}]}
```

The gold redlines (`redlines/<case>.json`, `schemas/gold-redlines.schema.json`) hold, for each clause the answer set flags, the redline to compare against, the phrases the fix must contain or remove, and why. Each clause is checked for:

| Check | What it measures | Issue code |
| --- | --- | --- |
| Risk closed | every required phrase present (`notice\|notify` accepts either), every phrase that had to go gone | `risk_not_closed`, `redline_missing` |
| Edit footprint | token-level diff ratio = (tokens inserted + tokens deleted) / tokens in the original clause, against the gold redline's ratio plus a slack of 0.15, or the clause's own `max_diff_ratio` | `footprint_exceeded` |
| Defined terms and cross-references | none the original clause uses is lost, unless the gold redline drops it too | `defined_term_lost`, `cross_reference_lost` |
| Obligation words | modal verbs ("shall", "must", "will", "undertakes", "agrees") inserted beyond those the gold redline inserts | `unrequested_obligation_words` |
| Fallback fidelity | for a clause the gold file marks `fallback`, which is replaced as a whole: token similarity to the gold clause of at least 0.85; the footprint does not apply | `fallback_drift` |
| Collateral edits | any change to a clause the gold redlines leave unchanged; their share of all edited tokens is the blast radius | `collateral_edit` |

Two more issue codes concern the input. `unknown_clause` marks a redline whose `clause_type` is not a clause name in the case's answer set. Declared aliases are not applied, so a flagged clause sent under an alias also counts as `redline_missing`. The tokens of an unknown clause do not count toward the blast radius. `duplicate_redline` marks a second redline for the same clause; only the first is scored. Either code alone gives `NEEDS_EDIT`.

Tokens are words and punctuation marks. The decision is `RISK_OPEN` when any risk stays open, `NEEDS_EDIT` when every risk is closed but some other check fails, and `SURGICAL` otherwise. The command exits 1 on `RISK_OPEN`, and with `--fail-on needs-edit` also on `NEEDS_EDIT`.

Why the footprint is relative to the gold redline: a fair limit depends on the clause. Adding a missing carve-out to a short clause can double its length, while a long clause may need one word. The gold redline sets the scale, and the slack allows for different but equally tight wording.

Why fallback clauses are scored differently: a one-sided clause, such as a residuals clause that lets the counterparty use remembered information for a competitor, is not fixed by a surgical edit. The gold redline replaces the whole clause, so the question is fidelity to the replacement.

**Status.** Only the NDA has gold redlines; for the SaaS agreement and the DPA the command exits 2. The NDA's gold redlines were drafted with AI assistance; Annotator A reviewed and adopted them on 2026-12-23. They are one annotator's judgment on one contract, with no second review. They sit outside `ALL_CASES`, every certificate and every release decision. A gold file with status `draft` is marked as a draft on every scorecard and in the playground. `redlines/examples/` holds two synthetic redline sets: `nda_heavy.json` closes every risk with heavier edits than needed (`NEEDS_EDIT`), and `nda_risk_open.json` tidies wording and leaves two risks open (`RISK_OPEN`).

**Limits.** Required phrases are a proxy for "the risk is closed", and the proxy can be wrong in both directions. A fix in other words with the same effect fails the check until the phrase list accepts it. An edit that has the required phrases and none of the phrases that had to go passes even when it leaves the risk open: an NDA assignment clause that allows assignment "without the prior written consent of the Disclosing Party" counts as closed. The diff ratio counts tokens, so it treats a moved sentence as a deletion and an insertion. The obligation-word check is a word list, not an analysis of what the new words oblige. A reviewer still reads every edit, flagged or not.

## Quote context

A quotation can be verbatim, at least three words long and inside the right clause, and still mislead by stopping just before the words that limit it. In the NDA, "The Receiving Party may disclose Confidential Information where disclosure is required by law, court order, or a competent regulatory authority" reads as a standard carve-out. The next words, "provided that the Receiving Party first obtains the prior written consent of the Disclosing Party", are what make the clause a high risk for the discloser.

```bash
contract-eval quote-check my-review.json --case nda
```

For each grounded quotation of at least three words the check reads the rest of its sentence, the start of its sentence and the beginning of the next sentence in the same paragraph, and names the markers it leaves out: conditions ("provided that", "provided, however", "unless", "subject to", "only if", "on condition that"), exceptions ("except", "save that", "save as", "other than", "excluding") and overrides ("notwithstanding"). In the next sentence a marker counts only when it opens the sentence. A marker earlier in the sentence counts only when a comma or colon closes its phrase before the quotation starts ("Subject to Section 5, the Receiving Party may ..."). A quotation of the qualifier's own content ("provided that the Receiving Party first obtains ...") is therefore not flagged, unless that content has a comma or colon of its own before the quotation starts. A quotation whose words occur more than once in the contract is read at their first occurrence, as in the release policy's evidence check, even when the citation names another clause.

It is a diagnostic. An omitted qualifier may not bear on the point the quotation supports, so the check never changes a decision. The answer-key anchors show why: they are locators, and three of them stop before a qualifier, yet the answer-key reviews stay eligible. In the playground the check appears as a Diagnostic finding on the quotation and as a one-line note above the scores.

## In the playground

- **Run the one-word demo** loads the answer key with "the" as every quotation and scores it. The decision box shows the same scores under policy v2, which made the review pilot eligible, and under the current policy, which rejects it.
- **Hidden exception** (NDA and SaaS) quotes one clause only up to the qualifier that makes it a risk and rates it too low. The severity mismatch is a review item; the quote-context note shows why the quotation misled.
- **Redline bench** scores redlines for the NDA against the gold redlines, with the gold, heavy and risk-open examples.
