**Draft. Not approved and not sent.** Note for the owner, to be removed before sending:

- The owner decides whether this goes to Annotator B, and sets the date on sending. The
  sent pack files under `annotations/pack/` are unchanged.
- The text below names no file outside the pack, because Annotator B works from the pack
  alone and the repository holds the answers being withheld.
- `scripts/pack_offsets_helper.py` is corrected in the repository. `OFFSETS_CORRECTIONS` in
  `scripts/build_annotation_pack.py` records the exact difference from the file as sent, and
  `tests/test_pack_offsets_helper.py` checks that there is no other.

---

# Erratum to `offsets.py` (pack `blind-annotation-2026-09-02`, sent 2026-09-06)

To: Annotator B. From: the owner. Date: to be set on sending.

This corrects one point in `offsets.py` as sent. The contracts, the guideline and the
templates are exactly as sent, and nothing here says anything about their content.

## What is wrong

The guideline says that a quote which matches twice comes back as ambiguous. The script as
sent does not always do this. If your quote matches one place character for character, and
the same words also stand elsewhere with the line break in a different position, the script
returns the first place and does not mention the other. This happens with a quote on a
single line and with a quote pasted together with its line break. The position is then
correct for the words you gave, but it may be in a different clause from the one you mean.

Quotes that the script refused were refused correctly.

## What to do

For each position you took from the script, check that it is in the clause you mean. In the
three contracts this can only concern quotes of fewer than ten words.

If a position is wrong, run the script again with a longer quote from the right place, for
example the clause heading together with the first line after it. Take over all three values
it prints: `start`, `end` and `quote`. The `quote` has to be the exact characters at that
position, line break included. Nothing else in your annotation changes.
