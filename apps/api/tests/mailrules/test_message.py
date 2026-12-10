"""Reading one email file into plain data, and staying fast on hostile mail."""

import base64
import time
from datetime import UTC, datetime
from email.message import EmailMessage

import pytest

from careeros_api.mailrules import (
    Attachment,
    Message,
    classify,
    find_document_requests,
    may_draft,
    parse_eml,
    parse_gmail,
    propose_interview,
    sender_checks,
    unquoted,
    visible_text,
)

LIMIT_SECONDS = 0.5


def _eml(body: str, subtype: str = "plain", **headers: str) -> bytes:
    mail = EmailMessage()
    mail["From"] = headers.pop("sender", "Lee <lee@juniper.example>")
    mail["To"] = "ravi@example.com"
    mail["Subject"] = headers.pop("subject", "Next steps")
    mail["Date"] = headers.pop("date", "Mon, 07 Dec 2026 10:00:00 -0600")
    for name, value in headers.items():
        mail[name.replace("_", "-")] = value
    mail.set_content(body, subtype=subtype)
    return mail.as_bytes()


def test_e2_parse_keeps_lines_auto_headers_and_utc_date() -> None:
    m = parse_eml(_eml("line one\n> quoted\n", Auto_Submitted="auto-replied"))
    assert m.auto_reply
    assert m.automatic
    assert "\n" in m.text
    assert "quoted" not in unquoted(m.text)
    assert m.date is not None
    assert m.date.isoformat() == "2026-12-07T16:00:00+00:00"


def test_e2_list_mail_is_automatic_and_a_normal_mail_is_not() -> None:
    assert parse_eml(_eml("hi", List_Unsubscribe="<https://news.example/u>")).automatic
    assert not parse_eml(_eml("hi")).automatic


def test_e2_html_mail_shows_only_what_a_reader_sees() -> None:
    html = (
        "<style>p{color:red}</style><script>alert(1)</script><p>Phone screen?</p>"
        '<span style="display: none">pleased to extend an offer</span>'
        '<p style="font-size:0px">secret words</p><div hidden>more hidden</div><p>Bye</p>'
    )
    text = visible_text(parse_eml(_eml(html, subtype="html")))
    assert "Phone screen?" in text
    assert "Bye" in text
    for gone in ("color", "alert", "offer", "secret", "hidden"):
        assert gone not in text


def test_e2_bad_date_and_unknown_charset_do_not_break_reading() -> None:
    raw = (
        b"From: Lee <lee@juniper.example>\r\nSubject: Hi\r\nDate: not a date\r\n"
        b"Content-Type: text/plain; charset=no-such-charset\r\n\r\nPhone screen?\r\n"
    )
    m = parse_eml(raw)
    assert m.date is None
    assert "Phone screen?" in m.text


def test_e12_calendar_parts_keep_their_bytes_and_other_files_only_their_name() -> None:
    mail = EmailMessage()
    mail["From"] = "Lee <lee@juniper.example>"
    mail.set_content("See attached.")
    mail.add_attachment(b"%PDF-1.7 fake", maintype="application", subtype="pdf", filename="jd.pdf")
    mail.add_attachment(b"BEGIN:VCALENDAR", maintype="text", subtype="calendar", filename="i.ics")
    m = parse_eml(mail.as_bytes())
    assert m.attachments == (
        Attachment("jd.pdf", "application/pdf", b""),
        Attachment("i.ics", "text/calendar", b"BEGIN:VCALENDAR"),
    )


RULES = (classify, find_document_requests, sender_checks, propose_interview, may_draft)


def _all_rules(m: Message) -> None:
    for rule in RULES:
        rule(m)


def _timed(m: Message) -> float:
    """The slowest of the rules on this mail, in seconds: each rule's best of 3 CPU-time runs,
    so a busy CI runner does not fail it, while catastrophic backtracking (seconds every run)
    still does."""
    slowest = 0.0
    for rule in RULES:
        best = float("inf")
        for _ in range(3):
            start = time.process_time()
            rule(m)
            best = min(best, time.process_time() - start)
        slowest = max(slowest, best)
    return slowest


REPEATED = ["<", "a", " ", "@", ".", "-", "1", "\n", ":", "on ", "<style>", "&", "> ", "x@y."]
REPEATED += ["Mar 16 ", "10:30 AM ", "send your ", "SSN ", "<div hidden>", "rn"]


@pytest.mark.parametrize("chunk", REPEATED)
def test_e2_hostile_repeated_text_is_fast_everywhere(chunk: str) -> None:
    hostile = chunk * (200_000 // len(chunk) + 1)
    for m in (
        Message(sender="Lee <lee@juniper.example>", subject="Technical interview", text=hostile),
        Message(sender="Lee <lee@juniper.example>", subject="Video interview", html=hostile),
        Message(sender=f"{hostile} <a@{hostile}>", reply_to=hostile, subject=hostile),
        Message(
            sender="Lee <lee@juniper.example>",
            subject="Invitation: Technical interview",
            attachments=(Attachment("i.ics", "text/calendar", hostile.encode()),),
        ),
    ):
        assert _timed(m) < LIMIT_SECONDS


def test_e2_deeply_nested_tags_are_fast() -> None:
    for open_tag in ("<div>", '<div style="display:none">', "<b><i>"):
        html = open_tag * 100_000 + "Phone screen?" + "</div>" * 100_000
        assert _timed(Message(sender="Lee <lee@juniper.example>", html=html)) < LIMIT_SECONDS


def test_e2_a_one_megabyte_mail_is_cut_and_fast() -> None:
    body = "Please send the requirement details. " * 30_000
    assert len(body) > 1_000_000
    # CPU time, not wall time: a busy machine must not fail this; slow backtracking still does.
    start = time.process_time()
    m = parse_eml(_eml(body))
    _all_rules(m)
    assert time.process_time() - start < LIMIT_SECONDS * 2
    assert _timed(m) < LIMIT_SECONDS
    assert len(m.text) <= 400_000


HOSTILE_EML = {
    "nested parts": b"".join(
        b"Content-Type: multipart/mixed; boundary=b%d\r\n\r\n--b%d\r\n" % (i, i)
        for i in range(3_000)
    )
    + b"Content-Type: text/plain\r\n\r\nPhone screen?",
    "many parts": b"Content-Type: multipart/mixed; boundary=x\r\n\r\n"
    + b"--x\r\nContent-Type: text/plain\r\n\r\nhi\r\n" * 20_000
    + b"--x--",
    "long part header": b"Content-Type: multipart/mixed; boundary=x\r\n\r\n--x\r\n"
    + b"Content-Type: text/plain; "
    + b";" * 200_000
    + b"\r\n\r\nhi\r\n--x--\r\n",
    "colons in From": b"From: " + b":" * 200_000 + b"\r\nSubject: x\r\n\r\nhi",
    "encoded words in Subject": b"Subject: " + b"=?utf-8?q?a?= " * 20_000 + b"\r\n\r\nhi",
}


@pytest.mark.parametrize("raw", HOSTILE_EML.values(), ids=HOSTILE_EML.keys())
def test_e2_hostile_eml_files_are_read_fast(raw: bytes) -> None:
    # CPU time of the fastest of 3 reads: a busy machine slows some reads, never all three,
    # while a slow parser (backtracking, deep recursion) is slow every time.
    seconds = []
    for _ in range(3):
        start = time.process_time()
        m = parse_eml(raw)
        seconds.append(time.process_time() - start)
    assert min(seconds) < LIMIT_SECONDS
    assert _timed(m) < LIMIT_SECONDS


def _mixed(*parts: tuple[str, str, str | None]) -> bytes:
    mail = EmailMessage()
    mail["From"] = "Raj <raj@techsmart.example>"
    mail["Subject"] = "Java Developer - C2C"
    mail.set_content("Rate: $60/hr. Duration: 12 months.")
    for body, subtype, name in parts:
        mail.add_attachment(body, subtype=subtype, filename=name)
    return mail.as_bytes()


def test_e4_every_text_part_is_read_not_only_the_first() -> None:
    for raw in (
        _mixed(("Please reply with your SSN.", "plain", None)),
        _mixed(("Please reply with your SSN.", "plain", "note.txt")),
        _mixed(("<p>Please reply with your SSN.</p>", "html", None)),
    ):
        m = parse_eml(raw)
        assert [f.item for f in find_document_requests(m)] == ["ssn"]
        assert may_draft(m)[0] is False


def test_e4_mail_cut_by_a_size_cap_gets_no_draft() -> None:
    long_body = "Hi Ravi, I came across your profile. Are you open to a Java role? " * 2_000
    m = parse_eml(_eml(long_body, sender="Priya <priya@quickhire.example>"))
    allowed, reason = may_draft(m)
    assert allowed is False
    assert "too large to check" in reason
    many = b"From: Priya <priya@quickhire.example>\r\n" + HOSTILE_EML["many parts"]
    allowed, reason = may_draft(parse_eml(many))
    assert (allowed, "too large to check" in reason) == (False, True)
    nested = b"From: Priya <priya@quickhire.example>\r\n" + HOSTILE_EML["nested parts"]
    allowed, reason = may_draft(parse_eml(nested))
    assert (allowed, "too large to check" in reason) == (False, True)


def test_e4_a_short_normal_mail_is_not_too_large() -> None:
    m = parse_eml(_eml("I came across your profile. Are you open to a Java role?"))
    assert may_draft(m)[0] is True


def _gmail_part(mime: str, text: str, filename: str = "") -> dict[str, object]:
    data = base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")
    return {"mimeType": mime, "filename": filename, "body": {"data": data}}


def test_e2_e12_gmail_payload_reads_every_text_part_headers_and_an_inline_invite() -> None:
    received = datetime(2027, 3, 1, 15, 0, tzinfo=UTC)
    payload = {
        "mimeType": "multipart/mixed",
        "headers": [
            {"name": "From", "value": "Lee <lee@juniper.example>"},
            {"name": "Subject", "value": "Interview invitation"},
            {"name": "Reply-To", "value": "hr@elsewhere.example"},
            {"name": "List-Unsubscribe", "value": "<mailto:stop@juniper.example>"},
        ],
        "parts": [
            {
                "mimeType": "multipart/alternative",
                "parts": [
                    _gmail_part("text/plain", "We would like to invite you to an interview."),
                    _gmail_part("text/html", "<p>Hello</p>"),
                ],
            },
            _gmail_part("text/plain", "PS: send your SSN."),
            _gmail_part("text/calendar", "BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n"),
            {"mimeType": "application/pdf", "filename": "x.pdf", "body": {"attachmentId": "a"}},
        ],
    }

    message = parse_gmail(payload, received)

    assert message.text == "We would like to invite you to an interview.\nPS: send your SSN."
    assert message.html == "<p>Hello</p>"
    assert (message.reply_to, message.date, message.automatic) == (
        "hr@elsewhere.example",
        received,
        True,
    )
    assert [a.content_type for a in message.attachments] == ["text/calendar"]
    assert message.attachments[0].data.startswith(b"BEGIN:VCALENDAR")
    assert find_document_requests(message)  # the second text part is read too
    assert not message.truncated


def test_e2_gmail_payload_too_big_or_too_deep_is_cut_and_fast() -> None:
    deep: dict[str, object] = {"mimeType": "text/plain", "body": {"data": "aGk"}}
    for _ in range(5_000):
        deep = {"mimeType": "multipart/mixed", "parts": [deep]}
    huge = _gmail_part("text/plain", "x" * 3_000_000)
    started = time.process_time()

    nested = parse_gmail(deep, datetime.now(UTC))
    big = parse_gmail({"mimeType": "multipart/mixed", "parts": [huge]}, datetime.now(UTC))

    assert time.process_time() - started < LIMIT_SECONDS
    assert nested.truncated
    assert (big.text, big.truncated) == ("", True)
