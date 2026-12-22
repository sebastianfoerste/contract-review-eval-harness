**Draft. Not approved and not sent.** Note for the owner, to be removed before sending:

- The owner decides whether this goes to Annotator B, and sets the date on sending. The
  erratum changes no file under `annotations/pack/`.
- The text below names no file outside the pack, because Annotator B works from the pack
  alone and the repository holds the answers being withheld.
- `scripts/pack_offsets_helper.py` is corrected in the repository. `OFFSETS_CORRECTIONS` in
  `scripts/build_annotation_pack.py` records the exact difference from the file as sent, and
  `tests/test_pack_offsets_helper.py` checks that there is no other. The guideline text in
  `scripts/build_annotation_pack.py` has the new example command as well; the sent
  `ANNOTATOR_GUIDELINE.md` keeps the old one.

---

# Erratum to `offsets.py` (pack `blind-annotation-2026-09-02`, sent 2026-09-06)

To: Annotator B. From: the owner. Date: to be set on sending.

This corrects two points about `offsets.py` as sent. The contracts, the guideline and the
templates stay exactly as sent, and nothing here assesses the agreements.

## What is wrong

The guideline says that a quote which matches twice comes back as ambiguous. The script as
sent does not always do this. If your quote matches one place character for character, and
the same words also stand elsewhere with the line break in a different position, the script
returns the first place and does not mention the other. This happens with a quote on a
single line and with a quote pasted together with its line break. The position is then
correct for the words you gave, but it may be in a different clause from the one you mean.

Quotes that the script refused were refused correctly.

The example command in the guideline and in the script, `python3 offsets.py nda "Recipient
shall not disclose"`, shows only the form. Those words are not in the NDA, so the script
answers that it cannot find them.

## What to do

For each position you took from the script, check that it is in the clause you mean. In the
three contracts this can only concern quotes of fewer than ten words.

If a position is wrong, run the script again with a longer quote from the right place, for
example the clause heading together with the first line after it. Take over all three values
it prints: `start`, `end` and `quote`. The `quote` has to be the exact characters at that
position, line break included. Nothing else in your annotation changes.
