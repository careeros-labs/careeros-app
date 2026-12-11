"""Sender checks from the mail's own Authentication-Results header: only Gmail's topmost one
counts. Every header, domain and mail here is made up."""

from datetime import UTC, datetime

from careeros_api.mail import signals
from careeros_api.mailrules import may_draft, parse_eml, parse_gmail, sender_checks, stops_draft
from tests.support.timing import best_cpu_seconds

GMAIL = "mx.google.com"
OUTREACH = "Hi Ravi, I came across your profile. Are you open to a Java role?"


def _eml(*results: str, sender: str = "Lee <lee@juniper.example>") -> bytes:
    lines = [f"Authentication-Results: {r}" for r in results]
    return "\r\n".join(
        [
            *lines,
            f"From: {sender}",
            "To: ravi@example.com",
            "Subject: Java role",
            "Content-Type: text/plain",
            "",
            OUTREACH,
            "",
        ]
    ).encode()


def _codes(*results: str, sender: str = "Lee <lee@juniper.example>") -> list[str]:
    return [f.code for f in sender_checks(parse_eml(_eml(*results, sender=sender)))]


def test_e11_an_aligned_dkim_pass_is_no_flag() -> None:
    header = f"{GMAIL}; dkim=pass header.i=@juniper.example header.s=s1 header.b=Ab12; spf=none"
    assert _codes(header) == []
    sub = f"{GMAIL}; dkim=pass header.d=mail.juniper.example; spf=fail smtp.mailfrom=x.example"
    assert _codes(sub) == []


def test_e11_a_dmarc_fail_is_a_flag_with_a_plain_reason() -> None:
    header = (
        f"{GMAIL}; dkim=none; spf=pass smtp.mailfrom=bulk.example;"
        " dmarc=fail (p=REJECT sp=REJECT dis=REJECT) header.from=juniper.example"
    )
    [flag] = sender_checks(parse_eml(_eml(header)))
    assert flag.code == "dmarc_fail"
    assert "juniper.example" in flag.reason
    assert flag.quote


def test_e11_spf_fail_and_no_dkim_is_a_flag() -> None:
    header = (
        f"{GMAIL}; spf=fail (sender not permitted) smtp.mailfrom=lee@juniper.example; dkim=none"
    )
    assert _codes(header) == ["spf_dkim_fail"]
    other = f"{GMAIL}; dkim=pass header.i=@mailer.example; spf=pass smtp.mailfrom=b@mailer.example"
    assert _codes(other) == ["spf_dkim_fail"]  # passes, but for another domain


def test_e11_a_forged_header_lower_down_never_beats_gmails_top_one() -> None:
    gmail_says = f"{GMAIL}; dkim=none; spf=fail smtp.mailfrom=juniper.example; dmarc=fail"
    forged = f"{GMAIL}; dkim=pass header.i=@juniper.example; spf=pass; dmarc=pass"
    own = "mail.juniper.example; dkim=pass header.i=@juniper.example; dmarc=pass"
    assert _codes(gmail_says, forged) == ["dmarc_fail"]
    assert _codes(gmail_says, forged, own) == ["dmarc_fail"]
    assert _codes(own, gmail_says, forged) == ["dmarc_fail"]


def test_e11_without_gmails_header_it_is_only_a_note_and_a_draft_is_still_offered() -> None:
    m = parse_eml(_eml("mail.juniper.example; dkim=pass header.i=@juniper.example; dmarc=pass"))
    [flag] = sender_checks(m)
    assert flag.code == "auth_missing"
    assert may_draft(m)[0] is True
    assert _codes() == ["auth_missing"]
    assert _codes("mx.google.com.evil.example; dmarc=pass") == ["auth_missing"]


def test_e11_a_big_company_or_hiring_system_failing_its_checks_gets_no_draft() -> None:
    failed = f"{GMAIL}; dkim=none; spf=softfail smtp.mailfrom=microsoft.com; dmarc=fail"
    m = parse_eml(_eml(failed, sender="Microsoft Careers <careers@microsoft.com>"))
    assert [f.code for f in sender_checks(m)] == ["dmarc_fail"]
    allowed, reason = may_draft(m)
    assert allowed is False
    assert "microsoft.com" in reason
    unsigned = f"{GMAIL}; spf=fail smtp.mailfrom=no-reply@greenhouse.io; dkim=none"
    m = parse_eml(_eml(unsigned, sender="Hiring <no-reply@greenhouse.io>"))
    assert may_draft(m)[0] is False
    vendor = parse_eml(_eml(failed, sender="Priya <priya@quickhire.example>"))
    assert [f.code for f in sender_checks(vendor)] == ["dmarc_fail"]
    assert may_draft(vendor)[0] is True  # a small vendor's broken setup is only a note


def test_e11_comments_case_folding_and_junk_are_read_safely() -> None:
    header = (
        "MX.Google.COM 1;\r\n\tDKIM=Pass (good (nested; header.i=@evil.example) sig)"
        ' header.i="@Juniper.Example" header.s=s1;\r\n  ;; junk ; =fail ; spf ; dmarc='
    )
    assert _codes(header) == []
    assert _codes(f"(comment first) {GMAIL}; dmarc=fail") == ["dmarc_fail"]
    assert _codes(f"{GMAIL}; dmarc=fail header.from=other.example") == ["spf_dkim_fail"]
    assert _codes(f"{GMAIL}; none") == ["spf_dkim_fail"]
    assert _codes(f"{GMAIL}; dkim=pass (unclosed comment header.i=@juniper.example") == [
        "spf_dkim_fail"
    ]


def test_e11_gmail_payload_keeps_the_headers_in_order() -> None:
    headers = [
        {"name": "Authentication-Results", "value": f"{GMAIL}; dkim=none; dmarc=fail"},
        {"name": "From", "value": "Lee <lee@juniper.example>"},
        {"name": "authentication-results", "value": f"{GMAIL}; dmarc=pass"},
    ]
    m = parse_gmail({"headers": headers}, datetime(2027, 3, 1, tzinfo=UTC))
    assert [f.code for f in sender_checks(m)] == ["dmarc_fail"]


def test_e11_hostile_authentication_results_stay_fast() -> None:
    hostile = (
        f"{GMAIL}; " + "(" * 50_000 + ")" * 50_000,
        f"{GMAIL}; " + "dkim=pass header.i=@x.example; " * 3_500,
        f"{GMAIL}; " + '"' * 100_000,
        f"{GMAIL}; " + "\\(" * 50_000,
        "x" * 100_000,
    )
    for header in hostile:
        raw = _eml(*([header] * 30))
        assert sender_checks(parse_eml(raw)), header[:40]

        def check(raw: bytes = raw) -> object:
            return sender_checks(parse_eml(raw))

        spent = best_cpu_seconds(check, limit=0.5)
        assert spent < 0.5, header[:40]


def test_e11_the_inbox_says_the_new_flags_in_plain_words() -> None:
    for code in ("dmarc_fail", "spf_dkim_fail", "auth_missing"):
        [words] = signals.warnings([code])
        assert words != signals.CHECK_SENDER
        assert "dmarc" not in words.lower()


def test_e8_e11_a_stored_flag_stops_a_draft_as_the_fresh_check_would() -> None:
    assert not stops_draft("auth_missing", "arjun@talentbridge.example")
    assert not stops_draft("dmarc_fail", "arjun@talentbridge.example")
    assert not stops_draft("spf_dkim_fail", "arjun@talentbridge.example")
    assert stops_draft("dmarc_fail", "jobs@microsoft.com")
    assert stops_draft("spf_dkim_fail", "no-reply@us.greenhouse-mail.io")
    assert stops_draft("reply_to_differs", "arjun@talentbridge.example")
    assert stops_draft("a_code_from_later", "arjun@talentbridge.example")
