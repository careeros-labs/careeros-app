"""CO-TRUST-01: a 0-100 trust score for a job and its sender, each input with its value, source
and effect. An input we do not have says "not known" and never lowers the score."""

from dataclasses import replace
from datetime import UTC, datetime

from careeros_api.jobtrust.score import Facts, Mail, score
from tests.support.timing import best_cpu_seconds

DEC3 = datetime(2026, 12, 3, tzinfo=UTC)
NOTHING = Facts(posting_levels=None, mails=[], vendor=None, h1b_filings=None, h1b_source=None)


def inputs(facts: Facts) -> dict[str, tuple[bool, int]]:
    return {i.code: (i.known, i.points) for i in score(facts).inputs}


def test_co_trust_01_a_job_with_nothing_known_has_no_score() -> None:
    got = score(NOTHING)
    assert got.rough_estimate is None
    assert all(not i.known and i.value == "not known" and i.points == 0 for i in got.inputs)
    assert {i.code for i in got.inputs} == {
        "posting_signs",
        "sender_checks",
        "sender_login_checks",
        "your_history",
        "h1b_filings",
        "domain_age",
        "e_verify",
    }


def test_co_trust_01_unknown_inputs_do_not_lower_the_score() -> None:
    clean = replace(NOTHING, posting_levels=[])
    assert score(clean).rough_estimate == 50  # no warning sign found adds nothing
    assert score(replace(clean, h1b_filings=0, h1b_source="x")).rough_estimate == 50


def test_co_trust_01_each_input_adds_its_own_points() -> None:
    full = replace(
        NOTHING,
        posting_levels=[],
        mails=[Mail(arrived_at=DEC3, flags=())],
        vendor=(1, 1, "apex.example"),
        h1b_filings=42,
        h1b_source="US Department of Labor, LCA disclosure data, FY2025",
    )
    assert inputs(full) == {
        "posting_signs": (True, 0),
        "sender_checks": (True, 0),
        "sender_login_checks": (False, 0),
        "your_history": (True, 15),
        "h1b_filings": (True, 0),
        "domain_age": (False, 0),
        "e_verify": (False, 0),
    }
    assert score(full).rough_estimate == 65  # only your own history raises it


def test_co_trust_01_scam_signs_lower_it_high_more_than_check() -> None:
    high = score(replace(NOTHING, posting_levels=["high"])).rough_estimate
    check = score(replace(NOTHING, posting_levels=["check"])).rough_estimate
    assert (high, check) == (25, 45)
    many = score(replace(NOTHING, posting_levels=["high"] * 9)).rough_estimate
    assert many == 0  # never below 0


def test_co_trust_01_a_strong_sender_flag_lowers_it_more_than_a_weak_one() -> None:
    def with_flags(*flags: str) -> int | None:
        return score(replace(NOTHING, mails=[Mail(arrived_at=DEC3, flags=flags)])).rough_estimate

    assert with_flags("lookalike_domain") == 30
    assert with_flags("reply_to_differs") == 42
    assert with_flags("lookalike_domain", "reply_to_differs") == 22
    assert with_flags("something_new") == 42  # a code this version does not know counts as weak


def test_co_trust_01_a_job_without_mail_has_no_sender_inputs() -> None:
    got = {i.code: i for i in score(replace(NOTHING, posting_levels=[])).inputs}
    assert got["sender_checks"].value == "not known"
    assert "no mail" in got["sender_checks"].source


def test_co_trust_01_every_input_names_its_source() -> None:
    full = replace(
        NOTHING,
        posting_levels=["check"],
        mails=[Mail(arrived_at=DEC3, flags=("reply_to_differs",))],
        vendor=(2, 1, "apex.example"),
        h1b_filings=7,
        h1b_source="US Department of Labor, LCA disclosure data, FY2025",
    )
    sources = {i.code: i.source for i in score(full).inputs}
    assert "words of the posting" in sources["posting_signs"]
    assert "3 Dec" in sources["sender_checks"]
    assert "Authentication-Results" in sources["sender_login_checks"]
    assert "RTRs" in sources["your_history"]
    assert "FY2025" in sources["h1b_filings"]
    assert all(sources.values())


def test_co_trust_01_never_says_scam_or_fear_words() -> None:
    bad = replace(NOTHING, posting_levels=["high"], mails=[Mail(DEC3, ("lookalike_domain",))])
    text = score(bad).model_dump_json().lower()
    assert "scam" not in text.replace("scam-shield", "")
    assert "danger" not in text


def test_co_trust_01_many_flags_are_fast() -> None:
    hostile = replace(
        NOTHING,
        posting_levels=["high"] * 50_000,
        mails=[Mail(DEC3, ("lookalike_domain",) * 10)] * 5_000,
    )
    assert best_cpu_seconds(lambda: score(hostile), limit=1) < 1


def test_co_trust_01_a_clean_job_never_shows_more_than_50_and_is_only_an_estimate() -> None:
    clean_public = replace(NOTHING, posting_levels=[], h1b_filings=40, h1b_source="DOL")
    clean_mail = replace(clean_public, mails=[Mail(DEC3, ())])
    for facts in (clean_public, clean_mail):
        got = score(facts)
        assert got.rough_estimate == 50
        assert got.weights_set is False
        assert "estimate" in got.note
        assert {i.value for i in got.inputs if i.known} <= {
            "no warning sign found (this is not proof)",
            "40 filings in the newest year",
        }
