# Verify the release certificate offline

For a legal or procurement team that wants to check the committed
[release certificate](../examples/release-certificate.md) itself and not take a green CI
badge for it. Cloning the repository and installing the Python packages download; every
check below then runs on your machine without a network connection and without an API
key.

[Release certificate, gates and robustness lab](certificate-and-robustness.md) explains the
policy behind the decision. This page is only about checking the file.

## What the certificate is, and what it is not

| Question | Answer |
|---|---|
| What does it cover? | The three bundled synthetic contracts (`nda`, `saas`, `dpa`) and the committed stub review of each, `fixtures/<case>_stub.json`. No vendor product and no live model. |
| What does it decide? | `REJECT`. The stub reviews are flawed on purpose, one invented quotation each, so that the gate is seen to catch them. The certificate is not a pass for anything. |
| Is it dated? | No. The file has no date field. `git log -1 --format=%cI -- examples/release-certificate.json` prints when the file was last committed, by the committer's clock. |
| Is it signed? | No. `integrity_sha256` is a plain SHA-256 with no key behind it. Anyone who edits the file can compute a new one, so it catches an accidental change and not a forgery. |
| Does it name a tool and a version? | No. It names its schema and its policy. The reviewed output is identified by the SHA-256 of its file, and no field holds a tool name, a harness version or a commit. |
| What does that leave? | Reproduction. The decision is trustworthy because you can rebuild it from the files of a commit you can name, as described below. |

## 1. Get the repository at a commit you can name

```bash
git clone -c core.autocrlf=false https://github.com/sebastianfoerste/contract-review-eval-harness
cd contract-review-eval-harness
git rev-parse HEAD
```

Write the printed commit down. The certificate holds no version, so this commit is what
your verification refers to. If you were given a commit or a tag, check it out first with
`git checkout <commit>`.

- A certificate verifies with the files and the code of the commit it sits in. Checked
  against another commit whose contracts, answer sets or reviews differ, it is reported
  `INVALID`, with an `input_manifest_mismatch` for every case that moved.
- The hashes are taken over the bytes of each file. A checkout that converts line endings
  changes those bytes, which is why the clone above turns `core.autocrlf` off. Git for
  Windows is often set up to convert.
- Run every command below from the root of the checkout. The verifier reads the contracts,
  answer sets and reviews from the directory it is started in.

## 2. Check the recorded input hashes with standard tools

The certificate lists, for each case, the SHA-256 of the contract, of the answer set and of
the reviewed output. This step uses only the Python standard library and `sha256sum`, and
nothing of the harness:

```bash
python3 -c '
import json
certificate = json.load(open("examples/release-certificate.json", encoding="utf-8"))
for case in certificate["cases"]:
    for entry in case["input_manifest"].values():
        print(entry["sha256"] + "  " + entry["path"])
' | sha256sum -c -
```

It prints nine lines ending in `OK`, three for each case. `shasum -a 256 -c -` reads the
same list where `sha256sum` is not installed. A line ending in `FAILED` means the file in
your checkout is not the file the certificate was issued on.

## 3. Recompute the integrity digest

`integrity_sha256` is the SHA-256 of the certificate without that one field, written as
canonical JSON: keys sorted, no whitespace between tokens, UTF-8, characters outside ASCII
not escaped. It is not the hash of the file on disk, so indentation does not count.

```bash
python3 -c '
import hashlib, json
certificate = json.load(open("examples/release-certificate.json", encoding="utf-8"))
recorded = certificate.pop("integrity_sha256")
canonical = json.dumps(certificate, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
computed = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
print("recorded", recorded)
print("computed", computed)
print("MATCH" if recorded == computed else "MISMATCH")
'
```

`MATCH` shows that the file is consistent with itself. It does not show who wrote it.
`input_manifest_sha256` in each case is the same digest over that case's `input_manifest`.

## 4. Install the harness

Steps 2 and 3 show that the file is intact. Rebuilding the decision needs the scorer.
Install [uv](https://docs.astral.sh/uv/) (CI pins version 0.13.5), then:

```bash
uv sync --locked
```

`--locked` installs exactly the package versions in `uv.lock` and stops if the lockfile no
longer matches `pyproject.toml`. If the Python version in `.python-version` is not on the
machine, uv downloads it too. This is the last step that needs a network connection; you
can disconnect now.

## 5. Rebuild the decision

```bash
uv run --offline python -m contract_eval verify-certificate --certificate examples/release-certificate.json
```

The command scores the three committed stub reviews again, builds a certificate from the
files in the checkout and compares the committed one with it, part by part. It calls no
model. It prints a result of this shape and exits with status 0:

```json
{
  "schema": "contract-review-eval.release-certificate-verification.v1",
  "status": "VALID",
  "verification_scope": "full",
  "errors": [],
  "policy": "contract-review-eval.strict-legal-release-policy.v2.1",
  "verified_cases": ["dpa", "nda", "saas"],
  "certificate_integrity_sha256": "<64 hex digits>",
  "expected_integrity_sha256": "<the same 64 hex digits>",
  "external_actions_allowed": false,
  "verification_sha256": "<64 hex digits>"
}
```

| Field | Meaning |
|---|---|
| `status` | `VALID` only when `errors` is empty. Exit status 0 for `VALID`, 1 for `INVALID` or a file that cannot be read. |
| `verification_scope` | `full` means every score and every decision was recomputed. Require it. A certificate in an older format can be `VALID` at `integrity_only`, which recomputes no decision. |
| `errors` | What did not reproduce, such as `certificate_integrity_mismatch`, `suite_decision_mismatch` or `nda:score_reproduction_mismatch`. |
| `policy` | The policy the certificate was checked under. |
| `certificate_integrity_sha256` | The digest the file you passed states. |
| `expected_integrity_sha256` | The digest of the certificate rebuilt from your checkout. For a certificate that reproduces, the two are equal, and equal to the value from step 3. |
| `verification_sha256` | A digest over this result, computed like the one in step 3. It is the same on every run that reaches the same result. |

`make certificate-check` runs the same rebuild on the committed file, requires both `VALID`
and `full`, and prints one line. `make certificate-verify` is the command above without
`--offline`.

## 6. Watch a changed certificate fail

A check that has never failed in front of you proves little. Change the decision in a copy
and verify the copy:

```bash
sed 's/"suite_decision": "REJECT"/"suite_decision": "PILOT_ELIGIBLE"/' \
  examples/release-certificate.json > /tmp/edited-certificate.json
uv run --offline python -m contract_eval verify-certificate --certificate /tmp/edited-certificate.json
```

The result is `INVALID` with `certificate_integrity_mismatch` and `suite_decision_mismatch`,
and the exit status is 1. A forger would also recompute `integrity_sha256`. The first error
then goes away and `suite_decision_mismatch` stays, because the rebuilt certificate still
says `REJECT`: the digest does not protect the file, the rebuild does.

## 7. Write down what you verified

The certificate does not carry these, so your record has to:

- the date of your verification, and who ran it;
- the commit from step 1;
- `integrity_sha256` of the certificate, and `status`, `verification_scope` and
  `verification_sha256` of the result;
- the output of `uv --version` and `uv run python --version`.

Anyone with the same commit can repeat steps 2 to 5 and must reach the same digests.

## What a `VALID` result does and does not show

It shows that, at this commit, the certificate is what the scorer produces from the
contracts, answer sets and reviews it names, under the policy it publishes, and that
nothing in it was changed afterwards.

It does not show:

- **Who issued it, or when.** See the table at the top.
- **That the answer sets are right.** They encode one reviewer's judgment, and a second
  annotation is pending; see [limitations and safety](overview.md#limitations-and-safety).
- **Anything about a product.** The certificate covers the bundled stub reviews only.
- **That reliance is permitted.** The file says so itself, in `review_gate` and in
  `"external_actions_allowed": false`. Even `PILOT_ELIGIBLE` supports a supervised pilot at
  most; see [what passing means](ci.md#what-passing-means).

Only the JSON file is checked. `examples/release-certificate.md` is a rendering of it for
reading, and no command compares it with a rebuild.

## If you are assessing a vendor's tool

No command issues a certificate for another tool. What exists for a tool's own output:

- [`contract-eval score`](score-your-own-tool.md) scores one review against a bundled
  contract, or against your own contract and answer set, and decides it under the same
  policy. `--format json` prints a result that names its inputs by SHA-256 and is sealed
  with `result_sha256`, computed as in step 3 without the `result_sha256` field. A result on
  your own answer set is marked `comparison_only`.
- That result has no date, no tool name, no harness version and no signature, and no
  command verifies a stored one. To check it, run `score` again at the same harness commit,
  on the same files and with the same options, and compare `result_sha256`. Write the paths
  of the review and of your own contract and answer set the same way, because the result
  records them.
- [Regression monitoring](regression-monitoring.md) compares the reviews of two versions of
  a tool.

A dated, signed report for one tool and version would need an issue date, the tool's name
and version, the harness commit and a signature. None of them exists in this repository
yet, and this page does not stand in for them.
