**Draft. Not approved and not sent.** Note for the owner, to be removed before sending:

- The owner decides whether this goes to Annotator B, and sets the date on sending. The
  erratum changes no file under `annotations/pack/`.
- The owner decided on 2026-12-22 that severity is judged for the client.
  `docs/ANNOTATION_GUIDELINE.md` and the guideline text in
  `scripts/build_annotation_pack.py` have the corrected word. `GUIDELINE_CORRECTIONS`
  records the exact difference from the file as sent, and
  `tests/test_annotation_pack_guideline.py` checks that there is no other.
- If the `offsets.py` erratum goes out as well, delete "the guideline" from its sentence
  on what stays as sent.

---

# Erratum to `ANNOTATOR_GUIDELINE.md` (pack `blind-annotation-2026-09-02`, sent 2026-09-06)

To: Annotator B. From: the owner. Date: to be set on sending.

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
