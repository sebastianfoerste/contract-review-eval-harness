This file is the record of the correction to the annotator guideline of the pack as sent on
2026-09-06. The owner sent it to Annotator B on 2026-12-23. It leaves the pack files under
`annotations/pack/` untouched; `GUIDELINE_CORRECTIONS` in `scripts/build_annotation_pack.py`
records the same correction.

# Erratum to `ANNOTATOR_GUIDELINE.md` (pack `blind-annotation-2026-09-02`, sent 2026-09-06)

To: Annotator B. From: the owner. Date: 2026-12-23.

This corrects one word in the definition of `high` in the guideline as sent. The contracts
and the templates stay exactly as sent, and nothing here assesses the agreements.

## What is wrong

As sent:

    - `high`: the clause defeats a mandatory requirement, removes a right the counterparty
      cannot practically recover, or creates unquantified exposure.

Corrected:

    - `high`: the clause defeats a mandatory requirement, removes a right the client
      cannot practically recover, or creates unquantified exposure.

The client is the party that the `review_context` of each template names. The rest of the
definition stays as sent, and so do `medium` and `low`.

## What to do

If you have not started a contract, use the corrected definition.

If you have already assessed clauses, check two groups again: clauses you rated `high`
because the counterparty loses a right, and clauses you rated lower or did not flag
although the client loses one. Change a severity only where the corrected definition leads
you to a different result. Adjust the rationale in that case, and note in it that the
change follows this erratum. Nothing else in your annotation changes.
