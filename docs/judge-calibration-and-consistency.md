# Judge calibration and run consistency

Two diagnostics for teams that use this harness beside their own review product. Neither changes a release decision, and no model grades anything in this repository.

## Checking a pass/fail judge

Some questions about a review have no exact-match answer, for example whether a redline's tone is market standard. A team may give such a question to an LLM judge. `contract-eval judge-check` measures that judge against labels a human wrote.

```bash
contract-eval judge-check examples/judge/labels-worked-example.json --observed 720/1000
```

The input ([schema](../schemas/judge-labels.schema.json)) holds one question, an `origin` that declares the human labels real (`human`) or invented (`synthetic`), and, for each output, an id, the human verdict, the judge's verdict and the split the output belongs to. The command cannot check the declared origin. PASS is the positive class.

| Measure | Definition |
| --- | --- |
| TPR | share of outputs the human passed that the judge also passed |
| TNR | share of outputs the human failed that the judge also failed |
| Cohen's kappa | agreement beyond chance; `not defined` when chance agreement is already complete |
| Corrected pass rate | Rogan-Gladen estimate, `(observed + TNR - 1) / (TPR + TNR - 1)`, limited to 0 to 1; `observed` is the judge's pass rate on outputs no human labelled, given as `--observed passes/total` |

The decision is `CALIBRATED` only when the human labels are real, a held-out `test` split exists, each human class has at least 30 test labels, and TPR and TNR both exceed 0.80. Every other result is `NOT_CALIBRATED` with the reasons listed, and the command exits 1. It exits 2 without a decision when the input is unusable, and also when `--observed` is given but no rate can be corrected, because the scored labels lack one human class or TPR + TNR is 1 or less. Leave `--observed` out to see the decision for such a judge. The thresholds are conventions of this repository, and the intervals beside each rate show how much a small sample leaves open.

Accuracy is printed and never decides. On a set with 90 percent good outputs, a judge that always answers PASS is 90 percent accurate and misses every failure.

`contract_eval.judge_calibration.assign_splits` assigns 15 percent of the labels to `train`, 40 percent to `dev` and 45 percent to `test`, separately for each human class and by hashed id. Take few-shot examples from `train` only, tune the prompt on `dev`, and score `test` once. Assign the splits once: running the function again after adding labels can move an example from `train` or `dev` to `test`.

The interval around the corrected rate comes from a simulation that draws TPR, TNR and the observed rate from their own uncertainty (a Beta distribution with a Jeffreys prior), so it includes the sampling error of the labelled set, also when the judge made no error there. The corrected rate assumes that the judge errs on the unlabelled outputs as often as it did on the labelled ones. A new contract type or a new model can break that assumption, and the judge then needs new labels.

**Status.** The committed example is synthetic. Its counts (60, 10, 6 and 24) were invented to show the arithmetic, and it is reported as `NOT_CALIBRATED`, partly because its TNR is exactly 0.80. No judge has been calibrated in this repository, because no human pass/fail labels exist for one yet.

## Checking how reliably repeated runs find a risk

`contract-eval consistency` reads several reviews of one bundled contract and reports, for each expected risk, how often the runs flagged it at the answer set's severity.

```bash
contract-eval consistency run-1.json run-2.json run-3.json --case nda -k 3
```

- **pass@k** is the chance that at least one of k runs drawn from the recorded ones got the risk right.
- **pass^k** is the chance that all k did.

Both are counted exactly, without replacement. With s correct runs out of n, pass^k is C(s, k) / C(n, k). By default the command covers the `high` risks; `--severity all` covers every expected risk.

Consistency is not correctness. A deterministic step gives the same result on every run, including the same wrong result, so moving a step into code raises pass^k only when that code is right. Copies of one file are reported, because they are not independent runs.

**Status.** The repository holds the review output of one live run per bundled contract, dated 1 September 2026. The [record of 29 June 2026](../examples/live-run-claude-opus-4-8-2026-06-29.md) covers three runs on the NDA and the SaaS agreement but kept only their scores. No pass^k figure is published, since that needs the outputs of repeated live runs.
