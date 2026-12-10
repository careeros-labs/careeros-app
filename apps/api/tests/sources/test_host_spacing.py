"""Boards on one shared host (Greenhouse, Lever, Bullhorn's public-restN) are read one after the
other: requests to one host stay at least the pause apart across reads, not only inside one."""

import pytest

from careeros_api.sources.service import PAUSE_SECONDS, HostSpacing, learn_crawl_delay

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


async def test_c2_a_sites_crawl_delay_widens_its_gap_at_once_and_only_for_it() -> None:
    time = FakeTime()
    spacing = HostSpacing(2.0, time.clock, time.sleep)
    await spacing.wait("careers.example.com")  # the robots.txt request
    learn_crawl_delay(
        spacing, "https://careers.example.com/robots.txt", b"User-agent: *\nCrawl-delay: 5\n"
    )
    await spacing.wait("careers.example.com")  # the sitemap, right after
    await spacing.wait("api.lever.co")
    assert time.slept == [5.0]


def test_c2_a_crawl_delay_shorter_than_the_gap_or_another_file_changes_nothing() -> None:
    time = FakeTime()
    spacing = HostSpacing(2.0, time.clock, time.sleep)
    learn_crawl_delay(
        spacing, "https://a.example.com/robots.txt", b"User-agent: *\nCrawl-delay: 1\n"
    )
    learn_crawl_delay(spacing, "https://b.example.com/jobs.txt", b"User-agent: *\nCrawl-delay: 9\n")
    assert [spacing.reserve(h) for h in ("a.example.com", "a.example.com")] == [0.0, 2.0]
    assert [spacing.reserve(h) for h in ("b.example.com", "b.example.com")] == [0.0, 2.0]


def test_c2_the_gap_is_two_seconds_by_default() -> None:
    assert PAUSE_SECONDS == 2.0
