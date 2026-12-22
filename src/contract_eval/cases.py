"""The evaluated contract types.

Adding a case means adding these files and one entry here:

    data/<case>_sample.md      the synthetic contract
    expected/<case>.json       the human-authored gold answer
    fixtures/<case>_stub.json  the deterministic offline adapter output
    robustness/campaign.v1.json  scenarios naming the case, with one semantic control
    annotations/drafts/<case>.candidate.v2.json  the v2 draft generated from the gold answer

The CLI and the checks derive their case list from ALL_CASES. The web export's titles
(web_export.py), the playground menu (playground/index.html) and the web bench
(webapp/lib/samples.ts, webapp/lib/handlers.ts, app/bench-form.tsx,
app/history-view.tsx) name the cases themselves, so add the case there too, and in the
case input's description in action.yml and docs/ci.md.
"""

from __future__ import annotations

ALL_CASES: tuple[str, ...] = ("nda", "saas", "dpa")
