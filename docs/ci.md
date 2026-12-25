# Gate your CI on contract-eval

Three ways to fail a build on the release decision for a contract review, from least to
most code. Each judges every review on its own and compares it with no earlier one. To see
whether a new version of your tool does worse than the one before, use
[regression monitoring](regression-monitoring.md).

## 1. The GitHub Action

The repository root is a composite action. It installs `contract-eval` from the action's
own checkout (contract-eval itself need not be on PyPI; its dependencies are
still downloaded), runs [`contract-eval score`](score-your-own-tool.md) on
every review file you name, writes a summary table and each scorecard to the job
summary, and fails the step on `REJECT`.

```yaml
- name: Score the reviews
  uses: sebastianfoerste/contract-review-eval-harness@cc879e83ea5a6c59e0024746806e1c7e36759d97 # main as of 2026-12-22
  with:
    reviews: reviews/*.json
    case: nda
```

No release tag contains `action.yml` yet, so pin a full commit SHA: a tag or `@main`
can move, a SHA cannot. Update the SHA deliberately when you want a newer scorer.
`uses: sebastianfoerste/contract-review-eval-harness@main` follows the branch and is
unpinned; use it only to try the action out.

A complete workflow to copy is in
[`examples/ci/contract-eval.yml`](../examples/ci/contract-eval.yml).

| Input | Default | Meaning |
|---|---|---|
| `reviews` | required | review JSON files: whitespace-separated paths or globs, `**` recurses |
| `case` | | bundled case: `nda`, `saas` or `dpa` |
| `contract`, `gold` | | your own contract and answer set, instead of `case` |
| `aliases` | `on` | apply the answer set's declared clause synonyms |
| `fail-on` | `reject` | `human-review` also fails on `HUMAN_REVIEW_REQUIRED` |
| `out` | `contract-eval-results` | per review: a scorecard (`.md`) and sealed result (`.json`) named after the review's path, so `reviews/nda.json` writes `reviews__nda.md` and `reviews__nda.json` |
| `python-version` | `3.12` | Python that runs the harness, 3.11 or later |

| Output | Meaning |
|---|---|
| `decision` | worst decision across the reviews: `REJECT`, `HUMAN_REVIEW_REQUIRED` or `PILOT_ELIGIBLE` |
| `results-dir` | the `out` directory, for `actions/upload-artifact` |

The step exits 1 when a decision fails the gate and 2 when a review or answer set
cannot be read; each failing file gets an error annotation naming the blockers and
review items. A result scored against your own answer set is labelled *comparison
only, not certifiable*, exactly as on the command line.

The action runs on Linux and macOS runners. Inputs reach the scorer as environment
variables, so a file name is never executed as shell code. This repository's CI runs
the action against the deliberately flawed NDA stub and requires it to fail.

## 2. The command line

Any CI system can call the command directly and use its exit status:

```bash
uvx --from git+https://github.com/sebastianfoerste/contract-review-eval-harness \
  contract-eval score reviews/nda.json --case nda --out results
```

Append the printed scorecard to `$GITHUB_STEP_SUMMARY`, or keep `results/` as an
artifact.

### JUnit XML

For a CI system that reads JUnit XML test reports, print the release policy as one:

```bash
uvx --from git+https://github.com/sebastianfoerste/contract-review-eval-harness \
  contract-eval score reviews/nda.json --case nda --format junit > contract-eval.xml
```

The review is one test suite and each requirement in the
[release policy](metrics.md#release-policy) is one test case. An unmet requirement is a
failure: its `type` is `blocker` or `review_item`, its `message` is the failure code, and
its text gives the measured value and the condition. The suite's properties hold the case,
the policy, the decision, the alias mode, `comparison_only` and the `result_sha256` of the
JSON result for the same review. If your answer set has no `clause_anchors`,
`risk.evidence` cannot be checked and its test case is skipped.

- The exit status is the same as for the other formats. Under the default
  `--fail-on reject`, a review with review items and no blocker exits 0 while its report
  lists those items as failures; `--fail-on human-review` makes the two agree.
- A review that cannot be read exits 2 and prints no report.
- The suite is named after the review path you pass. Use a relative path if the report
  should not show a directory of the build machine.
- With `--out DIR`, `--format junit` also writes `DIR/score-<case>.xml`. Two reviews of the
  same case overwrite each other's files there, so give each its own directory.
- The GitHub Action does not write this report.

## 3. pytest

Installing the package registers a pytest plugin, so a reviewer's own test suite can
assert on a review:

```python
from contract_eval.pytest_plugin import assert_review_passes

def test_nda_review_is_releasable(contract_case):
    assert_review_passes("reviews/nda.json", contract_case("nda"))
```

[`examples/test_my_reviewer.py`](../examples/test_my_reviewer.py) is a complete
example, including a softer gate that fails only on `REJECT`.

## What passing means

`PILOT_ELIGIBLE` means every requirement of the release policy is met on that
contract. It supports a supervised pilot at most and never authorizes reliance on a
review: every flagged risk and every citation still needs a qualified lawyer.
