"""Job-search mail as job postings: vendor requirements and board alert digests. Pure parsing,
no network; mail text is untrusted data and is never obeyed."""

from careeros_api.mailjobs.alerts import BOARD_HOSTS, alert_jobs, board_of
from careeros_api.mailjobs.message import MailJob, Message
from careeros_api.mailjobs.page import posting_on, visible_text
from careeros_api.mailjobs.vendor import (
    HOTLIST,
    ROLE_NOUN,
    is_hotlist,
    is_marketing,
    job_subject,
    requirement_subject,
    vendor_job,
)

__all__ = [
    "BOARD_HOSTS",
    "HOTLIST",
    "ROLE_NOUN",
    "MailJob",
    "Message",
    "is_hotlist",
    "is_marketing",
    "jobs_from_mail",
    "might_hold_jobs",
    "posting_on",
    "requirement_subject",
    "visible_text",
]


def jobs_from_mail(msg: Message) -> list[MailJob]:
    """The jobs in one mail: every job of a board's alert digest, or the one requirement in a
    vendor mail. A consultant hotlist and any other mail give none."""
    if board := board_of(msg.sender):
        return alert_jobs(msg, board)
    if is_hotlist(msg):
        return []
    job = vendor_job(msg)
    return [job] if job else []


def might_hold_jobs(sender: str, subject: str) -> bool:
    """A first look from the From and Subject lines only, so other mail is never read in full:
    a board's alert sender, or a subject that names a role or a contract word."""
    return board_of(sender) is not None or job_subject(subject)
