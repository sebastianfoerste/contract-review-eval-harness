"""Count adapter attempts by capture state, for the reports that score captures.

A capture is the record of one attempt, and only a completed one is scored. A report
that shows scores alone would read the same whether every attempt completed or most of
them failed. `build_leaderboard.py` and `generate_live_run_report.py` both count here.

The unit is the run id. A row that covers part of a run still shows the whole run's
count, so no row hides an attempt that the run's other rows would have shown.

A capture with the origin `legacy_file` was made afterwards from output someone had kept.
An attempt that failed in such a run left nothing to import, so the imports are counted
separately and each report says that its count may be missing failures.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, get_args

from contract_eval.capture import CapturedReview, CaptureState

# Every state a capture can hold, in the order the attempt passes through them.
STATES: tuple[str, ...] = get_args(CaptureState)


def count_attempts(captures: Iterable[CapturedReview], run_ids: Iterable[str]) -> dict[str, Any]:
    """The attempts on record for the named runs, in total and by state."""
    wanted = set(run_ids)
    by_state = dict.fromkeys(STATES, 0)
    imported = 0
    for capture in captures:
        if capture.run_id in wanted:
            by_state[capture.state] += 1
            imported += capture.origin == "legacy_file"
    attempted = sum(by_state.values())
    completed = by_state["completed"]
    return {
        "run_ids": sorted(wanted),
        "attempted": attempted,
        "completed": completed,
        "incomplete": completed < attempted,
        "imported": imported,
        "by_state": by_state,
    }
