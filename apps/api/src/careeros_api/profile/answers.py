"""The answer bank's rules: which saved answer a form question asks for, and which option fits it.

Pure code, no AI and no guessing. A question gets a key only when the rules are sure; legal and
work-status questions get one only on an exact wording, and a question that mixes two of them, names
another country or ties the answer to one employer gets none. Question text is untrusted data from a
web page: it is only matched against these patterns, never followed.

Rules adapted from the old CareerOS answer library (`autoapply/engine.py`: classify, RULES,
SENSITIVE, YEARS_WORDS), made stricter for legal questions.
"""

import hashlib
import re
from typing import Literal

Kind = Literal["text", "yes_no", "number"]

# key -> (kind, legal). Legal answers are stored only when the person types them, with their OK.
KEYS: dict[str, tuple[Kind, bool]] = {
    "authorized_to_work": ("yes_no", True),  # in the United States
    "sponsorship": ("yes_no", True),  # now or in the future, asked as one question
    "sponsorship_now": ("yes_no", True),
    "sponsorship_future": ("yes_no", True),
    "us_citizen": ("yes_no", True),
    "over_18": ("yes_no", True),
    "security_clearance": ("text", True),
    "eeo_gender": ("text", True),
    "eeo_race": ("text", True),
    "eeo_hispanic": ("text", True),
    "eeo_veteran": ("text", True),
    "eeo_protected_veteran": ("text", True),
    "eeo_disability": ("text", True),
    "notice_period": ("text", False),
    "start_date": ("text", False),
    "relocate": ("yes_no", False),
    "salary_expectation": ("text", False),
    "desired_rate": ("text", False),
}
YEARS_PREFIX = "years_with_"
# The total comes from the contact details (contact.years_experience), not from here.
YEARS_TOTAL = "years_experience"
# Questions the classifier knows but that are never filled from a saved answer: the person answers
# each time. key -> legal.
NEVER: dict[str, bool] = {
    "private_id": True,  # SSN, birth date, passport, bank: never stored
    "criminal_history": True,
    "salary_history": True,  # many US states ban the question
    "legal_statement": True,  # certify, consent, background check, AI attestation, sanctions
    "worked_here_before": True,  # depends on the company: employers and clients
    "how_heard": False,  # must be this job's real source
}

# "US" alone is also the pronoun ("work for us"), so only "the US" and "US citizen" count.
_US = re.compile(r"\b(united states|u s( a)?|usa|america|the us|us citizen)\b")
# A legal answer is saved for the United States; a question about any other place gets no key.
_ELSEWHERE = re.compile(
    r"\b(canada|mexico|united kingdom|uk|britain|england|scotland|ireland|europe|european union"
    r"|eu|germany|france|netherlands|spain|portugal|italy|poland|switzerland|sweden|norway"
    r"|denmark|india|singapore|australia|new zealand|japan|china|hong kong|taiwan|korea|israel"
    r"|brazil|argentina|colombia|chile|philippines|uae|emirates|south africa|nigeria"
    r"|the country|country where|countries|where (the|this) (job|role|position)|locations? you)\b"
)
_EMPLOYER_TIED = re.compile(
    r"\bfor (our|this|the) (company|organi[sz]ation|employer)\b|\bfor us\b|\bany employer\b"
    r"|\bcurrent employer\b|\bwithout (visa |employer |company )?sponsorship\b"
)
_AUTH = re.compile(
    r"\bauthori[sz]ed to work\b|\b(eligible|entitled|permitted) to work\b|\bright to work\b"
    r"|\bwork authori[sz]ation\b"
)
_ASKS_AUTH = re.compile(r"\bare you (legally |currently )*(authori[sz]ed|eligible|entitled)\b")

# Negations and statement frames, in cleaned form ("isn't" becomes "isn t").
_NEGATED = re.compile(
    r"\b(not|no longer|never|neither|nor|unable|cannot|without|non|under|lacks?|\w+n t"
    r"|is it true that|i am|i have|i do|i confirm)\b"
)
# (key, pattern), first match wins. Order matters: never-filled questions first, then legal ones.
_NEVER_RULES = (
    (
        "private_id",
        r"social security|\bssn\b|date of birth|birth ?date|birthday|\bdob\b|passport"
        r"|driv\w* licen[cs]e|licen[cs]e number|\bbank\b|routing|account number|tax ?id"
        r"|taxpayer|\b(itin|ein|tin)\b|alien (registration )?number|uscis|\bi 94\b|\bid number"
        r"|national insurance|marital|religio|sexual orientation|transgender"
        # Identity and other questions an employer should not ask: never stored or learned.
        r"|lgbt|lesbian|\bgay\b|bisexual|queer|gender identity|pronoun|pregnan"
        r"|how old are you|\byour age\b|year of birth|national origin|nationality"
        r"|(country|place) of (birth|origin)",
    ),
    ("criminal_history", r"criminal|convict|felon|misdemeanou?r|arrest"),
    (
        "salary_history",
        r"salary history|\b(current|previous|prior|past|last|present) (annual |base |hourly )?"
        r"(salary|compensation|pay|ctc|rate)\b",
    ),
    (
        "legal_statement",
        r"\bcertify\b|\backnowledg|\bi agree\b|\bconsent\b|background check|drug (test|screen)"
        r"|privacy (policy|notice)|\battest|\bai (usage|use|policy)\b|arbitration|non compete"
        r"|non solicit|government official|\brelatives?\b|family members?|cuba|iran|north korea"
        r"|syria|crimea|sanction|export control",
    ),
    (
        "how_heard",
        r"how did you (hear|find|learn|come across)|where did you (hear|find|see)"
        r"|who referred you",
    ),
    (
        "worked_here_before",
        r"\b(have|did) you( ever)?( previously)?( been)? (worked|employed) (for|at|by)\b"
        r"|former (employee|contractor|intern)|worked here before",
    ),
)
_EEO_RULES = (
    ("eeo_protected_veteran", r"protected veteran"),
    ("eeo_veteran", r"veteran|military service|armed forces"),
    ("eeo_disability", r"disabilit|disabled"),
    ("eeo_hispanic", r"hispanic|latin[oax]"),
    ("eeo_race", r"\brace\b|ethnic"),
    ("eeo_gender", r"gender|\bsex\b"),
)
_PLAIN_RULES = (
    ("notice_period", r"\bnotice\b"),
    (
        "start_date",
        r"start date|when can you start|available to start|earliest (possible )?start"
        r"|availability date|when (are|would) you (be )?available",
    ),
    (
        "desired_rate",
        r"\b(hourly|bill|billing|pay|desired|expected|target) rate\b|rate expectation"
        r"|\brate\b.*\b(hour|hr|c2c|w2|1099)\b",
    ),
    ("salary_expectation", r"salary|compensation|pay expectation|(expected|desired) pay"),
)
# Words a plain "how many years of <skill>" question may hold besides the skill. Anything else
# ("and Rust", "in production") makes it a different question.
_YEARS_WORDS = frozenset(
    {
        "how", "many", "years", "year", "of", "experience", "do", "you", "have", "with", "in",
        "using", "total", "your", "what", "is", "the", "number", "professional", "used", "use",
        "worked", "working", "hands", "on", "much", "a", "an", "as", "are", "been", "has",
    }
)  # fmt: skip
# (key, pattern, unless): the key, unless the question also matches `unless` (then no key).
_GUARDED = (
    ("over_18", r"\b18\b.*\b(age|old|older)\b|\b(over|least) 18\b", None),
    # "Could you obtain one?" is another question than "Do you hold one?".
    ("security_clearance", r"clearance", r"\b(obtain|eligible|willing|able)\b"),
    # "Will you need relocation help?" is not "Are you willing to relocate?".
    ("relocate", r"relocat", r"assist|package|support|reimburs|plan|where|which"),
)


def classify(question: str) -> str | None:
    """The key a form question asks for, or None when the rules are not sure."""
    text = _clean(question)
    if not text:
        return None
    for key, pattern in _NEVER_RULES:
        if re.search(pattern, text):
            return key
    topic, found = _legal_or_yes_no(text)
    if topic:
        # A saved yes/no would answer the opposite of a negated or statement-style question.
        return None if _NEGATED.search(text) else found
    for key, pattern in _PLAIN_RULES:
        if re.search(pattern, text):
            return key
    if re.search(r"\byears?\b", text):
        return _years(text)
    return None


def _legal_or_yes_no(text: str) -> tuple[bool, str | None]:
    """(whether the question is on a legal or yes/no topic, its key or None when unsure)."""
    for key, pattern in _EEO_RULES:
        if re.search(pattern, text):
            return True, key
    for key, pattern, unless in _GUARDED:
        if re.search(pattern, text):
            return True, None if unless and re.search(unless, text) else key
    if "sponsor" in text or "citizen" in text or _AUTH.search(text):
        return True, _work_status(text)
    return False, None


def _work_status(text: str) -> str | None:
    if _ELSEWHERE.search(text):
        return None
    citizen = "citizen" in text
    if "sponsor" in text:
        if citizen or _ASKS_AUTH.search(text) or _EMPLOYER_TIED.search(text):
            return None  # a merged question: needs the person
        if re.search(r"type of|kind of|please (list|describe|specify|explain)|if (yes|you)", text):
            return None  # a free-text follow-up
        now = re.search(r"\b(now|currently|at this time|today)\b", text)
        future = re.search(r"\b(future|later|at any (point|time)|eventually)\b", text)
        if now and future:
            return "sponsorship"
        if future:
            return "sponsorship_future"
        if now or re.search(r"\b(do|does) you (require|need)\b", text):
            return "sponsorship_now"
        return None
    if not _US.search(text) or _EMPLOYER_TIED.search(text):
        return None
    if citizen:
        merged = _AUTH.search(text) or re.search(r"resident|green card|lawful|national", text)
        return None if merged else "us_citizen"
    return "authorized_to_work"


def _years(text: str) -> str | None:
    rest = [word for word in text.split() if word not in _YEARS_WORDS]
    if not rest:
        return YEARS_TOTAL
    if len(rest) > 3 or any(w in ("and", "or") or any(c.isdigit() for c in w) for w in rest):
        return None
    return YEARS_PREFIX + skill_slug(" ".join(rest))


def skill_slug(skill: str) -> str:
    """ "C++" -> "c_plus_plus", "C#" -> "c_sharp", "Node.js" -> "node_js"."""
    spelled = skill.casefold().replace("+", " plus ").replace("#", " sharp ")
    return "_".join(re.sub(r"[^a-z0-9]+", " ", spelled).split())


# CO-PROF-10: an answer the person chose to save for a question the rules do not know, reused only
# on the exact same normalised question.
LEARNED_PREFIX = "q_"
_LEARNED = re.compile(r"q_[0-9a-f]{16}")
# Words of a legal or self-ID question the rules may not classify; such a question is never
# learned (H2): the person answers it each time, or saves it in the answer bank as a legal answer.
_LEGAL_TOPIC = re.compile(
    r"\b(visa|immigra\w*|citizen\w*|sponsor\w*|authori[sz]\w*|green card|h ?1 ?b|opt|ead"
    r"|clearance|criminal|convict\w*|felon\w*|disab\w*|veteran\w*|gender|race|ethnic\w*"
    r"|hispanic|sex|birth|ssn|social security|eligib\w*|legal\w*|lawful\w*|permanent resident"
    r"|work permit|right to work|petition\w*|on your behalf|crimes?|charged|arrest\w*"
    r"|misdemean\w*|background check\w*|pronoun\w*|age|drug\w*|salary history)\b"
)


def normalise(question: str, company: str | None = None) -> str:
    """Lower case, no punctuation, the form's company as {company} (CO-PROF-10)."""
    text = _clean(question)
    name = _clean(company or "")
    return re.sub(rf"\b{re.escape(name)}\b", "{company}", text) if name else text


def learned_key(normalised: str) -> str:
    return LEARNED_PREFIX + hashlib.sha256(normalised.encode()).hexdigest()[:16]


def suggest(question: str, company: str | None = None) -> tuple[str | None, str, bool]:
    """(the key to save a typed answer under, or None; the normalised question; legal). Never
    a key for a legal question or one the person always answers."""
    normalised = normalise(question, company)
    # The rules read the question with the company as {company}: "Example Bank" is a name here,
    # not a bank account question.
    key = classify(normalised)
    legal = is_legal(key) or (key is None and _LEGAL_TOPIC.search(normalised) is not None)
    if legal or key in NEVER:
        return None, normalised, legal
    return key or learned_key(normalised), normalised, False


def is_legal_question(question: str, company: str | None = None) -> bool:
    """CO-TLR-08 (H2): a legal, work-status or self-ID question, which no AI and no evidence
    search may answer; a question the rules cannot read but that names such a topic counts."""
    normalised = normalise(question, company)
    return is_legal(classify(normalised)) or _LEGAL_TOPIC.search(normalised) is not None


def learnable(question: str, company: str | None = None) -> bool:
    """A question the rules do not know and that is not legal: a learned answer may fill it."""
    normalised = normalise(question, company)
    return classify(normalised) is None and _LEGAL_TOPIC.search(normalised) is None


def key_info(key: str) -> tuple[Kind, bool] | None:
    """(kind, legal) of a key the person may save, or None."""
    if key in KEYS:
        return KEYS[key]
    if _LEARNED.fullmatch(key):
        return ("text", False)
    if key.startswith(YEARS_PREFIX) and re.fullmatch(r"[a-z0-9]+(_[a-z0-9]+)*", key[11:] or "-"):
        return ("number", False) if len(key) <= 56 else None
    return None


def is_legal(key: str | None) -> bool:
    if key is None:
        return False
    if key in NEVER:
        return NEVER[key]
    info = key_info(key)
    return bool(info and info[1])


def as_text(answer: str | bool | float) -> str:
    """How a saved answer is typed into a form."""
    if isinstance(answer, bool):
        return "Yes" if answer else "No"
    if isinstance(answer, float) and answer.is_integer():
        return str(int(answer))
    return str(answer)


def pick(answer: str | bool | float, options: list[str]) -> str | None:
    """The one option equal to the answer after cleaning (case, spaces, punctuation), or None.
    Never a close match, never the first option."""
    wanted = _clean(as_text(answer))
    found = [option for option in options if _clean(option) == wanted]
    return found[0] if len(found) == 1 else None


def _clean(text: str) -> str:
    """Lower case, + and # kept (C++, C#), any other run of punctuation or space one space."""
    return " ".join(re.sub(r"[^a-z0-9+#]+", " ", text.casefold()).split())


_DECLINE = re.compile(
    r"decline|don.?t wish|do not wish|prefer not|not to (say|answer|disclose)|choose not"
    r"|do(?:n.?t| not) want to (?:answer|say|disclose)",  # CC-305: "I do not want to answer"
    re.I,
)


def decline_option(options: list[str]) -> str | None:
    """The form's own "Decline To Self Identify" or "I don't wish to answer" option, if any."""
    return next((option for option in options if _DECLINE.search(option)), None)
