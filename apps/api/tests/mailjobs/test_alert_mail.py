"""Board alert digests become one alert-only job per listed job, with clean board links."""

import time
from urllib.parse import urlsplit

import pytest

from careeros_api.mailjobs import Message, jobs_from_mail
from careeros_api.mailjobs.alerts import canonical
from tests.mailjobs.mails import ALERTS, T0, linkedin, mail, rows

TRACKING = ("utm_", "trk", "refId", "trackingId", "tk=", "midToken", "from=", "pos=", "ao=", "tsid")
HOSTS = {
    "linkedin": "www.linkedin.com",
    "indeed": "www.indeed.com",
    "dice": "www.dice.com",
    "glassdoor": "www.glassdoor.com",
    "ziprecruiter": "www.ziprecruiter.com",
    "wellfound": "wellfound.com",
    "hiringcafe": "hiring.cafe",
}


@pytest.mark.parametrize(("board", "message", "count"), ALERTS, ids=[a[0] for a in ALERTS])
def test_e5_each_board_digest(board: str, message: Message, count: int) -> None:
    jobs = jobs_from_mail(message)
    want = rows(count)
    assert [(j.job.title, j.company, j.job.locations) for j in jobs] == [
        (title, company, (place,)) for title, company, place in want
    ]
    for job in jobs:
        assert job.kind == "job_alert"
        assert job.source == board
        assert job.alert_only is True
        assert job.arrived_at == T0
        assert job.job.text == ""
        assert job.requirement_key is None
        link = urlsplit(job.job.url)
        assert (link.scheme, link.hostname) == ("https", HOSTS[board])
        assert not any(marker in job.job.url for marker in TRACKING), job.job.url
        assert job.job.source_job_id.startswith(f"{board}:")
    assert len({j.job.url for j in jobs}) == count


def test_e5_linkedin_links_are_rebuilt_from_the_job_id() -> None:
    jobs = jobs_from_mail(ALERTS[0][1])
    assert [j.job.url for j in jobs] == [
        "https://www.linkedin.com/jobs/view/4100000001/",
        "https://www.linkedin.com/jobs/view/4100000002/",
        "https://www.linkedin.com/jobs/view/4100000003/",
    ]


def test_e5_alert_jobs_get_title_level_facts_only() -> None:
    jobs = jobs_from_mail(ALERTS[1][1])
    by_title = {j.job.title: j for j in jobs}
    assert by_title["Senior Software Engineer, Platform"].facts["level"]["value"] == "senior"
    assert by_title["Staff Machine Learning Engineer"].facts["level"]["value"] == "staff"
    remote = by_title["Python Developer"]
    assert remote.facts["workplace"]["value"] == "remote"
    assert remote.facts["pay"] == {"value": "unknown"}
    assert remote.facts["citizenship"] == {"value": "unknown"}


def test_e5_insecure_and_lookalike_links_are_dropped() -> None:
    html = (
        '<a href="javascript:alert(1)">Engineer</a><p>Evil Co</p><p>Remote</p>'
        '<a href="https://www.linkedin.com.evil.example/jobs/view/1234567/">Engineer</a>'
        "<p>Evil Co</p><p>Remote</p>"
        '<a href="https://user:pw@www.linkedin.com/jobs/view/1234567/">Engineer</a>'
        "<p>Evil Co</p><p>Remote</p>"
        '<a href="http://www.linkedin.com/jobs/view/1234568/">Engineer</a><p>Evil Co</p>'
        '<a href="https://www.linkedin.com:8443/jobs/view/1234569/">Engineer</a><p>Evil Co</p>'
        '<a href="https://tracker.example/?u=https%3A%2F%2Fwww.linkedin.com%2Fjobs%2Fview%2F'
        '4100000077%2F%3Ftrk%3Dx">Real role</a><p>Good Co · Remote</p>'
    )
    jobs = jobs_from_mail(mail("jobalerts-noreply@linkedin.com", "Jobs", html=html))
    assert [(j.job.title, j.job.url) for j in jobs] == [
        ("Real role", "https://www.linkedin.com/jobs/view/4100000077/")
    ]


def test_e5_insecure_dice_job_is_left_out() -> None:
    html = (
        '<a href="http://www.dice.com/job-detail/3f2a9c1e-7b4d-4e8a-9c0f-000000000001">Insecure</a>'
        "<p>Co</p><p>Remote</p>"
    )
    assert jobs_from_mail(mail("jobalerts@connect.dice.com", "Jobs", html=html)) == []


def test_e5_board_needs_its_own_sender_domain() -> None:
    html = linkedin(rows(3))
    assert jobs_from_mail(mail("LinkedIn <jobs@linkedin.example.net>", "Jobs", html=html)) == []
    assert jobs_from_mail(mail("Indeed <alert@notindeed.com>", "Jobs", html=html)) == []


def test_e5_board_mail_without_jobs_is_not_a_vendor_requirement() -> None:
    profile = mail(
        "Dice <jobalerts@connect.dice.com>",
        "Your profile was viewed",
        "Role: Java Developer | Rate: $60/hr C2C",
        "<p>Your Dice profile was viewed 3 times.</p>",
    )
    assert jobs_from_mail(profile) == []


def test_e5_canonical_never_follows_and_strips_tracking() -> None:
    assert canonical("indeed", "https://www.indeed.com/viewjob?jk=1a2b3c4d5e6f7a8b&from=ja") == (
        "https://www.indeed.com/viewjob?jk=1a2b3c4d5e6f7a8b"
    )
    assert canonical("indeed", "https://www.indeed.com/viewjob?from=ja") is None
    assert canonical("linkedin", "https://www.linkedin.com/jobs/view/12/") is None
    assert canonical("linkedin", "https://" + "a" * 5000) is None
    assert canonical("linkedin", "https://[::1") is None


@pytest.mark.parametrize(
    "html",
    [
        "<div>" * 200_000,
        "<a href='https://www.linkedin.com/jobs/view/4100000001/?x=1'>" * 20_000,
        "x" * 1_000_000,
        "<" * 1_000_000,
        linkedin(rows(20)) * 400,
        "<a href='https://x.example/?" + "u=https%3A&" * 100_000 + "'>t</a>",
    ],
    ids=["nested", "many-links", "one-mb", "angles", "big-digest", "long-query"],
)
def test_e5_hostile_alerts_are_fast(html: str) -> None:
    # CPU time, not wall time: a busy machine must not fail this; slow backtracking still does.
    start = time.process_time()
    jobs = jobs_from_mail(mail("jobalerts-noreply@linkedin.com", "Jobs", html=html))
    assert time.process_time() - start < 0.5
    assert len(jobs) <= 200
