"""The metric dictionary: one written definition for every number the tracker shows. The code that
counts a number (insights/service.py, metrics.py) and the page that explains it ("How is this
counted?") read the same words, so they cannot drift apart."""

from pydantic import BaseModel

SMALL_NUMBERS = (
    "Under 5 cases: only 'x of n'. 5 to 29: 'x of n' with a 95% Wilson range. 30 or more: the"
    " percent with its range."
)
COUNTS_ONLY = "Under 30 cases only counts, never a percent."
WINDOW = "Applications sent in the last 7, 30 or 90 days (by the day they were sent)."
MATURITY = "Final once every counted application is 30 days old; until then it is still open."


class MetricDef(BaseModel):
    key: str
    name: str
    definition: str
    numerator: str
    denominator: str
    window: str
    small_number_rule: str


def _m(
    key: str,
    name: str,
    definition: str,
    numerator: str,
    denominator: str,
    window: str = WINDOW,
    rule: str = SMALL_NUMBERS,
) -> MetricDef:
    return MetricDef(
        key=key,
        name=name,
        definition=definition,
        numerator=numerator,
        denominator=denominator,
        window=window,
        small_number_rule=rule,
    )


_SENT = "Applications you sent in the window"
DICTIONARY: tuple[MetricDef, ...] = (
    _m(
        "reply",
        "Response rate",
        "Someone answered: a move to screening, assessment, interview, offer or rejection, or a"
        " reply you logged. A 'thank you for applying' receipt is not a reply. " + MATURITY,
        "Applications with a reply",
        _SENT,
    ),
    _m(
        "positive_response",
        "Positive response rate",
        "Someone moved you forward: screening, assessment, interview, offer, negotiating or"
        " accepted. A rejection is a reply but not a positive one. " + MATURITY,
        "Applications that reached screening or any later forward stage",
        _SENT,
    ),
    _m(
        "screen",
        "Screen rate",
        "You reached a live screening step: the Screening stage or any interview or offer"
        " stage. An assessment alone does not count. " + MATURITY,
        "Applications that reached screening, interview or offer",
        _SENT,
    ),
    _m(
        "interview",
        "Interview rate",
        "You reached an interview, offer, negotiating or accepted. " + MATURITY,
        "Applications that reached an interview or later",
        _SENT,
    ),
    _m(
        "offer",
        "Offer rate (of interviews)",
        "Of the applications that reached an interview, how many reached an offer. Final once"
        " every interview is 60 days old.",
        "Interviewed applications that reached an offer",
        "Interviewed applications",
    ),
    _m(
        "time_to_first_reply",
        "Time to first reply",
        "Calendar days from sending to the first reply. Silence counts: the share with any reply"
        " by day 7, 14 and 30 only counts applications at least that old.",
        "Applications with a reply within that many days",
        "Applications at least that many days old",
        rule="The median shows from 5 timed replies. " + SMALL_NUMBERS,
    ),
    _m(
        "applications_per_week",
        "Applications per week",
        "Applications sent in each week (Monday to Sunday, UTC).",
        "Applications sent that week",
        "None: a count",
        rule="A count, so no percent is ever shown.",
    ),
    _m(
        "interviews_per_week",
        "Interviews per week",
        "Applications of the window whose first interview step happened in each week (Monday to"
        " Sunday, UTC). An imported interview has no known date and is left out.",
        "Applications whose first interview was that week",
        "None: a count",
        rule="A count, so no percent is ever shown.",
    ),
    _m(
        "source_quality",
        "Source quality",
        "The response and interview rate of the applications from one board or source.",
        "Applications from the source with a reply (or an interview)",
        "Applications you sent from the source",
    ),
    _m(
        "resume_performance",
        "Resume performance",
        "The response, positive and interview rate of applications by the resume you sent for"
        " the job (a sent resume first, else the newest approved one). No tailored resume"
        " recorded is its own group.",
        "Applications with that resume that got a reply (positive, interview)",
        "Applications with that resume",
    ),
    _m(
        "vendor_reply_speed",
        "Vendor reply speed",
        "How fast a vendor answers: calendar days from sending to the first reply, in buckets:"
        " same day, 1-3 days, 4-7 days, longer, no reply (30 or more days, none yet). Younger"
        " silence is 'still waiting'. Replies with no known time are left out.",
        "Applications through that vendor in that bucket",
        "Applications through that vendor (an RTR you logged names the job)",
        rule=COUNTS_ONLY + " From 30 cases each bucket also shows its percent.",
    ),
    _m(
        "fit_band_outcome",
        "Fit band and outcome",
        "The replies, interviews and offers by the fit band of the job. Scored with your profile"
        " as it is now, not as it was when you applied (the band shown at apply is not stored"
        " yet).",
        "Applications in the band with a reply, interview or offer",
        "Applications you sent in the band",
    ),
    _m(
        "compare",
        "Fair comparison",
        "Two sources or two resumes side by side. Only applications sent 30 or more days ago"
        " count, on both sides, so recent silence is never held against a side. Each side needs"
        " 20 of them. P(A better)"
        " is the chance, from a Beta(1+replies, 1+silent) model of each side's reply rate, that"
        " A's true rate is higher. A winner is named only at 0.9 or more.",
        "Applications with a reply on that side",
        "Applications on that side",
        rule="Each side's rate follows the one small-number rule. " + SMALL_NUMBERS,
    ),
    _m(
        "predictors",
        "What predicts hiring",
        "Interviews per week, channel mix, applications per week, role breadth (distinct job"
        " titles) and days since your last interview. They describe your search; no number here"
        " proves it causes a hire.",
        "See each number",
        "See each number",
        rule="Shares follow the one small-number rule; per-week numbers are counts.",
    ),
)
BY_KEY = {m.key: m for m in DICTIONARY}
