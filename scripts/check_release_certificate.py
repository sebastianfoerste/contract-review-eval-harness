"""Fail when the committed release certificate differs from a deterministic rebuild."""

from pathlib import Path

from contract_eval.cases import ALL_CASES
from contract_eval.cli import evaluate_case
from contract_eval.release_certificate import load_certificate, verify_release_certificate

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    scores = {case: evaluate_case(case, live=False) for case in ALL_CASES}
    path = ROOT / "examples" / "release-certificate.json"
    if not path.is_file():
        print("missing committed artifact: examples/release-certificate.json")
        return 1
    try:
        actual = load_certificate(path)
    except ValueError as exc:
        print(f"release certificate verification failed: {exc}")
        return 1
    verification = verify_release_certificate(actual, scores, root=ROOT)
    # The committed certificate has to be reproduced. An older schema can be VALID for
    # integrity only, which says nothing about its decisions.
    if verification["status"] != "VALID" or verification["verification_scope"] != "full":
        print(
            "release certificate verification failed: "
            + (", ".join(verification["errors"])
               or f"verified as {verification['verification_scope']}, not reproduced in full")
        )
        print("run `make certificate` and commit the result")
        return 1
    print(
        "release-certificate check passed: "
        f"{verification['verification_sha256']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
