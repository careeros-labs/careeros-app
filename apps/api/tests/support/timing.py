"""Speed guards for hostile text: how much CPU time a piece of work needs."""

import time
from collections.abc import Callable


def best_cpu_seconds(run: Callable[[], object], runs: int = 3, limit: float | None = None) -> float:
    """The fastest of `runs` calls of `run`, in CPU seconds (time.process_time).

    CPU time, not wall time, and the best of a few runs: a busy CI runner adds noise to some
    runs, never to all of them, while catastrophic regex backtracking costs seconds on every run,
    so a slow parser still fails the guard. With `limit`, it stops at the first run under it,
    so a healthy machine pays for one run only."""
    best = float("inf")
    for _ in range(runs):
        start = time.process_time()
        run()
        best = min(best, time.process_time() - start)
        if limit is not None and best < limit:
            break
    return best
