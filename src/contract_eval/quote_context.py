"""Qualifiers a grounded quotation leaves out.

A quotation can be verbatim, at least three words long and inside the right clause,
and still mislead: it can stop just before the words that limit it. In the bundled NDA,
"The Receiving Party may disclose Confidential Information where disclosure is
required by law, court order, or a competent regulatory authority" reads as a standard
compelled-disclosure carve-out. The next words, "provided that the Receiving Party
first obtains the prior written consent of the Disclosing Party", are what make the
clause a high risk for the discloser.

`omitted_qualifiers` finds such quotations deterministically. For each grounded
citation it reads the rest of the sentence the quotation ends in, the start of the
sentence it begins in, and the opening words of the next sentence in the same
paragraph, and reports every exception or condition marker the quotation leaves out.

It is a diagnostic. An omitted qualifier is a reason to read the clause again; it does
not prove the review's conclusion wrong, because the qualifier may not bear on the
point the quotation supports. It never changes a release decision.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass

from contract_eval.models import Citation
from contract_eval.scorer import (
    MIN_QUOTE_WORDS,
    build_normalized_index,
    normalize_text,
    quote_word_count,
)

# Markers in their normalised form (lower case, punctuation removed). Each pairs with
# the kind of limit it introduces. "including" is deliberately absent: it widens a
# clause rather than limiting it, and nearly every clause contains one.
QUALIFIERS: tuple[tuple[str, str], ...] = (
    ("provided that", "condition"),
    ("provided however", "condition"),
    ("on condition that", "condition"),
    ("only if", "condition"),
    ("unless", "condition"),
    ("subject to", "condition"),
    ("except", "exception"),
    ("save that", "exception"),
    ("save as", "exception"),
    ("other than", "exception"),
    ("excluding", "exception"),
    ("notwithstanding", "override"),
)
_KIND = dict(QUALIFIERS)
_PATTERN = re.compile(r"\b(" + "|".join(re.escape(m) for m, _ in QUALIFIERS) + r")\b")
# The same markers in raw text, where "provided, however" may carry a comma.
_RAW_PATTERN = re.compile(
    r"\b(" + "|".join(r"[\s,]+".join(map(re.escape, m.split())) for m, _ in QUALIFIERS) + r")\b",
    re.IGNORECASE,
)
# A sentence ends at . ; ! ? followed by whitespace or the end, or at a blank line or a
# heading. Clause text in the bundled contracts wraps lines inside a sentence.
_SENTENCE_END = re.compile(r"[.;!?](?=\s|$)|\n\s*\n|\n#")
EXCERPT_CHARS = 160


@dataclass(frozen=True)
class OmittedQualifier:
    """One qualifier near a quotation that the quotation does not include."""

    citation_index: int
    clause_type: str
    quote: str
    marker: str
    kind: str
    position: str  # "after": rest of the same sentence; "before": start of it; "next": next sentence
    excerpt: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _sentence_bounds(source: str, start: int, end: int) -> tuple[int, int]:
    """The raw bounds of the sentence that contains [start, end)."""
    sentence_start = 0
    for match in _SENTENCE_END.finditer(source, 0, start):
        sentence_start = match.end()
    following = _SENTENCE_END.search(source, end)
    sentence_end = following.start() + 1 if following else len(source)
    return sentence_start, sentence_end


def _next_sentence(source: str, sentence_end: int) -> str:
    """The next sentence of the same paragraph, or "" at a paragraph break."""
    rest = source[sentence_end:]
    if not rest.strip() or re.match(r"\s*\n\s*\n|\s*\n#", rest):
        return ""
    following = _SENTENCE_END.search(rest)
    return rest[: following.start() + 1] if following else rest


def _excerpt(text: str) -> str:
    flat = " ".join(text.split()).strip(" ,;:")
    return flat if len(flat) <= EXCERPT_CHARS else flat[: EXCERPT_CHARS - 1].rstrip() + "…"


def _markers(text: str) -> list[str]:
    return [match.group(1) for match in _PATTERN.finditer(normalize_text(text))]


def quotation_omissions(source_text: str, quote: str) -> list[tuple[str, str, str]]:
    """(marker, position, excerpt) for each qualifier near the quote's first occurrence.

    A quote that is not grounded, or shorter than the policy's minimum, returns
    nothing: the release policy already rejects those.
    """
    if quote_word_count(quote) < MIN_QUOTE_WORDS:
        return []
    spans = build_normalized_index(source_text).find_all(normalize_text(quote))
    if not spans:
        return []
    start, end = spans[0]
    sentence_start, sentence_end = _sentence_bounds(source_text, start, end)
    found: list[tuple[str, str, str]] = []
    after = source_text[end:sentence_end]
    for marker in _markers(after):
        found.append((marker, "after", _excerpt(after)))
    # A marker earlier in the sentence limits the quotation only when its own phrase
    # closes before the quotation starts ("Subject to Section 5, the Receiving Party
    # may ..."). Without a comma or colon in between, the quotation is the qualifier's
    # own content ("provided that the Receiving Party first obtains ...").
    before = source_text[sentence_start:start]
    for match in _RAW_PATTERN.finditer(before):
        if re.search(r"[,:]", before[match.end():].lstrip(" ,\n")):
            found.append((normalize_text(match.group(1)), "before", _excerpt(before)))
    following = _next_sentence(source_text, sentence_end)
    opening = normalize_text(following).split(" ")[:4]
    lead = _markers(" ".join(opening))
    if lead and normalize_text(following).startswith(lead[0]):
        found.append((lead[0], "next", _excerpt(following)))
    return found


def omitted_qualifiers(source_text: str, citations: Iterable[Citation]) -> list[OmittedQualifier]:
    """Every exception or condition a review's quotations stop short of, in citation order."""
    results: list[OmittedQualifier] = []
    for index, citation in enumerate(citations, 1):
        for marker, position, excerpt in quotation_omissions(source_text, citation.quote):
            results.append(OmittedQualifier(
                citation_index=index,
                clause_type=citation.clause_type,
                quote=citation.quote,
                marker=marker,
                kind=_KIND[marker],
                position=position,
                excerpt=excerpt,
            ))
    return results
