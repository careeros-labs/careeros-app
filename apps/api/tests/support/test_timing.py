"""The speed-guard helper: stops at the first fast run, tries `runs` times when all are slow."""

import itertools
from types import SimpleNamespace

import pytest

from tests.support import timing
from tests.support.timing import best_cpu_seconds


def _fake_clock(monkeypatch: pytest.MonkeyPatch, seconds_per_run: list[float]) -> None:
    """A fake CPU clock where run n takes seconds_per_run[n]."""
    ticks = itertools.chain.from_iterable((0.0, s) for s in seconds_per_run)
    monkeypatch.setattr(timing, "time", SimpleNamespace(process_time=lambda: next(ticks)))


@pytest.mark.parametrize(
    ("seconds", "limit", "best", "runs"),
    [
        ([0.1, 0.1, 0.1], 0.5, 0.1, 1),  # healthy machine: one run is enough
        ([0.9, 0.2, 0.1], 0.5, 0.2, 2),  # one noisy run, then a fast one
        ([2.0, 0.9, 1.5], 0.5, 0.9, 3),  # backtracking: slow every time, all runs made
        ([0.3, 0.1, 0.2], None, 0.1, 3),  # no limit: always the best of all runs
    ],
)
def test_best_cpu_seconds(
    monkeypatch: pytest.MonkeyPatch,
    seconds: list[float],
    limit: float | None,
    best: float,
    runs: int,
) -> None:
    _fake_clock(monkeypatch, seconds)
    made: list[int] = []
    assert best_cpu_seconds(lambda: made.append(1), limit=limit) == best
    assert len(made) == runs


def _burn_cpu() -> None:
    sum(i * i for i in range(2_000_000))


def test_a_really_slow_function_fails_the_guard_on_every_run() -> None:
    calls: list[int] = []

    def slow() -> None:
        calls.append(1)
        _burn_cpu()

    limit = 0.001  # far under what the loop needs on any machine
    assert best_cpu_seconds(slow, limit=limit) >= limit
    assert len(calls) == 3  # never stopped early: every run was over the limit
