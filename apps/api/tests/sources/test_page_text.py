"""A careers-site job page with no JobPosting data block, read as plain text with strict checks."""

import pytest

from careeros_api.jobs.text import MAX_TEXT
from careeros_api.sources.readers.page_text import posting_from_text
from tests.support.timing import best_cpu_seconds

URL = "https://careers.example-bank.com/jobs/r-1042/data-engineer/"
ABOUT = "Example Bank builds data pipelines for payments. " * 15  # about 750 characters


def page(
    *,
    h1: str = '<h1 class="text-[34px] [&>svg]:size-3">Data Engineer</h1>',
    main: str = "main",
    about: str = ABOUT,
    apply: str = '<a class="btn" href="/apply/r-1042"><span>Apply now</span></a>',
    extra: str = "",
) -> bytes:
    return (
        "<html><head><title>Data Engineer | Example Bank Careers</title>"
        "<style>.hero{color:red}</style><script>var tracking = 'do not keep';</script></head>"
        '<body><nav><a href="/jobs">Jobs</a></nav>'
        f"<{main}>{h1}<p>Austin, Texas</p><p>Job ID: R-1042</p>{apply}<div>{about}</div>"
        f"<script>window.__STATE__ = {{}};</script></{main}>{extra}"
        "<footer>Privacy</footer></body></html>"
    ).encode()


def test_c2_a_plain_job_page_gives_its_title_and_the_main_text() -> None:
    job = posting_from_text(page(), URL)
    assert job is not None
    assert job.title == "Data Engineer"
    assert (job.source_job_id, job.url, job.apply_url) == (URL, URL, URL)
    assert job.text.startswith("Data Engineer\nAustin, Texas\nJob ID: R-1042\nApply now")
    assert "Example Bank builds data pipelines for payments." in job.text
    for kept_out in ("tracking", "__STATE__", "color:red", "Privacy", "size-3"):
        assert kept_out not in job.text
    # Place, pay, contract type and dates are never taken from the layout; facts come from the text.
    assert (job.locations, job.pay, job.employment, job.posted_at) == ((), None, None, None)
    assert job.raw == {"read_from": "page_text"}


def test_c2_an_apply_button_with_a_long_class_list_counts() -> None:
    # Seen 10 Dec: a real Apply button carried 700 characters of class names before its words.
    classes = "focus-visible:outline-2 lg:py-[29px]! [&>svg]:size-4 " * 14
    button = f'<a class="{classes}" href="/apply/r-1042">Apply now<svg></svg></a>'
    assert posting_from_text(page(apply=button), URL) is not None


def test_c2_an_article_counts_like_main() -> None:
    assert posting_from_text(page(main="article"), URL) is not None


@pytest.mark.parametrize(
    "body",
    [
        page(main="section"),  # no <main> or <article>: no way to tell the job from the rest
        page(h1=""),  # no title
        page(extra="<h1>Our teams</h1>"),  # two titles: a list or a landing page
        page(about="Short."),  # too little text to be a job
        page(apply=""),  # nothing to apply with: an info page
        page(h1="<h1>" + "Engineer " * 40 + "</h1>"),  # a title of 360 characters is not a title
    ],
    ids=["no main", "no h1", "two h1", "short", "no apply", "long title"],
)
def test_c2_a_page_that_fails_a_check_is_not_a_job(body: bytes) -> None:
    assert posting_from_text(body, URL) is None


@pytest.mark.parametrize(
    "hostile",
    ["<a " * 100_000, "<main>" + "<h1>" * 100_000, "<button>" + "<b>" * 100_000 + "apply"],
    ids=["open tags", "many h1", "deep apply"],
)
def test_c2_hostile_pages_are_read_in_linear_time(hostile: str) -> None:
    body = (hostile * 4)[:MAX_TEXT].encode()
    assert best_cpu_seconds(lambda: posting_from_text(body, URL), limit=0.5) < 0.5
