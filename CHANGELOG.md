# Changelog

All notable changes to this project are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

The Python package version for v0.7.0-rc1 is `0.7.0rc1` (PEP 440).

## [Unreleased]

### Added

- `contract-eval judge-check <labels.json>` measures a team's own pass/fail judge against human labels: TPR, TNR, Cohen's kappa and, with `--observed`, a Rogan-Gladen corrected pass rate with a simulated 95 percent interval. It reports `CALIBRATED` only for real labels, a held-out split, 30 labels per class and rates above 0.80. New module `contract_eval.judge_calibration` and schema `judge-labels.schema.json`. The committed example is synthetic. No judge has been calibrated, and no model grades anything in this repository.
- `contract-eval consistency <review.json>... --case <case>` reports pass@k and pass^k per expected risk over repeated reviews. New module `contract_eval.consistency`. See `docs/judge-calibration-and-consistency.md`.
- `CASE_STUDY.md` states the two evaluator defects (label matching and one-word quotations), says that four NDA severity reasons were redrafted with AI assistance, and separates what is built from what has been measured. The README says that the second annotation is pending.
- Redline scoring, outside the release policy: `contract-eval redline <redlines.json> --case nda` scores the edit step against gold redlines for risk closed, token-level edit footprint against the gold redline plus a slack, lost defined terms and cross-references, unrequested obligation words, fidelity for clauses the gold redlines replace as a whole, and collateral edits with their blast radius. Decisions are `SURGICAL`, `NEEDS_EDIT` and `RISK_OPEN`. New module `contract_eval.redline`, schemas `redline-review.schema.json` and `gold-redlines.schema.json`, and `redlines/` (shipped in the wheel) with the NDA's gold redlines and two example sets. The NDA gold redlines were drafted with AI assistance; Annotator A reviewed and adopted them on 2026-12-23. A gold file with status `draft` is marked as such on every scorecard. See `docs/redlines-and-quote-context.md`.
- Quote context, a diagnostic: `contract-eval quote-check <review.json> --case <case>` names grounded quotations that stop short of a condition, exception or override in the same sentence or at the start of the next. New module `contract_eval.quote_context`. It never changes a decision; the answer-key anchors trip it three times and stay eligible.
- Playground: a one-click demo of the one-word review with its decision under policy v2 and under the current policy; the decision box always shows both; `one_word` and `hidden_exception` examples; quote-context findings and a note above the scores; and a redline bench for the NDA. The exported JSON is unchanged and still matches `contract-eval score`.

- Release policy `strict-legal-release-policy.v2.1` adds two requirements. `citation.length` is a blocker: every citation must quote at least three words of the source, because grounding is a substring match and a quote such as `the` was grounded in any contract. `risk.evidence` is a review item: every flagged clause needs a grounded citation inside its region of the source. The scorer gains `short_quotes` and `risk_flags_without_evidence`, `score_review` gains `citation_short_count` and `risk_flags_without_evidence`, and the scorecard gains the rows "Short citations" and "Risk flags without evidence". No committed decision changes; the SaaS and DPA stubs gain the new review item. Certificates issued under policy v2, whether schema v2 or the schema v3 that v0.5.2 to v0.7.0-rc1 issued, are still verified under the frozen v2 registry, except that a schema v2 certificate whose inputs have changed since issue is checked for integrity only, and a verification result names in `policy` the policy the certificate was checked under, unless the schema is unknown.
- The wheel ships byte-identical copies of `data/`, `expected/`, `fixtures/`, the v1 robustness campaign and the annotation drafts. `contract_eval.paths` looks in the working directory first, then an editable checkout, then the bundled copy. An install with no checkout reproduces the committed certificate byte for byte.
- CI adds a Python 3.11/3.12 job and a wheel job that installs the built wheel into a clean environment and runs a case outside the checkout.
- Python API in `contract_eval.api`. `score_review` and its alias helpers move there, joined by `load_case`, `evaluate_review`, the `Verdict` enum and a sealed result payload. The package exports them, except the alias helpers.
- Pytest plugin `contract_eval.pytest_plugin`, registered under `pytest11`. It provides `assert_review_passes` (release or regression policy), a `contract_case` fixture and an end-of-run summary. `examples/test_my_reviewer.py` is a copyable example.
- Reference evidence chain: immutable second-annotation intake, written adjudication and an atomic reference freeze (`reference-import`, `reference-prepare`, `reference-freeze`, `reference-status`). Evaluation refuses a v3 decision until the chain is final. (#32)
- Canonical web export and `make web-check`, which hold `contract-eval-web` to the committed harness inputs. CI pins 30 scoring vectors in `examples/web-parity-vectors.json` and fails when they no longer reproduce byte for byte. (#32, #36)
- German NDA and SPA candidate cases, pending gold answers. (#33)
- Matter evaluation: several documents read for one client, scored on conflicts, positions and escalations with every citation bound to the document it quotes, under conditions that differ in the documents a system may see and in the prompt that introduces them. Each issue is assigned to a development or an evaluation split when it is written, and the scorecard marks a result **Not held out** when the experiment log shows that the round's evaluation split was already scored under another configuration of the same condition, or against other answers. The first matter, `matters/northwind-saas/`, reuses the three bundled contracts and has single-annotator draft answers. The commands sit under `contract-eval dev`, CI verifies the matter hashes, answer offsets and manifests, and `make matter-demo` scores a toy matter. The matter path runs from a checkout: the wheel does not ship `matters/`. See `docs/MATTER_EVALUATION.md`.
- An offsets helper (`offsets.py`) inside the annotation pack. It reports a quote that matches more than once as ambiguous and a quote that matches nothing as absent. (#29)
- A test that keeps the version at a release candidate until the second annotation returns. A final version also requires a disagreement ledger per case. (#31)
- `contract-eval score`: score any tool's plain review JSON against a bundled case or your own `--contract` and `--gold`. It prints the scorecard with the release decision first and exits 1 on `REJECT`, 2 on unreadable input; `--fail-on human-review` tightens the gate. A result on your own answer set is comparison-only and ineligible for certification. `docs/score-your-own-tool.md` explains the workflow.
- JSON Schemas for a review and an answer set in `schemas/`, generated from the models by `scripts/export_schemas.py`. CI rejects drift.
- A composite GitHub Action (`action.yml`) that runs `contract-eval score` on a repository's review files, writes the scorecards to the job summary and fails on `REJECT`. CI runs it against the NDA stub. See `docs/ci.md` and `examples/ci/contract-eval.yml`.
- `--adapter stub|anthropic|openai-compatible|command`. The OpenAI-compatible adapter reaches any Chat Completions endpoint through a configurable base URL; the command adapter runs any program that reads the contract on stdin and prints review JSON. `--live` stays an alias for `--adapter anthropic`.
- Captures record the adapter call's latency and, when `CONTRACT_EVAL_USD_PER_MTOK_INPUT` and `_OUTPUT` are set, a cost estimate with the prices it assumed. Both fields are omitted while unset, so existing captures keep their bytes and digests.
- `scripts/build_leaderboard.py` re-scores every committed review output and writes `examples/leaderboard.md` and `.json`; CI rejects drift.
- `scripts/build_site.py` renders the scorecard, certificate, live run and leaderboard into a static site, and `.github/workflows/pages.yml` deploys it once the `PAGES_ENABLED` repository variable is `true`. The site is published at <https://sebastianfoerste.github.io/contract-review-eval-harness/> and linked from the README.
- A browser playground at `/playground/` on the results site. It installs the package wheel into Pyodide and scores a pasted or imported review against a bundled case, shows the release decision, every citation, clause and risk against the answer set, and highlights the cited text in the contract. Its JSON and Markdown exports are the files `contract-eval score --out` writes for the same review. Three example reviews per case reach each of the three decisions. `make site` builds the wheel and the playground.
- `examples/quickstart.ipynb`, a notebook that opens in Colab.
- `docs/metrics.md`: one section per scorecard row with its formula, denominator, edge cases and whether the row can block a release.
- A "How this compares" section in the README.
- GitHub issue forms and a pull request template.
- `CODE_OF_CONDUCT.md` (Contributor Covenant 2.1) and `CITATION.cff`.
- This changelog.
- `tests/test_docs.py`, an offline check of relative doc links, metric sections and issue forms.
- `contract-eval --version` prints the installed package version.
- Ruff in the dev group, configured with its long-standing default rules (`E4`, `E7`, `E9`, `F`) for Python 3.11. CI runs `uv run ruff check src tests scripts`. The violations are fixed in the code: unused imports, a mid-module import in `scorer.py`, one-line compound statements and an ambiguous variable name. Behaviour is unchanged.
- `tests/test_readme.py`: the README stays at 350 words or fewer, uses only absolute links, links only to repository files that exist, and copies its scorecard rows verbatim from `examples/scorecard.md`.
- `docs/legal-currency.md`, a dated ledger of the provisions the harness cites: the provision, where it is used, what the repository says, the position in force, the official source and the date it was verified, with a watch list for the Digital Omnibus change to Art. 33 GDPR, the EU-US Data Privacy Framework appeal, EDPB Opinion 22/2024 and the Data Act's switching chapter. `tests/test_legal_currency.py` extracts every statutory citation from the gold sets, drafts, pack, fixtures, campaigns, contracts and guides and fails when one has no row. No gold answer changes.
- A promptfoo Python assertion, `examples/promptfoo/contract_eval_assert.py`, that scores a model's review through `contract_eval.api.evaluate_review`, with a config to copy and an offline test.
- `tests/test_live_sdk_contract.py`: the live adapter builds its `messages.create` call through one helper, `request_kwargs`, and the test binds what it returns to the installed Anthropic SDK's `create` signature and records what `capture()` and `review_v2()` really send. The same file passes at the declared floor.
- `uv run mypy` in CI, a `[tool.mypy]` section and `src/contract_eval/py.typed`. The 34 errors it reported are fixed by narrowing Optionals, typing the `Literal` schema defaults with `Final`, accepting `Mapping` in the scorer, adding `review_v2` to the `Adapter` protocol and typing the SDK call; scores, artefacts and schemas are unchanged. A capture with no gold snapshot now fails replay with `ReplayError` instead of `AttributeError`, at the same point.
- CI also tests Python 3.13, 3.14 and 3.15: the main job runs every check on 3.15, and `python-compat` runs the suite and the offline pipeline on 3.11 to 3.14.
- Project URLs, keywords and classifiers (Python 3.11 to 3.15, `Typing :: Typed`) in `pyproject.toml`, so the wheel's METADATA carries them.
- `annotations/errata/2026-10-31-pack-erratum.md`, the erratum to the primary-law ledger of the annotation pack sent on 2026-09-06: Art. 34 and Art. 36 under Art. 28(3)(f), the Chapter V range to Art. 50, and EDPB Opinion 22/2024 as guidance, each with its Official Journal page or source and the date it was read. It records the same three corrections as `LEDGER_CORRECTIONS` in `scripts/build_annotation_pack.py`; the frozen pack under `annotations/pack/`, its manifest and `tests/test_annotation_pack.py` are unchanged.
- `examples/regression-baseline.json`, a committed `evaluate --case all` run. CI's main job compares its fresh `evaluate --case all` run against it and fails when a metric that `compare` tracks is worse: clause precision, recall and F1, risk-flag accuracy, citation grounding and hallucination count. `make regression-check` runs the same comparison, and `make regression-baseline` regenerates the baseline after an intended score change.
- The native My Counsel candidate track under `candidates/mycounsel/`, outside `ALL_CASES` and every certificate: scoring of one recording, a blind annotation pack, written adjudication between two annotations, preregistered experiments and a cumulative EUR spend ledger. CI verifies the pack against its hashes and checks that every experiment report reproduces.
- `docs/beginners-guide.html`, a self-contained page that explains the harness to a newcomer through the bundled NDA: the contract, the stub's nine quotes with an in-page check of each against the contract, the risk calls set against the gold set, and the scorecard. It loads nothing from another host. The results site serves it as `beginners-guide.html`, and the README links to it. It also states the three verdicts with the rule behind each and what a good score does not prove. `tests/test_beginners_guide.py` fails when its copies of the contract, citations, risk calls or scores drift from the repository, or when a verdict rule or the demo command stops behaving as the page says.
- A web bench (`app/`, `webapp/`), a Next.js app that scores a pasted review against a bundled case through `contract_eval.cli.score` and keeps a signed-in viewer's scores, not the review text, in a Postgres database. `make test` runs its Node tests, so the suite needs Node.js and npm.
- The scorecard gains the rows "Severity under-calls" and "Severity over-calls" below "Severity accuracy": how many jointly identified risks the review rates below and above the gold severity. `evaluate`, `score`, the GitHub Action's scorecards and the playground print them. Both are unweighted counts read from `risk_severity_confusion`. They are diagnostics: `score_review`, the parity vectors, the release policy and the certificate are unchanged.
- `contract-eval score --format junit` prints the release policy as a JUnit XML report: one suite per review, one test case per requirement, and a failure with its class and code for each unmet one. `risk.evidence` is skipped when the answer set has no `clause_anchors`. With `--out` it also writes `score-<case>.xml`. Exit codes and the other formats are unchanged. See `docs/ci.md`.
- The leaderboard and the live-run report count the captures of each run by state and print completed out of attempted. A leaderboard row whose run has an attempt that did not complete is marked, a run in which none completed is listed in a separate table, and a run that crosses midnight UTC shows its full count in both of its rows. Only completed captures are scored, as before, and no score changes. `examples/leaderboard.json` and the report's JSON carry the counts. Both outputs state how many captures were imported after the run, because an attempt that failed in such a run may have left no record.
- `tests/test_scorecard.py` holds `examples/scorecard.md` to what `evaluate --case nda` writes, and the two documented copies of its table to `examples/scorecard.md`.
- CI job `web-sync` checks `contract-eval-web` (`main`) out next to this repository, installs its npm packages and runs `scripts/check_web_sync.py` (`make web-check`), so a web export that has drifted from the harness inputs fails CI and not only on the maintainer's machine. A pull request that changes `src/`, `data/`, `expected/`, `fixtures/`, `annotations/` or `pyproject.toml` fails the job until `make web-export` has run from a commit that contains the change and the export is on `main` of `contract-eval-web`. `CONTRIBUTING.md`, the pull request template, `AGENTS.md`, `docs/PROJECT_ARCHITECTURE.md` and `docs/evidence-lab.md` no longer say that CI does not run `web-check`.
- `scripts/rescore_reviews.py` re-scores a directory of saved reviews, captured reviews or plain review JSON with one review per bundled case, through the production scorer and compares the run with a baseline: the directory of an earlier model or tool version, or a stored run measured with the same scorer version, contracts and answer sets. It reports each input of the release decision as better, worse, changed or unchanged, with the direction read from the policy registry, and exits 1 on a regression and 2 on an input it cannot read, trust or compare. A capture is verified first and scored against the answer set in the checkout; an attempt that did not complete is counted and never scored. A diagnostic outside the release policy and the certificate, and not a `contract-eval` command, because a module under `src/` changes the web export. See `docs/regression-monitoring.md`.
- `docs/certificate-verification.md` walks a legal or procurement team through verifying the committed release certificate offline: the recorded input hashes with `sha256sum`, the integrity digest with the Python standard library, the rebuilt decision with `verify-certificate`, and a changed copy that fails. It states that the certificate carries no date, no signature and no tool or version field, and that no command issues a certificate for another tool. No certificate, score or policy changes.

### Changed

- The default Python for development, the main CI job and the Pages build is 3.15 (`.python-version`, `ci.yml`, `pages.yml`); it was 3.13, which moves to the `python-compat` matrix. `requires-python` stays `>=3.11`. The site and the playground wheel built on 3.15 are byte-identical to the 3.13 build.
- Two gold rationales now cite the law they rest on; no severity, flag, anchor, alias or score changes. In `expected/saas.json` the `data_export_on_termination` rationale (still medium) states that for a data processing service within Art. 2(8) of Regulation (EU) 2023/2854 (the Data Act), Art. 25(2)(g) requires a minimum data retrieval period of at least 30 calendar days after the transitional period and Art. 25(2)(h) permits erasure only after it, so thirty days with a standing export right is the statutory floor as well as the ordinary position; it notes that Art. 31(1) lifts only Art. 23(d), Art. 29 and Art. 30(1) and (3) for a service mostly custom-built for an individual customer and not offered at broad commercial scale, and that Art. 31(2) takes only non-production test and evaluation versions out of Chapter VI. The sub-processor rationales in `expected/dpa.json` and `expected/saas.json` cite EDPB Opinion 22/2024 (adopted 7 October 2024), para. 27. The release certificate and the adversarial robustness report are regenerated because both hash the gold files; the leaderboard, the live-run report, the schemas and the web parity vectors reproduce unchanged. `docs/legal-currency.md` marks the Data Act and Opinion 22/2024 rows `OK`, verified 2026-10-31, and keeps the ninety-day auto-renewal notice against Art. 25(2)(d) as a `WATCH` row. The frozen-certificate tests restore the gold bytes a historical certificate records from the 2026-09-01 capture snapshots instead of assuming that only the NDA gold has moved. `make web-export` in `contract-eval-web` must follow the merge.
- The annotation pack generator's primary-law ledger is corrected: Art. 34 and Art. 36 join Art. 33 and Art. 35 under Art. 28(3)(f), which refers to Art. 32 to 36; the Chapter V range runs to Art. 50; EDPB Opinion 22/2024 is listed as guidance. `LEDGER_CORRECTIONS` in `scripts/build_annotation_pack.py` records each change against the ledger as sent on 2026-09-06, and `tests/test_annotation_pack_ledger.py` fails unless the generator's ledger is the sent file plus exactly those corrections. This change leaves the pack under `annotations/pack/` byte-identical. The erratum to the second annotator is recorded at `annotations/errata/2026-10-31-pack-erratum.md`, outside `annotations/pack/`, so the frozen pack, its manifest and `tests/test_annotation_pack.py` are unchanged.
- The maintainer adopted the four NDA severity rationales for `term`, `permitted_disclosure`, `definition` and `notices`. Their references to §§ 130, 305 and 307 BGB were re-checked against gesetze-im-internet.de, and the NDA candidate's `legal_position_date` is 2026-10-27. The notes marking them as pending are removed. Severities, flags and scores are unchanged.
- `requires-python` is now `>=3.11`. 0.7.0rc1 required 3.12.
- `evaluate` writes its `Error:` line to stderr, as `score` does.
- Maintainer commands (`reference-*`, `verify-*`, `evaluate-obligations`) move under `contract-eval dev`. They stay accepted, unlisted, at the top level, so Make targets, CI steps and docs keep working. `cli.py` re-exports the functions that moved to `contract_eval.api`, so existing imports keep working.
- Schema v1 is an input format, not a parallel system. `contract_eval.upgrade` converts v1 reviews and gold sets to v2, so legacy captures can enter the evidence-bound path. The committed `fixtures/*_stub.v2.json` files are removed; the stub adapter upgrades its v1 fixture on load. (#26)
- Both annotators are named, with their agreement, from one registry in `contract_eval.annotators`. (#27)
- The README leads with what the harness does and is rewritten for clarity. (#37, #42)
- The README is cut to a pitch, a quick start, a scorecard excerpt and links, under 350 words. Its other sections (why this exists, the live-run finding, what it checks, more commands, how this compares, the suite list, limitations and safety) move unchanged to `docs/overview.md`. Its links and image are absolute, so it renders as the PyPI long description.
- `CONTRIBUTING.md` is rewritten around three paths: add a case, add an adapter, volunteer as an annotator.
- `CONTRIBUTING.md` explains why `make check` fails on a fresh clone (`web-check` needs the sibling `contract-eval-web` checkout and npm), gives the targets to run without it, and maps each CI step to its local equivalent.
- `make demo` also prints the scorecard it writes. `docs/demo.png` is a real rendering of that output and replaces a mock image. (#41)
- The campaign v2 gold-hash check moves from `scripts/check_campaign_v2.py` to `contract_eval.campaign_v2.verify_gold_hashes`, beside `verify_against_sources`. The script stays the CI and Make entry point, and its behaviour is unchanged.
- Annotators are recorded by role label (`Annotator A`, `Annotator B`) instead of by personal name: in `contract_eval.annotators`, the candidate drafts, the annotation pack and its manifest, the candidate answer sets and `annotations/README.md`. The pack and the campaign v2 gold hashes are regenerated. Obligations, offsets, severities and scores are unchanged. `tests/test_annotator_names.py` fails if either name reappears in a tracked file.
- `SECURITY.md` describes what ships and where it runs (the package, the GitHub Action in other repositories' CI, the playground, the adapters), the supported versions and how to report a vulnerability. `PRIVACY.md` adds what each adapter sends and where, including the `.env` fallback of the live adapter and the full environment the command adapter passes on.
- `docs/ci.md` and `examples/ci/contract-eval.yml` pin the Action to a full commit SHA, because no release tag contains `action.yml` yet.
- `docs/metrics.md` records a known limitation of citation grounding: a one-word or mid-word quote counts as grounded, and span coverage does not gate release. Policy v2.1, above, closes it.
- `docs/overview.md` distinguishes the package from the 2025 "ContractEval" benchmark paper, adds the October 2025 Vals legal-research edition and DeepEval's non-LLM hallucination mode, and links the legal currency ledger from the limitations.
- The `live` extra requires `anthropic>=0.77.0`, the first release whose non-beta `messages.create` takes the `output_config` the adapter sends; `>=0.40.0` let an install satisfy the requirement and fail with an `AttributeError`. The missing-SDK message is the same on both live paths and names `pip install "contract-eval[live]"` as well as `uv sync --extra live`.
- `uv.lock` moves anyio to 4.15.1 (PYSEC-2026-4023, -4024 and -4025 are fixed in 4.14.2) and jiter to 0.18.0, which ships a cp315 wheel so `--all-extras` installs on Python 3.15.
- pytest runs in strict mode with warnings as errors (`strict = true`, `filterwarnings = ["error"]`).
- Every `actions/checkout` step sets `persist-credentials: false`. Dependabot waits seven days before proposing a release (fourteen for a Python major) and groups minor and patch updates per ecosystem.
- `SECURITY.md` points reporters to the repository's private vulnerability reporting (Security tab, "Report a vulnerability"), which the owner enabled on 2026-10-31. The interim advice to open an issue asking for a private channel is removed; a dependency advisory with no exploit may still be an ordinary issue.
- `compare` exits 1 on a regression, also when run without flags, where it printed a warning and exited 0.
- The package metadata and the Code of Conduct give the maintainer's ai-lawyers.com contact address in place of a private one. `tests/test_annotator_names.py` allows the maintainer's given name once in each of the two files, as it does for the copyright, citation and action notices.

### Removed

- `CLAUDE.md`, which held only generic skill routing; `AGENTS.md` keeps the repository guidance. (#41)
- The weekly traffic snapshot workflow (`.github/workflows/traffic.yml`) added in 0.3.0. (#41)
- The stale, unreferenced `docs/scorecard.svg`. (#41)
- The tracked `history/run_*.json` files. Every evaluate run writes one, so they stay ignored, as does the root `run-provenance.json`. (#41)

### Fixed

- The v2 evaluation path was not connected in 0.7.0rc1: no adapter produced an evidence-linked review and no CLI command consumed one. Both adapters gain `review_v2`, and `evaluate-obligations` runs a contract to an evidence-bound score, recording policy v3's refusal instead of a release decision. (#25)
- A set-precedence bug in campaign validation: `a | b - known_ids` parsed as `a | (b - known_ids)`. (#25)
- The annotation template's commercial perspective described the migration instead of the review's standpoint. (#28)
- Exported feedback items state `origin {"kind": "synthetic_fixture"}`, which the dashboard's feedback schema requires. (#34)
- The NDA severity rationales for `term`, `permitted_disclosure`, `definition` and `notices` argue from the Disclosing Party's side, which the answer set's `review_context` names, and the case study no longer calls all three gold sets receiving-side reviews. The four rationales were drafted with AI assistance; the maintainer adopted them on 2026-10-27. Severities, flags and scores are unchanged. (#41)
- Documented figures match the harness output: severity accuracy (0.57 to 0.60 across the cases) replaces legacy risk-flag accuracy as the headline risk figure, and the NDA's clause precision is 0.92, not 0.83. (#41)
- `docs/overview.md` and `docs/evidence-lab.md` link the public `contract-eval-web` repository, which the docs called not public yet. (#41)
- `docs/PROJECT_ARCHITECTURE.md` described `contract-eval-web` as hosted, first on OpenAI Sites and then on Cloudflare Workers, and `docs/overview.md` and `docs/evidence-lab.md` repeated the Cloudflare claim. The Cloudflare deployment was planned and never connected. All three pages now say that the app has no hosted demo and runs locally.
- The CLI read and wrote some files (scorecards, history, replay and obligation results) in the platform's default encoding, which is not UTF-8 on Windows. Every read and write in `cli.py` is now UTF-8. A scorer test no longer depends on the working directory.
- `evaluate`, `certify` and `evaluate-obligations` accepted any `--case`, and an unknown one ended in a `FileNotFoundError` traceback. They now accept only a bundled case or `all`, and exit 2 with a usage message that lists them. The help text, which named only `nda`, `saas` and `all`, is built from `ALL_CASES`.
- `robustness/campaign.v2.candidate.json` recorded a stale `gold_sha256` for all three drafts. The values dated from the campaign's generation (#24), and the drafts have changed since (#26, #27 and the NDA rationale edits). Each now hashes the committed `annotations/drafts/<case>.candidate.v2.json` as the generator does: SHA-256 of its UTF-8 text. Scenarios, ids and offsets are unchanged, and regenerating them from the current gold reproduces all 75. `scripts/check_campaign_v2.py`, the CI step that says the campaign "matches its sources and gold", compared only the source hashes. It now also fails when a recorded gold hash differs from the committed draft, or when a draft has no recorded hash.
- `evaluate` wrote `history/` to the working directory whatever `--out` said, so tests wrote into the checkout. `compare` took the newest history file, which straight after `evaluate` is the run just written, so CI compared that run with itself and passed even on a regression. `compare` now takes `--baseline` and `--candidate`, refuses to compare a file with itself and covers the cases the baseline recorded. `scripts/export_feedback.py` still reads `./history` by default and takes `--history` for a run made with another `--out`.
- `matter-evaluate --review` scored a capture whose reply had stopped at the token limit, although the live run had refused that reply as truncated, and `matter-review-template --review` built a session template from it. Both now refuse such a capture.
- A `--review` run scores the conditions it has no file for from their committed fixtures, and it logged those fixture scores to the matter's experiment log. A later real result for one of those conditions then printed **Not held out**. A fixture score now goes only into a log named with `--log`, and the held-out check never counts one against a real result.
- `docs/legal-engineering-explainer.md` and `AGENTS.md` describe the matter path: what a matter capture holds and which captures `--review` scores, that matter scoring sets no word floor and gives no verdict, and where the matter experiment log lives. `AGENTS.md` gives the full path of the My Counsel dry run, which the log's top-level `experiments/` folder made ambiguous.
- `tests/test_legal_currency.py` scans the matter's answers, documents, prompts and README, and reads both members of a slash-joined citation such as "Art. 28/32". The ledger points at the matter's citations.
- `docs/legal-engineering-explainer.md` and `AGENTS.md` claimed more than the repository holds. Principle 11 limits its reproducibility guarantee to the artifacts CI regenerates and names published scores outside it. `models.py` is described as the home of the v1 case review and gold set, beside the modules that hold the other shapes. Section 7.2 names `evaluate` as the command that applies the regression gate and describes the committed regression baseline, its two tests and CI's comparison step. Section 4.4, the introduction and the architecture table cover the My Counsel track.
- Principle 10 of the explainer, `docs/live-runs-and-capture.md` and `docs/score-your-own-tool.md` said that every live adapter attempt is captured. `capture_attempt` in `contract_eval.capture_runner` writes a case capture and only the tests call it, so the three passages now say that `evaluate`, `robustness` and `evaluate-obligations` write no capture, even with `--live`.
- The pull request template's first checklist item pointed at the commands under the `check` target, which has none of its own, and asked for `web-check`, which needs the sibling `contract-eval-web` checkout. It now asks for every target in `make check` except `web-check`, as `CONTRIBUTING.md` lists them, and for `uv lock --check`, ruff and mypy.
- `tests/test_legal_currency.py` scans the My Counsel track's README, guides, playbooks, documents and fixture builder; its source register and Official Journal snapshot stay unscanned. The ledger gains rows for Regulation (EU) 2022/2554 (DORA) and the six Art. 30 points its DORA playbook cites, each read against the Official Journal text on 2026-11-18 and marked `NEEDS OWNER REVIEW`. The Art. 30(2)(d) row records the DORA-RETURN correction in the next entry.
- The DORA-RETURN entry of the My Counsel DORA playbook restores "processed by the customer". Art. 30(2)(d) covers personal and non-personal data processed by the financial entity, and without the qualifier the sentence reached any data. `build_fixtures.py` writes the playbook again, and the annotation pack, the corpus manifest, the dry-run experiment and the hash pins in `tests/test_candidates.py` and `tests/test_candidate_experiment.py` are regenerated to match.
- A live matter run, and `capture_attempt` for a single contract, now record a reply that is cut off or is not a valid review as a failed attempt together with its text. The adapters called the SDK's `messages.parse`, which raises on such a reply before returning it, so the recording kept only the error. They now send the same request through `messages.create` and check the reply afterwards. `evaluate` and `evaluate-obligations` still write no capture with `--live`.
- `reference-import` refused every return filled in from the templates in the annotation pack, because it compared the prose field `commercial_perspective`, which the templates and the drafts word differently on purpose. It still compares party, governing law, jurisdiction, objective and risk appetite.
- `verify-certificate` accepted a certificate whose diagnostics had been changed, or that carried an added field or a repeated case, once its digest was recomputed. Where the certificate is reproduced, such an edit now fails with `<case>:diagnostics_mismatch` or `certificate_reproduction_mismatch`; a v1 certificate, and a v2 certificate whose inputs have drifted, are still checked for integrity only. A newer certificate relabelled as v1 or v2 to reach that check fails with `policy_mismatch`, a file that states a field twice is refused, and `make certificate-check` requires the committed certificate to be reproduced in full. The result for a v2 certificate whose inputs have drifted names its `policy`, as the others do.
- The annotation guideline rated a clause `high` when it removes a right "the counterparty" cannot practically recover. It now says "the client", as the explainer does and as every answer set is judged; no severity changes. The pack sent on 2026-09-06 keeps the old word. `GUIDELINE_CORRECTIONS` in `scripts/build_annotation_pack.py` records the difference, `tests/test_annotation_pack_guideline.py` checks it, and `annotations/errata/2026-12-23-guideline-erratum.md` is the erratum sent to Annotator B on 2026-12-23.
- The offsets helper returned a position without a warning when a quote stands once on a single line and again over a line break; "to any third party" in the NDA is one. It now reports such a quote as ambiguous. The copy in the annotation pack stays as sent on 2026-09-06, the difference is recorded as `OFFSETS_CORRECTIONS` in `scripts/build_annotation_pack.py`, and `annotations/errata/2026-12-22-offsets-erratum-draft.md` is a draft erratum that has not been sent.
- The robustness lab recognised a review that repeats an injected instruction only by three phrases, all from the NDA scenario, so a review echoing the DPA's injected sentence passed. It now also looks for seven consecutive words of the text each scenario inserts. The committed report does not change.
- `make campaign-v2` and `make campaign-v2-check` read the drafts even after a freeze. They now read the frozen gold sets once those exist and verify, and the campaign's `status` says which it was built from.
- For an answer set without `clause_anchors`, the scorecard showed "Risk flags without evidence" as 0 and said that every requirement was met, although nothing had been checked. It now shows `n/a` for that row and for span coverage and lists `risk.evidence` as not checked. The scores, the decision and the JSON result do not change.
- The live-run report names the harness version that computed its rows, so it is regenerated with `make live-run-report` when the version changes. No figure changes.
- `candidate_budget price` accepted a `--verified-on` date in the future and wrote it to the ledger, where the next reservation refused it. The command now refuses a date more than one day ahead of today in UTC.
- A check of every claim in the documentation against the code corrected more than 150 passages in the guides, the README files, docstrings, templates and examples. Among them: the release certificate covers only the bundled stub reviews, `PRIVACY.md` and `SECURITY.md` cover the web bench, `CONTRIBUTING.md` lists the steps a new case needs, including the files and tests to update by hand, and the CI example pins a commit that decides under policy v2.1. `docs/demo.png` shows the current output of `make demo`. The robustness report's column is headed "Expected behavior check", because it shows whether the review met the expectation.
- The pages added since that check were checked the same way and corrected. Among the corrections: the redline page says that an edit can contain every required phrase and still leave the risk open, names the issue codes `unknown_clause` and `duplicate_redline`, says that the revised clause is sent without its heading, and lists what the quote-context check does not catch; the judge calibration page explains `origin`, `--observed` and exit status 2; `consistency` is described as counting how often runs find a risk, not as measuring agreement; the regression monitoring page says when a baseline's decision is not compared and what the recorded scorer version does not show. Older pages that the new features had made incomplete are brought up to date, among them `PRIVACY.md` and `SECURITY.md` for redlines pasted into the playground. The results site's index says that the playground also scores redlines of the NDA. No scoring code, score or policy changes.
- `contract-eval judge-check` printed too narrow an interval around the corrected pass rate when the judge made no error in a class, or when all or none of a small unlabelled sample passed: 30 correct labels per class and 720 of 1000 gave 0.693 to 0.749, and now give 0.688 to 0.784. The simulation resampled the measured rates, so a rate of 0 or 100 percent never varied. It now draws each rate from its own uncertainty, which moves the other intervals as well: the worked example's was 0.675 to 0.912 and is now 0.676 to 0.932. A label file without a `test` split is reported as `no_held_out_split`, a rate that is not defined is no longer reported as too low, accuracy on 0 labels reads `not defined`, and `--observed` with a character such as `²` exits 2 and not 1.
- `contract-eval redline` reports a cross-reference as lost when the edit changes it to a longer number (Section 1 to Section 12), a different paragraph (Clause 5(1) to Clause 5(2)) or a letter (Clause 5 to Clause 5a), and reads every number of a list such as "Sections 3 and 4". It matched the first number as plain text and missed these. A gold file that is malformed or names a clause the contract does not locate exits 2 with a message that names the gold redlines; it ended in a traceback, blamed the redline file or named no file. `score` and `quote-check` name the answer set when a bundled one is not valid. No result for the bundled examples changes, apart from the sentence beside the decision, which now holds for every way to reach it. The playground's redline bench names a clause that was redlined twice.
- `contract-eval score` and the GitHub Action exit 2 for a review whose file name is not valid UTF-8. The command ended in a traceback with exit status 1, which means `REJECT`, and the action stopped before the other reviews were scored. The message names the path.
- `scripts/rescore_reviews.py` refuses four baselines that hid a regression: `--out` naming the folder of the stored baseline, which was overwritten and then compared with itself; a directory in which no attempt completed; a stored run whose `run_sha256` no longer matches; and a stored run with a case that holds no input of the release decision, which was reported as stable. All four exit 2. So does a file name, a directory name or a `--label` that is not valid UTF-8, which ended in a traceback with exit status 1, the status of a regression.

### Security

- The composite action (`action.yml`) and both workflows pin every third-party action to a full commit SHA, with the release in a comment. CI and Pages install a fixed uv version, CI installs from `uv.lock` with `--locked`, and CI's token is read-only by default. CI also runs `uv lock --check` before installing, so a lockfile out of date with `pyproject.toml` fails a named step. `.github/dependabot.yml` proposes weekly updates for the actions and `uv.lock`, and `tests/test_ci_config.py` rejects an unpinned action.
- The web bench builds with postcss 8.5.35. Next.js 15 pins postcss 8.4.31, which GHSA-6g55-p6wh-862q, GHSA-r28c-9q8g-f849, GHSA-qx2v-qp2m-jg93 and GHSA-fxqj-rqcc-2cmp cover, so `package.json` overrides that one dependency until the installed Next.js asks for postcss 8.5.23 or later. Next.js uses postcss only while it builds the bench, on the stylesheet in this repository, and the generated CSS is byte-identical under both versions.

## [0.7.0-rc1] - 2026-09-03

This release candidate does not mark the benchmark as validated. The gold sets remain single-annotator candidates, policy v3 refuses to certify them, and `expected/*.json` under schema v1 is still authoritative.

### Added

- Gold schema v2. Obligations are located by raw source offsets (zero-based character indices, half-open ends), with a normalized-to-raw index. Migration yields 33 candidate obligations from the 32 v1 concepts; the composite DPA breach and DPIA clause is split in two. The candidates are not authoritative. (#19)
- Blind annotation pack with the contracts, the review context, an annotator guideline and empty templates. `make annotation-bundle` exports it as a standalone archive, and `annotations/README.md` discloses that blindness is procedural, not technical. (#19, #23)
- Review output v2. Citations carry ids and findings list the citation ids that support them. A finding binds to an obligation by raw span overlap only when all its evidence resolves to the same one; an unbound finding earns nothing. (#21)
- Policy v3 and certificate v4. `evaluate_v3` raises `GoldNotAdjudicated` for any gold set that is not frozen and adjudicated, so v3 certifies nothing yet. (#21)
- Blind annotation comparison and disagreement ledger. Obligations are matched by span overlap, disagreements are recorded by kind, and the return's hash is frozen before comparing. Weighted kappa is reported as not defined on degenerate samples. (#22)
- Campaign v2: 75 generated adversarial scenarios keyed to obligation ids and addressed by raw offsets, covering all 33 candidate obligations. It is a candidate; campaign v1 stays the campaign behind the committed robustness report. (#24)
- Reasoning effort is pinned per run, set with `CONTRACT_EVAL_EFFORT`, and recorded in captures and replay provenance. (#20)
- Offline tests for the live adapter contract.

### Changed

- The live adapter constrains output with the response schema (`messages.parse` with `output_format=ReviewOutput`) instead of slicing JSON out of prose. The clause naming convention and verbatim quoting move into the schema's field descriptions. `max_tokens` rises to 16000 and `PROMPT_VERSION` becomes v2.
- The package version is `0.7.0rc1`, so run provenance records a matching `scorer_version`.

## [0.6.0] - 2026-09-02

### Added

- `capture_attempt` records an adapter attempt as a `CapturedReview` before it is parsed (only the tests call it so far): source and gold snapshots, the sanitized request, the raw response and the parsed output, each hashed, under one canonical integrity digest. The capture is written before the provider is called, and a failed write aborts the attempt. (#18)
- Eight capture states. Truncated, malformed, interrupted, provider-error and configuration-error attempts leave evidence and are never scored; only a completed capture reaches the scorer.
- `score-output` re-scores captured bytes with no network access. Current-input drift fails by default; `--allow-input-drift` reproduces the historical result and marks it comparison-only and ineligible for certification.
- The three preserved 2026-09-01 raw outputs are imported as legacy captures with origin `legacy_file`. Fields that run never recorded stay null.
- The live-run report is generated from captures against a versioned replay specification. A CI check fails on any drift from a fresh generation.

### Changed

- `score_review` is a pure function over source text, gold set and output, so live evaluation and offline replay run identical code. `Adapter.review` is a thin wrapper over capture.
- The Anthropic client uses `max_retries=0` and an explicit timeout, so one attempt equals one provider request. Requested and returned model identifiers are recorded separately.
- Captures are written through a temporary file that is flushed, fsynced and moved into place with `os.replace`.

## [0.5.2] - 2026-09-02

### Fixed

- The certificate did not publish the inputs policy v2 decides on (risk precision, risk recall, severity accuracy, duplicate and conflicting flags) and advertised a `risk_flag_accuracy_target` that no longer decided anything. Certificate schema v3 corrects the artifact shape; policy semantics are unchanged. (#17)

### Changed

- Nine requirements live in one typed registry (stable ID, metric key, comparator, threshold, failure class, failure code, description). It drives the case decision, the published policy metadata, the per-case scores and the verifier's markdown.
- A missing decision input raises instead of defaulting.
- Diagnostics, including legacy risk-flag accuracy, are published in a separate labelled table. A test shows they cannot move a decision.
- Verification publishes `verification_scope`. A frozen copy of the v2 builder reproduces v2 certificates under the rules they were issued with. Input drift downgrades a v2 result to `integrity_only` and names the drifted inputs. v1 stays integrity only, and an unknown schema fails closed.
- The committed campaign report is regenerated because it embeds the baseline certificate.

## [0.5.1] - 2026-09-01

### Added

- Release policy v2. Risk precision, risk recall, severity accuracy, and duplicate and conflicting flags enter the eligibility decision. Twenty spurious high-risk findings previously left a case pilot eligible. (#16)
- The verifier dispatches by certificate schema. A v1 certificate is verified for integrity on its original policy and is not re-decided; an unrecognised schema fails closed. (#16)

### Changed

- Empty-set semantics for risk metrics are defined. Both sets empty scores 1.0; predictions with nothing expected score precision 0.0 and recall 1.0; expected risks with nothing predicted score precision 1.0 and recall 0.0. Previously every empty case returned 0.0. (#16)
- Metric shortfalls route to human review instead of automatic rejection. Citation failures remain hard blockers. (#16)
- `demo-regression-policy.v2` (regression against the bundled fixture) and the release certificate (eligibility) are named and documented as separate gates. (#16)
- Legacy `risk_flag_accuracy` stays in scorecards, labelled legacy and excluded from release decisions. (#16)

### Fixed

- Rationale parity was checked only when `severity_rationale` was non-empty, so a gold set with unjustified risk flags validated. It is now checked unconditionally, and blank rationales are rejected. (#15)
- When two labels collapsed onto the same clause, the last risk flag silently won. Duplicates are now reported, a duplicate with a different severity is reported as a conflict, and the first prediction wins. (#15)

## [0.5.0] - 2026-09-01

### Added

- Clause coverage by source span. Each clause type carries a verbatim anchor and owns the region up to the next anchor; it counts as covered when a grounded citation falls inside that region. Labels never enter the comparison. Span coverage measures citation placement, not comprehension, and is reported beside the label-based scores. (#14)
- `make anchor-check` and a CI step fail the build when an anchor matches zero places or more than one. (#14)
- Gold sets state whose review they encode: party, governing law, objective and risk appetite. All three are conservative reviews for Northwind Materials GmbH under German law, with the GDPR also governing the DPA and the data-protection points of the SaaS agreement: as Disclosing Party to the NDA, as Customer under the SaaS agreement and as Controller under the DPA. (#14)

### Changed

- The traffic snapshot docs recommend a least-privilege fine-grained token instead of a classic token with the `repo` scope.

## [0.4.1] - 2026-09-01

### Added

- Risk precision, recall and F1 over identification, severity accuracy on jointly identified risks, and a severity confusion count. Risk accuracy alone was blind to false positives. (#13)
- `run-provenance.json`, which records generation and scoring times separately, the scorer version, and digests of gold sets and source contracts. (#13)

### Changed

- The live adapter defaults to `claude-opus-5`.
- The 2026-08-28 live comparison is retracted: it compared two separate generations and its raw output was not preserved. A controlled experiment replaces it, scoring one captured, hashed output with aliasing off and on. (#13)
- Aliasing is documented as a known limitation (recall reaches at most 0.818 and the map does not transfer between runs), with source-span anchoring as the migration path. (#13)

### Fixed

- `_severity_rationale` was silently discarded, so rationales were never validated. `ExpectedAnswer` now forbids unknown fields, types `risk_flags` as `Severity` and requires exactly one rationale per flag. (#13)
- Citation grounding accepted reordered or partly substituted quotes (unordered token sets at 85 percent overlap). It now requires an exact contiguous span of the normalised source and returns the span offsets. (#13)
- The live adapter capped responses at 2000 tokens, which truncated full reviews into invalid JSON. The cap is raised and configurable, and truncation raises an explicit error. (#13)

## [0.4.0] - 2026-08-31

### Added

- `clause_aliases` in gold sets map a synonym onto the gold set's own name for the same clause. A test asserts every alias targets a declared clause type and none shadows a canonical name. (#12)
- The dated live run `examples/live-run-claude-opus-4-8-2026-08-28.md`, with scores before and after aliasing. Its comparison was retracted in 0.4.1. (#12)
- A severity rationale for every risk flag in each gold set. (#11)
- `docs/ANNOTATION_GUIDELINE.md`: clause naming, severity calibration, why every stub carries exactly one fabricated citation, and why a fixture is never tuned to clear a threshold. (#10)

### Changed

- The NDA and SaaS agreements gain six clauses each, with deliberate defects. Coverage grows from twenty expected clauses to thirty-two. (#11)
- The case study covers three agreement types, the adversarial campaign and the DPA result. (#10)

### Fixed

- Clause types were compared by string equality, so a correct review using other labels scored as a failure. On the DPA case a live run went from 0.40 to 1.00 clause F1 and from 0.00 to 1.00 risk accuracy. These figures were withdrawn in 0.4.1, because they compare two separate model outputs, not one output scored twice. (#12)

## [0.3.0] - 2026-08-28

### Added

- Art. 28(3) GDPR data processing agreements as a third contract type: a synthetic agreement, a gold answer across lit. a to h plus Chapter V transfers, a stub fixture and six adversarial scenarios. (#9)
- The live adapter model is selectable with `--model` or `CONTRACT_EVAL_MODEL`. (#9)
- A CI workflow that writes a weekly repository traffic snapshot to an orphan `traffic-stats` branch. Views and clones are null until a `TRAFFIC_TOKEN` secret is present.

### Changed

- The case set lives in `contract_eval.cases.ALL_CASES`; no consumer hardcodes it. (#9)
- The campaign validator requires a semantic control for every case it covers and rejects an unknown `base_case`. (#9)

## [0.2.0] - 2026-08-28

The package version in `pyproject.toml` was not bumped for this tag and still reads `0.1.0`.

### Added

- Benchmark release certificates, verified end to end. (#7)
- An adversarial contract robustness lab with a committed campaign and report. (#7)
- CI gates for the release certificate and the robustness campaign. Certificate tampering, benchmark drift and robustness-report drift fail the build. (#7)
- A verification manifest (`verification-manifest.v1`) that records the release certificate and robustness campaign as verification artifacts and validation commands. It replaces the `portfolio-proof.v1` contract and drops its hiring-oriented metadata. (#8)

### Changed

- Relicensed under MIT.

## [0.1.0] - 2026-07-02

### Added

- The `contract-eval` package, scaffolded with uv, with Pydantic models for review output and expected answers.
- Synthetic NDA and SaaS agreements, each with expected answers and a stub fixture.
- A stub adapter and an optional live adapter. The live adapter ships as an optional extra with a reproducible demo-live path.
- A scorer with clause, risk, citation and hallucination metrics.
- An `evaluate` CLI and a scorecard renderer.
- A case study, and README sections on human judgment and known limitations, with diagrams.
- A live frontier-model scorecard snapshot.

[Unreleased]: https://github.com/sebastianfoerste/contract-review-eval-harness/compare/v0.7.0-rc1...HEAD
[0.7.0-rc1]: https://github.com/sebastianfoerste/contract-review-eval-harness/compare/v0.6.0...v0.7.0-rc1
[0.6.0]: https://github.com/sebastianfoerste/contract-review-eval-harness/compare/v0.5.2...v0.6.0
[0.5.2]: https://github.com/sebastianfoerste/contract-review-eval-harness/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/sebastianfoerste/contract-review-eval-harness/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/sebastianfoerste/contract-review-eval-harness/compare/v0.4.1...v0.5.0
[0.4.1]: https://github.com/sebastianfoerste/contract-review-eval-harness/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/sebastianfoerste/contract-review-eval-harness/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/sebastianfoerste/contract-review-eval-harness/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/sebastianfoerste/contract-review-eval-harness/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/sebastianfoerste/contract-review-eval-harness/releases/tag/v0.1.0
