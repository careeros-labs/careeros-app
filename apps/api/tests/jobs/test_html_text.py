"""Plain text from job HTML: every reader's job text goes through html_to_text."""

import pytest

from careeros_api.jobs.text import MAX_TEXT, html_to_text
from tests.support.timing import best_cpu_seconds


def test_c2_a_quoted_attribute_with_a_greater_than_sign_does_not_leak_into_the_text() -> None:
    # Seen 10 Dec on a careers site: class names like "[&>svg]:size-3.5" ended the tag early.
    page = (
        '<nav class="flex [&>svg]:size-3.5"><a href="/jobs">Jobs</a></nav>'
        "<div data-x='a>b' title=\"1 > 0\"><p>Build pipelines.</p></div>"
    )
    assert html_to_text(page) == "Jobs Build pipelines."


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("<p>One</p><p>Two</p>", "One\nTwo"),
        (
            "&lt;p&gt;Escaped&lt;/p&gt;&lt;ul&gt;&lt;li&gt;once&lt;/li&gt;&lt;/ul&gt;",
            "Escaped\nonce",
        ),
        ("Line<br>break<br/>here", "Line\nbreak\nhere"),
        ("<b>Pay</b> &amp; benefits", "Pay & benefits"),
        ('<p>Unclosed quote <a title="x>Apply</a></p>', "Unclosed quote Apply"),
        ("", ""),
        (None, ""),
    ],
)
def test_c2_html_to_text_keeps_what_it_did_before(given: str | None, expected: str) -> None:
    assert html_to_text(given) == expected


@pytest.mark.parametrize(
    "hostile",
    ['<a title="' * 50_000, "<" * 200_000, '<a b="c' + ">" * 200_000, "<a b='" + "x<" * 100_000],
    ids=["unclosed quotes", "only <", "one quote then >", "quote then many <"],
)
def test_c2_hostile_html_is_read_in_linear_time(hostile: str) -> None:
    text = (hostile * 4)[:MAX_TEXT]
    assert best_cpu_seconds(lambda: html_to_text(text), limit=0.5) < 0.5
