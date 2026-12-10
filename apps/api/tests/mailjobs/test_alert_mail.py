"""Board alert digests become one alert-only job per listed job, with clean board links."""

from urllib.parse import urlsplit

import pytest

from careeros_api.mailjobs import Message, jobs_from_mail
from careeros_api.mailjobs.alerts import canonical
from tests.mailjobs.mails import (
    ALERTS,
    MONSTER_NOT_ALERTS,
    MONSTER_PAY,
    T0,
    linkedin,
    mail,
    monster,
    monster_link,
    monster_text,
    rows,
)
from tests.support.timing import best_cpu_seconds

TRACKING = ("utm_", "trk", "refId", "trackingId", "tk=", "midToken", "from=", "pos=", "ao=", "tsid")
HOSTS = {
    "linkedin": "www.linkedin.com",
    "indeed": "www.indeed.com",
    "dice": "www.dice.com",
    "glassdoor": "www.glassdoor.com",
    "ziprecruiter": "www.ziprecruiter.com",
    "wellfound": "wellfound.com",
    "hiringcafe": "hiring.cafe",
    "monster": "www.monster.com",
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
    message = mail("jobalerts-noreply@linkedin.com", "Jobs", html=html)
    assert best_cpu_seconds(lambda: jobs_from_mail(message), limit=0.5) < 0.5
    jobs = jobs_from_mail(message)
    assert len(jobs) <= 200


def test_co_brd_04_monster_links_are_the_job_page_without_tracking() -> None:
    jobs = jobs_from_mail(ALERTS[-1][1])
    assert [j.job.url for j in jobs] == [
        monster_link(n, title, place) for n, (title, _, place) in enumerate(rows(8))
    ]
    assert jobs[0].job.url == (
        "https://www.monster.com/job-openings/backend-engineer-python-kansas-city-mo-remote"
        "--5c1e7a20-9b3d-4f6a-8e2c-000000000000"
    )


def test_co_brd_04_monster_pay_is_read_only_where_the_alert_states_it() -> None:
    jobs = jobs_from_mail(ALERTS[-1][1])
    assert [j.pay_text for j in jobs[:4]] == [MONSTER_PAY[0], None, MONSTER_PAY[1], None]
    hourly, yearly = jobs[0].facts["pay"]["value"], jobs[2].facts["pay"]["value"]
    assert (hourly["min"], hourly["max"], hourly["period"]) == ("60", "70", "hour")
    assert (yearly["min"], yearly["max"], yearly["period"]) == ("95000", "120000", "year")
    assert jobs[1].facts["pay"] == {"value": "unknown"}
    assert jobs[0].job.locations == ("Kansas City, MO (Remote)",)  # pay is not the place


def test_co_brd_04_monster_job_listed_twice_is_one_job() -> None:
    html = monster(rows(2)) + monster(rows(2))
    jobs = jobs_from_mail(mail("Monster <jobalerts@monster.com>", "Jobs", html=html))
    assert [j.job.title for j in jobs] == [title for title, _, _ in rows(2)]


@pytest.mark.parametrize(
    "message", MONSTER_NOT_ALERTS, ids=["newsletter", "hyphen", "suffix", "not"]
)
def test_co_brd_04_monster_newsletter_and_lookalike_senders_give_no_jobs(message: Message) -> None:
    assert jobs_from_mail(message) == []


def test_co_brd_04_monster_text_only_alert_gives_no_jobs_yet() -> None:
    text_only = mail("Monster <jobalerts@monster.com>", "Jobs", monster_text(rows(3)))
    assert jobs_from_mail(text_only) == []


def test_co_brd_04_monster_canonical_link() -> None:
    uid = "5c1e7a20-9b3d-4f6a-8e2c-000000000007"
    clean = f"https://www.monster.com/job-openings/data-engineer-austin-tx--{uid}"
    assert canonical("monster", f"{clean}?mstr_dist=true&utm_campaign=ja") == clean
    assert (
        canonical("monster", f"https://monster.com/job-openings/data-engineer-austin-tx--{uid}/")
        == clean
    )
    assert canonical("monster", clean.replace("https:", "http:")) is None
    assert (
        canonical("monster", clean.replace("www.monster.com", "www.monster.com.evil.example"))
        is None
    )
    assert canonical("monster", clean.replace(uid, "12345")) is None
    assert canonical("monster", "https://www.monster.com/jobs/search?q=python") is None
    assert canonical("monster", f"https://www.monster.com/job-openings/--{uid}") is None


_MONSTER_TAG = (
    "<a href='https://www.monster.com/job-openings/a--5c1e7a20-9b3d-4f6a-8e2c-000000000001?x=1'>"
)


@pytest.mark.parametrize(
    "html",
    [
        "<div>" * 200_000,
        _MONSTER_TAG * 3_000,
        "<a href='https://www.monster.com/job-openings/" + "a-" * 100_000 + "'>t</a>",
        "<a href='https://www.monster.com/job-openings/" + "-" * 1_000 + "'>t</a>" * 200,
        "<td>$1 - </td>" * 20_000,
        _MONSTER_TAG + "t</a><p>Co</p><p>" + "$1 - $2 " * 30_000 + "</p>",
        monster(rows(20)) * 40,
    ],
    ids=["nested", "many-links", "long-slug", "dashes", "pay-like", "long-pay", "big-digest"],
)
def test_co_brd_04_hostile_monster_alerts_are_fast(html: str) -> None:
    message = mail("Monster <jobalerts@monster.com>", "Jobs", html=html)
    assert best_cpu_seconds(lambda: jobs_from_mail(message)) < 0.5
    assert len(jobs_from_mail(message)) <= 200
