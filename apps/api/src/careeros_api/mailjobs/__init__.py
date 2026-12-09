"""Job-search mail as job postings: vendor requirements and board alert digests. Pure parsing,
no network; mail text is untrusted data and is never obeyed."""

from careeros_api.mailjobs.alerts import alert_jobs, board_of
from careeros_api.mailjobs.message import MailJob, Message
from careeros_api.mailjobs.vendor import is_hotlist, vendor_job

__all__ = ["MailJob", "Message", "jobs_from_mail"]


def jobs_from_mail(msg: Message) -> list[MailJob]:
    """The jobs in one mail: every job of a board's alert digest, or the one requirement in a
    vendor mail. A consultant hotlist and any other mail give none."""
    if board := board_of(msg.sender):
        return alert_jobs(msg, board)
    if is_hotlist(msg):
        return []
    job = vendor_job(msg)
    return [job] if job else []
