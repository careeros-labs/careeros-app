from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from careeros_api.jobs.schemas import EmploymentType, PayPeriod, TaxTerm
from careeros_api.matching.eligibility import WorkStatus
from careeros_api.matching.fit import LADDER, LadderLevel
from careeros_api.platform.sensitive import NoSensitive

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
# CO-PROF-05: a 4-step scale, not a yes/no.
WorkplacePreference = Literal[
    "onsite_or_remote", "onsite_preferred", "remote_preferred", "remote_only"
]


class ProfileIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Short


class ProfileOut(BaseModel):
    id: UUID
    name: str
    is_default: bool
    created_at: datetime


# One floor per way of being paid: a C2C rate and a W2 rate are not comparable.
FloorTaxTerm = Literal["c2c", "w2", "1099", "full_time"]
# The job's company kinds a person may prefer ("unknown" is what a posting does not say).
PreferredCompanyKind = Literal[
    "employer", "staffing_agency", "prime_vendor", "implementation_partner", "consulting"
]


class RateFloor(BaseModel):
    """The lowest pay the user will consider for one tax term. Money is Decimal, never float."""

    model_config = ConfigDict(extra="forbid")
    tax_term: FloorTaxTerm
    amount: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
    period: PayPeriod


MAX_SKILLS = 100


class SkillIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    skill: Short


class SkillsOut(BaseModel):
    skills: list[str]


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titles: Annotated[list[Short], Field(max_length=20)] = []
    places: Annotated[list[Short], Field(max_length=20)] = []
    workplace: WorkplacePreference | None = None
    employment_types: Annotated[list[EmploymentType], Field(max_length=6)] = []
    tax_terms: Annotated[list[TaxTerm], Field(max_length=6)] = []
    rate_floors: Annotated[list[RateFloor], Field(max_length=4)] = []
    skills: Annotated[list[Short], Field(max_length=MAX_SKILLS)] = []
    # CO-PROF-05: industries in the person's own words (jobs carry none yet, CO-ING-07); company
    # types use the job's company kind, so a saved choice can be matched to a posting.
    industries: Annotated[list[Short], Field(max_length=20)] = []
    company_types: Annotated[list[PreferredCompanyKind], Field(max_length=5)] = []
    # The person's own US work status (their word, never guessed); None = not set.
    # Immigration status is sensitive: stored only with the person's explicit OK, sent in the same
    # request, and never sent to an AI step.
    work_status: WorkStatus | None = None
    work_status_consent: bool = False
    # H-1B grace period inputs (sealed like the work status); used by the clock in /me/status.
    h1b_last_work_day: date | None = None
    h1b_i94_end: date | None = None
    # Level range on the ladder (internship .. principal); either end may stay open.
    level_floor: LadderLevel | None = None
    level_ceiling: LadderLevel | None = None

    @field_validator("rate_floors")
    @classmethod
    def one_floor_per_tax_term(cls, floors: list[RateFloor]) -> list[RateFloor]:
        terms = [floor.tax_term for floor in floors]
        if len(terms) != len(set(terms)):
            raise ValueError("one rate floor per tax term")
        return floors

    @model_validator(mode="after")
    def floor_not_above_ceiling(self) -> Preferences:
        if (
            self.level_floor
            and self.level_ceiling
            and LADDER.index(self.level_floor) > LADDER.index(self.level_ceiling)
        ):
            raise ValueError("level_floor is above level_ceiling")
        return self


class ResumeOut(BaseModel):
    id: UUID
    filename: str
    content_type: str
    size_bytes: int
    line_count: int
    scanned: bool  # no text found: probably an image of a page; nothing was guessed
    created_at: datetime
    already_uploaded: bool = False  # the same file was uploaded before; this is that earlier copy


class ResumeWarning(BaseModel):
    """Something in the person's own files a recruiter may read as dishonest. Only a warning."""

    kind: Literal["hidden_text", "dates_differ"]
    resume_id: UUID | None  # the upload it is about; null when it compares two files
    message: str


type DateCheckKind = Literal["end_before_start", "future", "no_month", "overlap", "gap"]


class ResumeDateCheck(BaseModel):
    """A job date on the newest resume worth a second look (CO-PARSE-04). Read by code from the
    dates as written; nothing is changed. Overlaps and gaps are often right, so they are notes."""

    kind: DateCheckKind
    lines: list[int]  # the resume lines of the job or jobs it is about, 1 = the first line
    message: str


class ResumeDateChecksOut(BaseModel):
    items: list[ResumeDateCheck] = Field(description="At most 20, in resume order then pairs")
    more: int = Field(description="Notes left out after the first 20")


class ResumeLine(BaseModel):
    n: int
    text: str


class ResumeLinesOut(BaseModel):
    lines: list[ResumeLine]


class EngagementText(BaseModel):
    value: str  # exactly as the resume writes it
    line: int  # the resume line it is copied from


EngagementTax = Literal["w2", "c2c", "1099"]
EngagementName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200), NoSensitive
]


class EngagementTaxType(BaseModel):
    value: EngagementTax
    line: int


class EngagementIn(BaseModel):
    """What the person confirms for one experience entry; null = they leave it out."""

    model_config = ConfigDict(extra="forbid")
    employer_of_record: EngagementName | None = None
    client: EngagementName | None = None
    vendor: EngagementName | None = None
    implementation_partner: EngagementName | None = None
    tax_type: EngagementTax | None = None
    environment_tools: Annotated[list[EngagementName], Field(max_length=50)] = []


class EngagementConfirmedOut(EngagementIn):
    version: int
    confirmed_at: datetime


class ResumeEngagementOut(BaseModel):
    """One experience entry's contractor fields, read by rules from its lines (CO-PARSE-02). A
    draft: the person confirms or fixes each value; null = the resume does not say it for sure.
    The employer of record is only read where the resume names one, never guessed from a vendor."""

    line: int  # the line that starts the entry
    employer_of_record: EngagementText | None
    client: EngagementText | None
    vendor: EngagementText | None
    implementation_partner: EngagementText | None
    tax_type: EngagementTaxType | None
    environment_tools: list[EngagementText]  # mentioned, not proven (CO-PARSE-05)
    # What the person confirmed for this entry; it wins over the draft above. null = not yet.
    confirmed: EngagementConfirmedOut | None = None


class ResumeEngagementsOut(BaseModel):
    # Entries that name a contractor field, and entries the person confirmed, by line.
    items: list[ResumeEngagementOut]


class BackgroundCheckValue(BaseModel):
    value: str  # exactly as the resume writes it, or as the person confirmed it
    line: int  # the resume line it is copied from; for a confirmed value, the entry's first line
    source: Literal["resume", "confirmed"]


class BackgroundCheckPeriod(BaseModel):
    """One job on the newest resume, as a background-check form asks for it. null = not recorded;
    who paid the person is never guessed from the client or the vendor."""

    line: int  # the line that starts the entry
    role: BackgroundCheckValue  # the job's lines without the dates, as written
    dates: BackgroundCheckValue | None
    employer_of_record: BackgroundCheckValue | None  # who paid the person; their HR verifies
    pay_type: BackgroundCheckValue | None  # w2, c2c or 1099
    client: BackgroundCheckValue | None
    vendor: BackgroundCheckValue | None
    # Kinds of the date notes (listResumeDateChecks) on this entry; the notes themselves live there.
    date_checks: list[DateCheckKind]


class BackgroundCheckWarning(BaseModel):
    kind: Literal["names_only_client"]  # the line names the client, but another company paid
    line: int
    message: str


class BackgroundCheckSheetOut(BaseModel):
    resume_id: UUID | None  # null: no resume yet, so the sheet is empty
    periods: list[BackgroundCheckPeriod]
    warnings: list[BackgroundCheckWarning]
    # True when the resume is longer than the lines read; older jobs below them are not listed.
    more_lines: bool = False


Phone = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, max_length=30, pattern=r"^\+?[0-9(][0-9 ().-]{5,28}[0-9]$"
    ),
]
Link = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]


class ContactDetails(BaseModel):
    """The person's own contact facts, for filling forms. Email is not here: it is the sign-in
    address. Links are checked in the service (public http(s), and the right site)."""

    model_config = ConfigDict(extra="forbid")
    first_name: Short | None = None
    last_name: Short | None = None
    phone: Phone | None = None
    # A phone number is stored only with the person's OK, sent in the same request.
    phone_consent: bool = False
    city: Short | None = None
    state: Short | None = None
    country: Short | None = None
    linkedin_url: Link | None = None
    github_url: Link | None = None
    website_url: Link | None = None
    years_experience: Annotated[int, Field(ge=0, le=60)] | None = None
    current_title: Short | None = None
    current_company: Short | None = None

    @field_validator("*", mode="before")
    @classmethod
    def blank_is_none(cls, value: object) -> object:
        """An emptied form box means "not set", not a 422."""
        return None if isinstance(value, str) and not value.strip() else value


class FillSnapshot(BaseModel):
    """What the browser extension may fill. Never work status, consents, legal answers, IDs,
    bank data or resume text. Unknown = null, never guessed."""

    first_name: str | None
    last_name: str | None
    full_name: str | None
    email: str | None
    phone: str | None
    city: str | None
    state: str | None
    country: str | None
    linkedin_url: str | None
    github_url: str | None
    website_url: str | None
    years_experience: int | None
    current_title: str | None
    current_company: str | None
    rate_expectation: RateFloor | None


AnswerKind = Literal["text", "yes_no", "number"]
AnswerValue = bool | int | float | Annotated[str, StringConstraints(strip_whitespace=True)]
FieldType = Literal["text", "textarea", "number", "date", "select", "radio", "checkbox", "multi"]
# Choice fields are filled only with one of their own options.
CHOICE_FIELDS = frozenset({"select", "radio", "checkbox", "multi"})


class AnswerIn(BaseModel):
    """The person's own answer. The key decides its kind: yes_no takes true/false, number a
    number from 0 to 60, text 1 to 2,000 characters. A legal or work-status answer (`legal` on
    AnswerOut) needs consent: true in the same request."""

    model_config = ConfigDict(extra="forbid")
    answer: AnswerValue
    question_text_example: Annotated[str, StringConstraints(max_length=500)] | None = None
    consent: bool = False
    # CO-PROF-10, for a learned answer (a q_ key): the company the person wrote it for, so a
    # reuse for another company carries a warning.
    company: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None


class AnswerOut(BaseModel):
    key: str
    kind: AnswerKind
    legal: bool  # work status, citizenship, age, clearance or EEO: only ever typed by the person
    answer: bool | int | float | str
    question_text_example: str | None
    source: Literal["user"]
    version: int
    updated_at: datetime


class AnswerListOut(BaseModel):
    items: list[AnswerOut]


class FormQuestion(BaseModel):
    """One question as the form shows it: untrusted text from the page."""

    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, StringConstraints(max_length=1000)]
    field_type: FieldType = "text"
    options: Annotated[
        list[Annotated[str, StringConstraints(max_length=300)]], Field(max_length=200)
    ] = []


class MatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    questions: Annotated[list[FormQuestion], Field(min_length=1, max_length=200)]
    job_id: UUID | None = Field(
        default=None,
        description='The job this form is for: "How did you hear" is then answered from its source',
    )


EeoSharePolicy = Literal["always_decline", "use_my_answers", "ask_me_each_time"]


class EeoPolicy(BaseModel):
    """CO-ANS-05: what forms get for voluntary EEO questions (gender, race, Hispanic, veteran,
    protected veteran, disability). always_decline (the default) picks the form's own "Decline to
    self-identify" option; use_my_answers uses the saved EEO answers; ask_me_each_time fills
    none."""

    model_config = ConfigDict(extra="forbid")
    share_policy: EeoSharePolicy = "always_decline"


class MatchItem(BaseModel):
    """One per question, in the same order. `value` is what to type, or the option to choose; it
    is null unless status is filled. reason (null when filled): unknown_question = no rule is
    sure what it asks; never_filled = the person always answers it (IDs, criminal history, pay
    history, certify and consent boxes, how you heard, worked here before); no_saved_answer;
    no_matching_option = no option is exactly the saved answer."""

    key: str | None
    status: Literal["filled", "needs_answer"]
    value: str | None
    legal: bool
    reason: (
        Literal["unknown_question", "never_filled", "no_saved_answer", "no_matching_option"] | None
    )
    # CO-ANS-09: a saved legal answer the person has not confirmed for 90 days (or since a new
    # work status); it is not used until they tap "still true" (confirmLegalCore).
    needs_reconfirm: bool = False
    # CO-ANS-06: why a "worked here before" answer was filled, or what to check; else null.
    proof: str | None = Field(
        default=None,
        description='"Worked here before" only: the confirmed resume entry behind a filled Yes, or'
        ' "Check: …" for work at the client through a vendor (the person chooses)',
    )
    # CO-ANS-05: for an EEO question, what the person's EEO policy did: declined (the form's own
    # decline option, when it has one), mine (their saved answer) or ask (they answer it).
    eeo: Literal["declined", "mine", "ask"] | None = None
    # CO-PROF-10: a filled learned answer that names the company it was written for, or a date
    # that has passed; the person reads it before submitting.
    warning: str | None = None


class LegalReconfirmOut(BaseModel):
    """The legal facts waiting for "still true", as plain questions; empty when all are fresh."""

    items: list[str]


class AnswerSuggestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: FormQuestion
    job_id: UUID | None = Field(
        default=None, description="The job this form is for: its company becomes {company}"
    )


class AnswerSuggestOut(BaseModel):
    """Where a typed answer would be saved if the person says yes to "Save this answer?". Nothing
    is saved here."""

    key: str | None = Field(
        description="The answer-bank key to save under; null for a legal question or one the"
        " person always answers (never learned from typing)"
    )
    normalised: str = Field(description="Lower case, no punctuation, the company as {company}")
    legal: bool


class MatchOut(BaseModel):
    items: list[MatchItem]
