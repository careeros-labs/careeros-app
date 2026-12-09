"""J4b channel shares: measured per channel, a suggestion only, and changes only once approved."""

from careeros_api.channels import plan

NOW = {"direct_employer": 40, "staffing_vendor": 25, "vendor_mail": 15, "referral": 15, "other": 5}


def test_j4b_the_channel_comes_from_the_job_never_a_new_column() -> None:
    assert plan.channel_of(vendor_mail=True, poster_kind="employer") == "vendor_mail"
    assert plan.channel_of(vendor_mail=False, poster_kind="staffing_agency") == "staffing_vendor"
    assert plan.channel_of(vendor_mail=False, poster_kind="prime_vendor") == "staffing_vendor"
    assert plan.channel_of(vendor_mail=False, poster_kind="employer") == "direct_employer"
    assert plan.channel_of(vendor_mail=False, poster_kind=None) == "other"


def test_j4b_too_few_applications_give_no_suggestion() -> None:
    counts = {"direct_employer": (5, 1), "staffing_vendor": (4, 4)}
    suggested, why = plan.suggest(NOW, counts)
    assert suggested is None
    assert why == ["Too few applications to compare channels (each needs 5 in the last 56 days)."]


def test_j4b_share_moves_toward_the_channel_that_answers_more_and_adds_up_to_100() -> None:
    # Direct: 1 answer of 10; staffing: 6 of 10. Smoothed rates 2/12 and 7/12 split their 65%.
    counts = {"direct_employer": (10, 1), "staffing_vendor": (10, 6)}
    suggested, why = plan.suggest(NOW, counts)
    assert suggested == {
        "direct_employer": 14,
        "staffing_vendor": 51,
        "vendor_mail": 15,
        "referral": 15,
        "other": 5,
    }
    assert sum(suggested.values()) == 100
    assert why == [
        "Direct employer: 1 answer from 10 applications",
        "Staffing vendor: 6 answers from 10 applications",
    ]


def test_j4b_a_channel_with_no_answers_keeps_the_floor() -> None:
    counts = {"direct_employer": (20, 0), "staffing_vendor": (20, 19)}
    suggested, _ = plan.suggest(NOW, counts)
    assert suggested is not None
    assert suggested["direct_employer"] >= 5
    assert sum(suggested.values()) == 100
