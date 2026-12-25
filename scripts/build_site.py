"""Render the committed evidence into a static site for GitHub Pages.

    python scripts/build_site.py               # writes site/
    python scripts/build_site.py --out public

The site is a reading copy of committed files, so it adds no claim of its
own: each page is one committed Markdown file rendered to HTML, and the robustness
report and the beginner's guide, already self-contained HTML files, are copied byte
for byte.

Only the standard library is used, because the build has to run offline and a
Markdown package would be a new dependency for a handful of constructs. The
renderer covers what these files use (headings, paragraphs, pipe tables, lists,
fenced and inline code, links, bold and italic) and escapes every piece of source
text, so a quote lifted from a contract can never become markup on the page.
Output carries no build time, so the same inputs produce the same bytes.

With `--wheel`, the site also carries the playground: the static page in
`playground/`, the package wheel it installs into Pyodide, and `samples.json`
with the bundled contracts, the example reviews for each case and example redline
sets for the NDA. The examples are built with the package's own scorer, which is the
one import outside the standard library.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "site"
PLAYGROUND = ROOT / "playground"
PLAYGROUND_FILES: tuple[str, ...] = ("index.html", "styles.css", "app.mjs", "runtime.mjs", "score.py")
WHEEL_MARKER = "{{WHEEL}}"
SITE_TITLE = "contract-review-eval-harness"
REPOSITORY_URL = "https://github.com/sebastianfoerste/contract-review-eval-harness"


@dataclass(frozen=True)
class Page:
    source: str
    output: str
    title: str
    summary: str


PAGES: tuple[Page, ...] = (
    Page(
        "examples/scorecard.md",
        "scorecard.html",
        "Scorecard",
        "The deterministic stub reviewing the synthetic NDA, scored and gated.",
    ),
    Page(
        "examples/release-certificate.md",
        "release-certificate.html",
        "Release certificate",
        "The release policy's decision across every bundled case, with its failure register.",
    ),
    Page(
        "examples/live-run-claude-opus-5-2026-09-01.md",
        "live-run-claude-opus-5-2026-09-01.html",
        "Live run, 2026-09-01",
        "One captured model run, re-scored offline with aliases off and on.",
    ),
    Page(
        "examples/leaderboard.md",
        "leaderboard.html",
        "Leaderboard",
        "Every committed review output re-scored and decided by the release policy.",
    ),
)

# Already complete, self-contained pages; copied as-is so the robustness report's
# digest still matches and tests/test_beginners_guide.py checks what is served.
COPIED: tuple[Page, ...] = (
    Page(
        "docs/beginners-guide.html",
        "beginners-guide.html",
        "Beginner's guide",
        "What the harness does and how it grades a review, explained through the bundled NDA.",
    ),
    Page(
        "examples/adversarial-robustness-report.html",
        "adversarial-robustness-report.html",
        "Adversarial robustness report",
        "Whether the stub's review changes as it should when the contract is altered.",
    ),
)

STYLE = """
body { font: 16px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
  color: #1f2328; background: #ffffff; max-width: 72rem; margin: 0 auto; padding: 1.5rem; }
nav { font-size: 0.9rem; margin-bottom: 1.5rem; }
a { color: #0550ae; }
h1, h2, h3 { line-height: 1.25; }
h1 { border-bottom: 1px solid #d0d7de; padding-bottom: 0.3rem; }
code { font: 0.875em ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  background: #f6f8fa; padding: 0.1em 0.3em; border-radius: 4px; overflow-wrap: anywhere; }
pre { background: #f6f8fa; padding: 0.8rem; overflow-x: auto; border-radius: 6px; }
pre code { padding: 0; background: none; }
.table-wrap { overflow-x: auto; }
table { border-collapse: collapse; margin: 1rem 0; font-size: 0.9rem; }
th, td { border: 1px solid #d0d7de; padding: 0.35rem 0.6rem; vertical-align: top; }
th { background: #f6f8fa; }
blockquote { margin: 0; padding: 0 1rem; color: #59636e; border-left: 0.25rem solid #d0d7de; }
footer { margin-top: 2.5rem; font-size: 0.85rem; color: #59636e; }
""".strip()

_SAFE_URL = re.compile(r"^(https?://|mailto:|#|[^:]*$)", re.IGNORECASE)
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_ORDERED = re.compile(r"^\s*\d+[.)]\s+(.*)$")
_UNORDERED = re.compile(r"^\s*[-*+]\s+(.*)$")
_TABLE_DIVIDER = re.compile(r"^\s*\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)*\|?\s*$")
_RULE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")


def _emphasis(text: str) -> str:
    """Bold and italic on text that is already escaped."""
    text = re.sub(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"__(?=\S)(.+?)(?<=\S)__", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*(?=\S)(.+?)(?<=\S)\*(?![\w*])", r"<em>\1</em>", text)
    return re.sub(r"(?<![\w_])_(?=\S)(.+?)(?<=\S)_(?![\w_])", r"<em>\1</em>", text)


def _links(text: str) -> str:
    """Links in raw text, escaped piecewise. Unsafe targets keep only their label."""
    out: list[str] = []
    last = 0
    for match in re.finditer(r"\[([^\]]+)\]\(([^)\s]+)\)", text):
        out.append(_emphasis(html.escape(text[last : match.start()])))
        label = _emphasis(html.escape(match.group(1)))
        url = match.group(2)
        if _SAFE_URL.match(url):
            out.append(f'<a href="{html.escape(url, quote=True)}">{label}</a>')
        else:
            out.append(label)
        last = match.end()
    out.append(_emphasis(html.escape(text[last:])))
    return "".join(out)


def inline(text: str) -> str:
    """Render one line of inline Markdown. Code spans are escaped and never formatted."""
    parts = re.split(r"(`+)(.+?)\1", text)
    out: list[str] = []
    # re.split with two groups yields: text, fence, code, text, fence, code, ...
    for index in range(0, len(parts), 3):
        out.append(_links(parts[index]))
        if index + 2 < len(parts):
            out.append(f"<code>{html.escape(parts[index + 2].strip())}</code>")
    return "".join(out)


def _cells(line: str) -> list[str]:
    row = line.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|") and not row.endswith("\\|"):
        row = row[:-1]
    return [cell.strip().replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", row)]


def _alignments(divider: str) -> list[str | None]:
    result: list[str | None] = []
    for cell in _cells(divider):
        if cell.startswith(":") and cell.endswith(":"):
            result.append("center")
        elif cell.endswith(":"):
            result.append("right")
        elif cell.startswith(":"):
            result.append("left")
        else:
            result.append(None)
    return result


def _table(header: str, divider: str, rows: list[str]) -> str:
    aligns = _alignments(divider)

    def cell(tag: str, text: str, index: int) -> str:
        align = aligns[index] if index < len(aligns) else None
        attr = f' style="text-align: {align}"' if align else ""
        return f"<{tag}{attr}>{inline(text)}</{tag}>"

    head = "".join(cell("th", text, i) for i, text in enumerate(_cells(header)))
    body = "\n".join(
        "<tr>" + "".join(cell("td", text, i) for i, text in enumerate(_cells(row))) + "</tr>"
        for row in rows
    )
    return (
        '<div class="table-wrap"><table>\n'
        f"<thead><tr>{head}</tr></thead>\n<tbody>\n{body}\n</tbody>\n</table></div>"
    )


def _starts_block(lines: list[str], i: int) -> bool:
    line = lines[i]
    return bool(
        not line.strip()
        or line.lstrip().startswith("```")
        or _HEADING.match(line)
        or _RULE.match(line)
        or _UNORDERED.match(line)
        or _ORDERED.match(line)
        or line.lstrip().startswith(">")
        or (line.lstrip().startswith("|") and i + 1 < len(lines) and _TABLE_DIVIDER.match(lines[i + 1]))
    )


def render_markdown(text: str) -> str:
    """Render the Markdown subset the committed reports use into escaped HTML."""
    lines = text.replace("\r\n", "\n").split("\n")
    blocks: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        if stripped.startswith("```"):
            language = stripped[3:].strip().split(" ")[0]
            code: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1  # the closing fence, or the end of an unclosed block
            cls = f' class="language-{html.escape(language, quote=True)}"' if language else ""
            blocks.append(f"<pre><code{cls}>{html.escape(chr(10).join(code))}</code></pre>")
            continue
        heading = _HEADING.match(line)
        if heading:
            level = len(heading.group(1))
            blocks.append(f"<h{level}>{inline(heading.group(2))}</h{level}>")
            i += 1
            continue
        if _RULE.match(line):
            blocks.append("<hr>")
            i += 1
            continue
        if stripped.startswith("|") and i + 1 < len(lines) and _TABLE_DIVIDER.match(lines[i + 1]):
            header, divider = line, lines[i + 1]
            i += 2
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(lines[i])
                i += 1
            blocks.append(_table(header, divider, rows))
            continue
        if stripped.startswith(">"):
            quoted = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quoted.append(lines[i].strip()[1:].lstrip())
                i += 1
            blocks.append(f"<blockquote>\n{render_markdown(chr(10).join(quoted))}\n</blockquote>")
            continue
        for pattern, tag in ((_UNORDERED, "ul"), (_ORDERED, "ol")):
            if pattern.match(line):
                items: list[str] = []
                while i < len(lines) and pattern.match(lines[i]):
                    items.append(pattern.match(lines[i]).group(1))
                    i += 1
                    # A wrapped item continues on indented lines that start no new block.
                    while i < len(lines) and lines[i].startswith((" ", "\t")) and not _starts_block(lines, i):
                        items[-1] += " " + lines[i].strip()
                        i += 1
                body = "\n".join(f"<li>{inline(item)}</li>" for item in items)
                blocks.append(f"<{tag}>\n{body}\n</{tag}>")
                break
        else:
            paragraph = [stripped]
            i += 1
            while i < len(lines) and not _starts_block(lines, i):
                paragraph.append(lines[i].strip())
                i += 1
            blocks.append(f"<p>{inline(' '.join(paragraph))}</p>")
    return "\n".join(blocks)


def _document(title: str, body: str, *, source: str | None = None) -> str:
    nav = '<nav><a href="index.html">All reports</a></nav>\n' if source else ""
    origin = (
        f'Rendered from <a href="{REPOSITORY_URL}/blob/main/{html.escape(source, quote=True)}">'
        f"<code>{html.escape(source)}</code></a>. "
        if source
        else ""
    )
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{html.escape(title)} · {SITE_TITLE}</title>\n"
        f"<style>\n{STYLE}\n</style>\n</head>\n<body>\n{nav}<main>\n{body}\n</main>\n"
        f"<footer>{origin}Synthetic contracts only; generated by "
        f'<a href="{REPOSITORY_URL}">{SITE_TITLE}</a>.</footer>\n'
        "</body>\n</html>\n"
    )


PLAYGROUND_PAGE = Page(
    "playground/index.html",
    "playground/",
    "Playground",
    "Score your own review JSON against a bundled case, or redlines of the NDA, in the browser, with the same scorer.",
)


def _index(*, playground: bool = False) -> str:
    pages = (*PAGES, *COPIED, *((PLAYGROUND_PAGE,) if playground else ()))
    items = "\n".join(
        f'<li><a href="{html.escape(page.output, quote=True)}">{html.escape(page.title)}</a>'
        f" — {html.escape(page.summary)}</li>"
        for page in pages
    )
    body = (
        f"<h1>{SITE_TITLE}</h1>\n"
        "<p>A deterministic, offline harness that scores AI contract reviews against "
        "hand-authored answer sets. These pages are rendered from files committed in the "
        "repository. On every change, CI regenerates the leaderboard, the robustness report "
        "and, from stored captures, the live-run report, and compares them with the committed "
        "copies.</p>\n"
        f"<ul>\n{items}\n</ul>\n"
        f'<p>Source, tests and the release policy: <a href="{REPOSITORY_URL}">{REPOSITORY_URL}</a>.</p>'
    )
    return _document(SITE_TITLE, body)


def _title(contract: str) -> str:
    heading = next((line for line in contract.splitlines() if line.startswith("# ")), "# Contract")
    return heading[2:].replace("(SYNTHETIC)", "").strip()


# A review that names a risk correctly but quotes the clause only up to the qualifier
# that makes it a risk, and so rates it too low. Only where the omitted words decide the
# severity: the DPA's one qualifier repeats Art. 28(3)(a) GDPR and decides nothing.
HIDDEN_EXCEPTION: dict[str, dict[str, str]] = {
    "nda": {
        "clause_type": "permitted_disclosure",
        "quote": "The Receiving Party may disclose Confidential Information where disclosure is required by law, "
                 "court order, or a competent regulatory authority",
        "severity": "low",
        "rationale": "A standard carve-out for disclosure that law, a court or a regulator compels.",
    },
    "saas": {
        "clause_type": "auto_renewal",
        "quote": "This Agreement renews automatically for successive twelve (12) month terms",
        "severity": "low",
        "rationale": "A standard annual renewal.",
    },
}


def playground_samples(root: Path = ROOT) -> dict:
    """The bundled contracts and the example reviews per case.

    `stub` is the deliberately imperfect fixture, which the policy rejects for its
    fabricated citation. `grounded` drops every ungrounded citation from it, which
    leaves the review items for a human. `answer_key` restates the answer set as a
    review, quoting each clause anchor, and is the only one eligible for a pilot.
    `one_word` is the answer key quoting only "the" for every clause: policy v2 made it
    pilot eligible, the current policy rejects it. `hidden_exception`, where a case has
    one, quotes a clause only up to the qualifier that makes it a risk. A case with gold
    redlines also carries three example redline sets for the redline bench.
    """
    from contract_eval.redline import RedlineEdit, RedlineReview, has_gold_redlines, load_gold_redlines
    from contract_eval import paths
    from contract_eval.api import load_case
    from contract_eval.cases import ALL_CASES
    from contract_eval.scorer import grounded_span

    cases = {}
    for name in ALL_CASES:
        case = load_case(name, root=root)
        expected = case.expected
        stub = json.loads((root / paths.fixture_file(name)).read_text(encoding="utf-8"))
        grounded = {
            **stub,
            "citations": [c for c in stub["citations"] if grounded_span(case.source_text, c["quote"]) is not None],
        }
        grounded.pop("_comment", None)
        answer_key = {
            "clauses": [
                {"clause_type": clause, "text": f"The {clause.replace('_', ' ')} clause."}
                for clause in expected.clause_types
            ],
            "risk_flags": [
                {"clause_type": clause, "severity": severity, "rationale": expected.severity_rationale[clause]}
                for clause, severity in expected.risk_flags.items()
            ],
            "citations": [
                {"quote": anchor, "clause_type": clause} for clause, anchor in expected.clause_anchors.items()
            ],
            "abstentions": [],
        }
        one_word = {**answer_key, "citations": [{"quote": "the", "clause_type": clause} for clause in expected.clause_types]}
        reviews = {"stub": stub, "grounded": grounded, "answer_key": answer_key, "one_word": one_word}
        hidden = HIDDEN_EXCEPTION.get(name)
        if hidden:
            clause = hidden["clause_type"]
            reviews["hidden_exception"] = {
                **answer_key,
                "risk_flags": [
                    {**flag, "severity": hidden["severity"], "rationale": hidden["rationale"]}
                    if flag["clause_type"] == clause else flag
                    for flag in answer_key["risk_flags"]
                ],
                "citations": [
                    {"quote": hidden["quote"], "clause_type": clause} if citation["clause_type"] == clause else citation
                    for citation in answer_key["citations"]
                ],
            }
        redlines = None
        if has_gold_redlines(name, root=root):
            gold = load_gold_redlines(name, root=root)
            redlines = {
                "status": gold.status,
                "examples": {
                    "gold": RedlineReview(redlines=[
                        RedlineEdit(clause_type=clause, revised=spec.gold) for clause, spec in gold.clauses.items()
                    ]).model_dump(),
                    **{
                        example: json.loads((root / "redlines" / "examples" / f"{name}_{example}.json").read_text(encoding="utf-8"))
                        for example in ("heavy", "risk_open")
                    },
                },
            }
        context = expected.review_context
        cases[name] = {
            "title": _title(case.source_text),
            "contract": case.source_text,
            "context": context.model_dump() if context else None,
            "clause_count": len(expected.clause_types),
            "risk_count": len(expected.risk_flags),
            "reviews": reviews,
            "redlines": redlines,
        }
    return {"cases": cases}


def build_playground(out: Path, wheel: Path, root: Path = ROOT) -> list[Path]:
    """Copy the playground into `out/playground/` with the wheel it installs."""
    target = out / "playground"
    target.mkdir(parents=True, exist_ok=True)
    written = []
    for name in PLAYGROUND_FILES:
        text = (PLAYGROUND / name).read_text(encoding="utf-8")
        path = target / name
        path.write_text(text.replace(WHEEL_MARKER, wheel.name), encoding="utf-8")
        written.append(path)
    samples = target / "samples.json"
    samples.write_text(json.dumps(playground_samples(root), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    shutil.copyfile(wheel, target / wheel.name)
    return [*written, samples, target / wheel.name]


def build(out: Path, root: Path = ROOT, *, wheel: Path | None = None) -> list[Path]:
    """Write the site under `out` and return the files written, index first.

    `wheel` is the built contract-eval wheel. Without it the playground is left out,
    because the page cannot score anything without the package.
    """
    out.mkdir(parents=True, exist_ok=True)
    written = [out / "index.html"]
    written[0].write_text(_index(playground=wheel is not None), encoding="utf-8")
    for page in PAGES:
        markdown = (root / page.source).read_text(encoding="utf-8")
        target = out / page.output
        target.write_text(_document(page.title, render_markdown(markdown), source=page.source), encoding="utf-8")
        written.append(target)
    for page in COPIED:
        target = out / page.output
        shutil.copyfile(root / page.source, target)
        written.append(target)
    if wheel is not None:
        written.extend(build_playground(out, wheel, root))
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="directory to write the site into")
    parser.add_argument(
        "--wheel", type=Path, default=None,
        help="contract-eval wheel to serve with the playground (uv build --wheel); omit to leave the playground out",
    )
    args = parser.parse_args(argv)
    if args.wheel is not None and not (args.wheel.is_file() and args.wheel.suffix == ".whl"):
        parser.error(f"--wheel {args.wheel} is not a wheel file")
    for path in build(args.out, wheel=args.wheel):
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
