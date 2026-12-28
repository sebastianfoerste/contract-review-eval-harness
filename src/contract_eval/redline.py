"""Scoring the redline step: whether an edit closed the risk, and how much it changed.

Issue spotting is stage one of contract review. Stage two is the edit itself, and a
review can find every risk and still fail there: rewriting three clean paragraphs to fix
one liability cap gives the counterparty a wall of red ink, stalls the negotiation and
teaches the lawyer to stop using the tool. This module scores stage two against gold
redlines: for each clause a proposed redline to compare against.

Per gold clause it checks, deterministically:

- **risk closed**: every phrase the fix must contain is present, and every phrase it
  must remove is gone;
- **edit footprint**: the token-level diff ratio, (tokens inserted + tokens deleted) /
  tokens in the original clause, against the gold redline's own ratio plus a slack;
- **defined terms and cross-references**: none that the original clause uses is lost,
  unless the gold redline drops it too;
- **unrequested obligation words**: modal verbs such as "shall" or "must" the edit
  inserts beyond those the gold redline inserts.

A clause marked `fallback` is scored differently: the gold redline replaces it as a
whole, so fidelity to the gold clause takes the place of the footprint. The other checks
still apply.

Edits to clauses the gold redlines leave unchanged are collateral edits; their share of
all edited tokens is the blast radius. Tokens are words and punctuation marks.

Gold redlines are separate from the answer sets the release policy uses. A gold
redline file carries a status, and a `draft` file has not been reviewed by an
annotator: its results show how the scoring works, not how good a redline is.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from contract_eval import paths
from contract_eval.scorer import normalize_text

REDLINE_SCHEMA = "contract-eval.redline-result.v1"
DEFAULT_SLACK = 0.15
FALLBACK_MIN_FIDELITY = 0.85
MODAL_WORDS = frozenset({"shall", "must", "will", "undertakes", "agrees"})
_TOKEN = re.compile(r"\w+(?:['’-]\w+)*|[^\w\s]")
_DEFINED_IN_PARENS = re.compile(r'\(\s*["“]([^"”]+)["”]\s*\)')
_DEFINED_BY_MEANS = re.compile(r"^([A-Z][\w-]*(?: [A-Z][\w-]*)*) means\b", re.MULTILINE)
_REFERENCE_NUMBER = r"\d+[A-Za-z]?(?:\.\d+)*(?:\([0-9A-Za-z]+\))*"
_CROSS_REFERENCE = re.compile(
    rf"\b(Section|Clause|Article|Annex|Schedule)(?: ({_REFERENCE_NUMBER})"
    rf"|s ({_REFERENCE_NUMBER}(?:(?:,? (?:and|or|to) |, ){_REFERENCE_NUMBER})*))"
)
_HEADING = re.compile(r"^#{1,6} .*$", re.MULTILINE)

RISK_CODES = frozenset({"redline_missing", "risk_not_closed"})


class GoldRedline(BaseModel):
    """The redline an edit of one clause is compared against."""

    gold: str = Field(description="The clause after the edit, in full.")
    mode: Literal["surgical", "fallback"] = Field(
        default="surgical",
        description="surgical: minimal edit inside the clause; fallback: swap in this approved clause.",
    )
    must_include: list[str] = Field(
        default_factory=list,
        description="Phrases the fix must contain; 'notice|notify' accepts either alternative.",
    )
    must_remove: list[str] = Field(
        default_factory=list,
        description="Phrases the fix must remove; with alternatives, every one must be gone.",
    )
    max_diff_ratio: float | None = Field(
        default=None, description="Footprint limit; defaults to the gold ratio plus the slack."
    )
    rationale: str = ""


class GoldRedlines(BaseModel):
    case: str
    status: Literal["draft", "reviewed"]
    comment: str = ""
    clauses: dict[str, GoldRedline]


class RedlineEdit(BaseModel):
    clause_type: str
    revised: str = Field(description="The full clause after the edit.")


class RedlineReview(BaseModel):
    redlines: list[RedlineEdit]


@dataclass
class Diff:
    inserted: int
    deleted: int
    original_tokens: int
    inserted_tokens: list[str] = field(default_factory=list)

    @property
    def edited(self) -> int:
        return self.inserted + self.deleted

    @property
    def ratio(self) -> float:
        return self.edited / self.original_tokens if self.original_tokens else 0.0


def tokens(text: str) -> list[str]:
    return _TOKEN.findall(text)


def token_diff(original: str, revised: str) -> Diff:
    """Tokens inserted and deleted to turn `original` into `revised`."""
    a, b = tokens(original), tokens(revised)
    inserted = deleted = 0
    inserted_tokens: list[str] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag in ("delete", "replace"):
            deleted += i2 - i1
        if tag in ("insert", "replace"):
            inserted += j2 - j1
            inserted_tokens.extend(b[j1:j2])
    return Diff(inserted, deleted, len(a), inserted_tokens)


def fidelity(revised: str, approved: str) -> float:
    """Token similarity, 0 to 1, between an edit and the approved fallback clause."""
    return difflib.SequenceMatcher(None, tokens(revised), tokens(approved), autojunk=False).ratio()


def collapse(text: str) -> str:
    return " ".join(text.split())


def clause_texts(source_text: str, clause_anchors: dict[str, str]) -> dict[str, str]:
    """Each clause's text: the body of the section that contains its anchor.

    The bundled contracts put one clause under each markdown heading, so a section's
    body, with line wraps collapsed, is the clause a redline replaces.
    """
    headings = list(_HEADING.finditer(source_text))
    bodies = [
        source_text[h.end(): headings[i + 1].start() if i + 1 < len(headings) else len(source_text)]
        for i, h in enumerate(headings)
    ]
    found: dict[str, str] = {}
    for clause_type, anchor in clause_anchors.items():
        needle = normalize_text(anchor)
        for body in bodies:
            if needle and needle in normalize_text(body):
                found[clause_type] = collapse(body)
                break
    return found


def defined_terms(source_text: str) -> list[str]:
    """Terms the contract defines: ("Agreement") in parentheses, or "X means" at a line start."""
    terms = set(_DEFINED_IN_PARENS.findall(source_text)) | set(_DEFINED_BY_MEANS.findall(source_text))
    return sorted(terms, key=lambda t: (-len(t), t))


def _contains(text: str, phrase: str) -> bool:
    """True when any '|'-separated alternative of `phrase` occurs, compared normalised."""
    haystack = normalize_text(text)
    needles = [normalize_text(p) for p in phrase.split("|")]
    return any(n and n in haystack for n in needles)


def _lost(original: str, revised: str, gold: str, items: list[str]) -> list[str]:
    """Items the original uses that the edit drops although the gold redline keeps them."""
    return [i for i in items if i in original and i in gold and i not in revised]


def _references(text: str) -> set[str]:
    """Whole references, so "Section 1" is not found inside "Section 12"; a list gives one each."""
    return {
        f"{kind} {number}"
        for kind, single, several in _CROSS_REFERENCE.findall(text)
        for number in re.findall(_REFERENCE_NUMBER, single or several)
    }


@dataclass
class ClauseResult:
    clause_type: str
    status: str  # "gold", "collateral" or "unknown"
    mode: str | None
    redlined: bool
    issues: list[str]
    diff_ratio: float | None
    gold_diff_ratio: float | None
    footprint_limit: float | None
    edited_tokens: int
    fidelity: float | None = None
    missing_phrases: list[str] = field(default_factory=list)
    remaining_phrases: list[str] = field(default_factory=list)
    lost_terms: list[str] = field(default_factory=list)
    lost_cross_references: list[str] = field(default_factory=list)
    unrequested_obligation_words: list[str] = field(default_factory=list)


def _score_gold_clause(
    clause_type: str,
    original: str,
    gold: GoldRedline,
    revised: str | None,
    terms: list[str],
) -> ClauseResult:
    gold_text = collapse(gold.gold)
    gold_diff = token_diff(original, gold_text)
    limit = gold.max_diff_ratio if gold.max_diff_ratio is not None else round(gold_diff.ratio + DEFAULT_SLACK, 4)
    if revised is None:
        return ClauseResult(
            clause_type, "gold", gold.mode, False, ["redline_missing"], None,
            round(gold_diff.ratio, 4), limit if gold.mode == "surgical" else None, 0,
            missing_phrases=list(gold.must_include),
        )
    revised = collapse(revised)
    diff = token_diff(original, revised)
    issues: list[str] = []
    missing = [p for p in gold.must_include if not _contains(revised, p)]
    remaining = [p for p in gold.must_remove if _contains(revised, p)]
    if missing or remaining:
        issues.append("risk_not_closed")
    similarity = None
    if gold.mode == "surgical":
        if diff.ratio > limit + 1e-9:
            issues.append("footprint_exceeded")
    else:
        similarity = round(fidelity(revised, gold_text), 4)
        if similarity < FALLBACK_MIN_FIDELITY:
            issues.append("fallback_drift")
    lost_terms = _lost(original, revised, gold_text, terms)
    lost_refs = sorted((_references(original) & _references(gold_text)) - _references(revised))
    if lost_terms:
        issues.append("defined_term_lost")
    if lost_refs:
        issues.append("cross_reference_lost")
    added = [t.lower() for t in diff.inserted_tokens if t.lower() in MODAL_WORDS]
    allowed = [t.lower() for t in gold_diff.inserted_tokens if t.lower() in MODAL_WORDS]
    extra = list(added)
    for word in allowed:
        if word in extra:
            extra.remove(word)
    if extra:
        issues.append("unrequested_obligation_words")
    return ClauseResult(
        clause_type, "gold", gold.mode, True, issues, round(diff.ratio, 4), round(gold_diff.ratio, 4),
        limit if gold.mode == "surgical" else None, diff.edited, similarity, missing, remaining,
        lost_terms, lost_refs, sorted(extra),
    )


def score_redlines(
    source_text: str,
    clause_anchors: dict[str, str],
    gold: GoldRedlines,
    review: RedlineReview,
) -> dict[str, Any]:
    """Score a set of redlines against gold redlines; returns a JSON-ready result."""
    originals = clause_texts(source_text, clause_anchors)
    unlocatable = sorted(c for c in gold.clauses if c not in originals)
    if unlocatable:
        raise ValueError(f"gold redlines name clauses the contract does not locate: {', '.join(unlocatable)}")
    edits: dict[str, str] = {}
    duplicates: list[str] = []
    for edit in review.redlines:
        if edit.clause_type in edits:
            duplicates.append(edit.clause_type)
        else:
            edits[edit.clause_type] = edit.revised
    terms = defined_terms(source_text)
    clauses: list[ClauseResult] = [
        _score_gold_clause(name, originals[name], spec, edits.get(name), terms)
        for name, spec in gold.clauses.items()
    ]
    for name, revised in edits.items():
        if name in gold.clauses:
            continue
        if name not in originals:
            clauses.append(ClauseResult(name, "unknown", None, True, ["unknown_clause"], None, None, None, 0))
            continue
        diff = token_diff(originals[name], collapse(revised))
        issues = ["collateral_edit"] if diff.edited else []
        clauses.append(ClauseResult(name, "collateral", None, True, issues, round(diff.ratio, 4), 0.0, 0.0, diff.edited))
    edited = sum(c.edited_tokens for c in clauses)
    collateral = sum(c.edited_tokens for c in clauses if c.status == "collateral")
    issues = sorted({i for c in clauses for i in c.issues} | ({"duplicate_redline"} if duplicates else set()))
    if RISK_CODES & set(issues):
        decision = "RISK_OPEN"
    elif issues:
        decision = "NEEDS_EDIT"
    else:
        decision = "SURGICAL"
    surgical = [c for c in clauses if c.status == "gold" and c.mode == "surgical" and c.redlined]
    ratios = [c.diff_ratio for c in surgical if c.diff_ratio is not None]
    golds = [c.gold_diff_ratio for c in surgical if c.gold_diff_ratio is not None]
    payload: dict[str, Any] = {
        "schema": REDLINE_SCHEMA,
        "case": gold.case,
        "gold_status": gold.status,
        "decision": decision,
        "issues": issues,
        "summary": {
            "gold_clauses": len(gold.clauses),
            "redlined_gold_clauses": sum(1 for c in clauses if c.status == "gold" and c.redlined),
            "risks_closed": sum(1 for c in clauses if c.status == "gold" and c.redlined and "risk_not_closed" not in c.issues),
            "mean_diff_ratio": round(sum(ratios) / len(ratios), 4) if ratios else None,
            "mean_gold_diff_ratio": round(sum(golds) / len(golds), 4) if golds else None,
            "edited_tokens": edited,
            "collateral_tokens": collateral,
            "blast_radius": round(collateral / edited, 4) if edited else 0.0,
            "duplicate_redlines": sorted(set(duplicates)),
        },
        "clauses": [asdict(c) for c in clauses],
        "settings": {"slack": DEFAULT_SLACK, "fallback_min_fidelity": FALLBACK_MIN_FIDELITY},
    }
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return {**payload, "result_sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest()}


def load_gold_redlines(case: str, root: Path | None = None) -> GoldRedlines:
    path = paths.resolve_root(root) / paths.redline_gold_file(case)
    if not path.is_file():
        raise FileNotFoundError(f"no gold redlines for case {case!r} (looked for {paths.redline_gold_file(case)})")
    return GoldRedlines.model_validate_json(path.read_bytes())


def has_gold_redlines(case: str, root: Path | None = None) -> bool:
    try:
        return (paths.resolve_root(root) / paths.redline_gold_file(case)).is_file()
    except FileNotFoundError:
        return False


DECISION_NOTES = {
    "SURGICAL": "Every risk is closed and every other check passed.",
    "NEEDS_EDIT": "Every risk is closed, but at least one other check failed.",
    "RISK_OPEN": "At least one risk the gold redlines close is still open.",
}

ISSUE_TEXT = {
    "redline_missing": "no redline for a clause the gold redlines change",
    "risk_not_closed": "a required phrase is missing or a phrase that had to go is still there",
    "footprint_exceeded": "more tokens changed than the gold redline plus the slack",
    "fallback_drift": "the swapped-in clause departs from the approved fallback",
    "defined_term_lost": "a defined term the clause used is gone",
    "cross_reference_lost": "a cross-reference the clause used is gone",
    "unrequested_obligation_words": "obligation words added beyond those in the gold redline",
    "collateral_edit": "a clause the gold redlines leave unchanged was edited",
    "unknown_clause": "a redline uses a clause name the answer set does not have; aliases are not applied",
    "duplicate_redline": "two redlines for the same clause; the first is scored",
}


def _ratio(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.2f}"


def render_redline(result: dict[str, Any]) -> str:
    """The redline scorecard as markdown."""
    s = result["summary"]
    lines = [f"# Redline scorecard: {result['case']}", ""]
    if result["gold_status"] == "draft":
        lines += ["> **Draft gold redlines.** Not yet reviewed by an annotator. The result shows how the "
                  "scoring works; it is not a quality measure.", ""]
    lines += [
        f"**Decision: {result['decision']}.** {DECISION_NOTES[result['decision']]}", "",
        f"Risks closed: {s['risks_closed']}/{s['gold_clauses']} · mean diff ratio {_ratio(s['mean_diff_ratio'])} "
        f"(gold {_ratio(s['mean_gold_diff_ratio'])}) · blast radius {s['blast_radius']:.2f} "
        f"({s['collateral_tokens']} of {s['edited_tokens']} edited tokens outside the clauses to change)", "",
        "| Clause | Mode | Diff ratio | Gold ratio | Limit | Issues |",
        "| --- | --- | ---: | ---: | ---: | --- |",
    ]
    for c in result["clauses"]:
        mode = c["mode"] or c["status"]
        limit = _ratio(c["footprint_limit"]) if c["mode"] == "surgical" else (
            f"fidelity {_ratio(c['fidelity'])}" if c["mode"] == "fallback" else "0.00")
        issues = ", ".join(c["issues"]) or "none"
        lines.append(f"| {c['clause_type']} | {mode} | {_ratio(c['diff_ratio'])} | {_ratio(c['gold_diff_ratio'])} | {limit} | {issues} |")
    detail = [
        f"- `{code}`: {ISSUE_TEXT[code]}" for code in result["issues"]
    ]
    if detail:
        lines += ["", "Issues:", *detail]
    lines += ["", f"Result {result['result_sha256'][:12]} · slack {result['settings']['slack']} · "
              f"fallback fidelity ≥ {result['settings']['fallback_min_fidelity']}", ""]
    return "\n".join(lines)
