"""Boards on one shared host (Greenhouse, Lever, Bullhorn's public-restN) are read one after the
other: requests to one host stay at least the pause apart across reads, not only inside one."""

import pytest

from careeros_api.sources.service import HostSpacing

pytestmark = pytest.mark.anyio


class FakeTime:
    def __init__(self) -> None:
        self.now = 100.0
        self.slept: list[float] = []

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


async def test_c2_requests_to_one_host_wait_for_the_gap_across_reads() -> None:
    time = FakeTime()
    spacing = HostSpacing(1.0, time.clock, time.sleep)
    await spacing.wait("boards-api.greenhouse.io")  # board A's only request
    time.now += 0.25
    await spacing.wait("boards-api.greenhouse.io")  # board B, read right after
    assert time.slept == [0.75]


async def test_c2_another_host_or_an_old_request_does_not_wait() -> None:
    time = FakeTime()
    spacing = HostSpacing(1.0, time.clock, time.sleep)
    await spacing.wait("boards-api.greenhouse.io")
    await spacing.wait("api.lever.co")
    time.now += 5
    await spacing.wait("boards-api.greenhouse.io")
    assert time.slept == []


def test_c2_callers_at_the_same_moment_line_up_one_gap_apart() -> None:
    time = FakeTime()
    spacing = HostSpacing(1.0, time.clock, time.sleep)
    # Each caller takes its slot before it sleeps, so the third waits two gaps, not one.
    assert [spacing.reserve("x.example.com") for _ in range(3)] == [0.0, 1.0, 2.0]
