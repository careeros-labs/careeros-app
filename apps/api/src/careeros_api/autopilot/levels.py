"""Autonomy level (L0..L4) per person per task (CO-AUTO-01; book product/requirements.md line 541
and research/notes/strategy/autopilot.md Q6). The defaults and the ceilings live HERE, in code,
never in a rules file: a ceiling that never moves cannot be edited away.

L0 suggest (the person does it) | L1 prepare (the person taps Yes) | L2 act with an undo window |
L3 act and tell in the digest | L4 silent (log and weekly review only).

Defaults follow the "Careful" preset: anything that leaves in the person's name is at most L1;
internal work starts higher. This slice only stores the choice; nothing reads it yet, and nothing
moves up on its own (CO-AUTO-03/04 hold that back).

task                           default ceiling  why
find                                4       4   internal: ingest, dedupe, expire
score                               4       4   internal: rank and ghost-job flag
pick                                1       3   chooses what to apply to
tailor                              1       3   facts only from evidence (H1)
cover_letter                        1       2   leaves in the person's name
apply_greenhouse_lever_ashby        1       3   review before submit; H3 CAPTCHA, H4 no duplicate
apply_other                         0       0   Workday, iCIMS, boards: needs an account password
email_confirmation / rejection      4       4   only fills the tracker
email_job_alert                     3       4   internal: new jobs for the tracker
email_hotlist                       3       4   internal: classified, then thrown away (H9)
email_recruiter_outreach            1       2   a reply leaves in the person's name
email_vendor_requirement            1       1   RTR requests arrive here: L1 forever
email_interview                     1       2   a reply or a slot leaves in the person's name
email_assessment                    0       1   notify and remind
email_offer                         0       1   offer, pay talk, start date: L1 forever
email_document_request              0       1   ID / SSN / bank / signature: L1 forever (H11)
email_unknown                       0       1   scam signals, unknown sender
follow_up                           1       2   at most one per thread
calendar_hold                       3       3   inside the person's own calendar
contact_capture                     4       4   source and confidence kept
cold_outreach                       1       1   a new recipient is always a tap
profile_refresh                     1       1   the person confirms every new fact (H1)
interview_prep                      3       4   internal only
weekly_plan                         3       3   internal only

Anything that costs money, meets a CAPTCHA or uses a password the person did not approve is L0
forever; the only such task today is apply_other. New legal questions are always a card (H2).
"""

_SPEC: dict[str, tuple[int, int, str]] = {  # task: (default, ceiling, plain words)
    "find": (4, 4, "Find jobs"),
    "score": (4, 4, "Score and rank jobs"),
    "pick": (1, 3, "Pick jobs to apply to"),
    "tailor": (1, 3, "Tailor your resume"),
    "cover_letter": (1, 2, "Write cover letters and free-text answers"),
    "apply_greenhouse_lever_ashby": (1, 3, "Apply on Greenhouse, Lever and Ashby"),
    "apply_other": (0, 0, "Apply on other sites (they need your password)"),
    "email_confirmation": (4, 4, "Mail: application confirmations"),
    "email_rejection": (4, 4, "Mail: rejections"),
    "email_job_alert": (3, 4, "Mail: job alerts"),
    "email_hotlist": (3, 4, "Mail: vendor hotlists"),
    "email_recruiter_outreach": (1, 2, "Mail: recruiter messages"),
    "email_vendor_requirement": (1, 1, "Mail: vendor requirements and RTR requests"),
    "email_interview": (1, 2, "Mail: interview scheduling"),
    "email_assessment": (0, 1, "Mail: assessment invites"),
    "email_offer": (0, 1, "Mail: offers and pay talk"),
    "email_document_request": (0, 1, "Mail: ID, SSN, bank or signature requests"),
    "email_unknown": (0, 1, "Mail: unknown senders"),
    "follow_up": (1, 2, "Follow up when nobody replies"),
    "calendar_hold": (3, 3, "Hold calendar time for interviews"),
    "contact_capture": (4, 4, "Save contacts from signatures and postings"),
    "cold_outreach": (1, 1, "Write to a new person"),
    "profile_refresh": (1, 1, "Refresh your profile"),
    "interview_prep": (3, 4, "Prepare for an interview"),
    "weekly_plan": (3, 3, "Weekly plan and review"),
}
TASKS = tuple(_SPEC)
DEFAULT = {t: d for t, (d, _, _) in _SPEC.items()}
CEILING = {t: c for t, (_, c, _) in _SPEC.items()}
# CO-AUTO-03: a task goes above its default (or L1) only after clean runs and one tap; until that
# promotion path exists, this is as high as a person may set it.
ALLOWED = {t: min(CEILING[t], max(DEFAULT[t], 1)) for t in _SPEC}
LABEL = {t: w for t, (_, _, w) in _SPEC.items()}
