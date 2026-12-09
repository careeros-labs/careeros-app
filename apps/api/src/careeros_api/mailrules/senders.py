"""Sender checks: signs that a mail may not come from who it says, each with a plain reason.

These are things to check, never a verdict. A free mail address alone is normal for staffing
vendors and is not flagged. Nothing here looks anything up on the network.

Gmail's own check of the sender (the Authentication-Results header) is trusted because Gmail
always puts its header on top when a mail arrives, and a receiving server removes incoming
headers that claim its own name (RFC 8601 section 5). If Gmail ever delivered a mail without
its own header, a forged lower "mx.google.com; dmarc=pass" would be trusted. That error points
the safe way: a forged pass only removes a flag, and the name, domain and look-alike checks
still run."""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from careeros_api.jobs.quality import _FOLD, FREE_MAIL
from careeros_api.mailrules.message import Message, address_of, visible_text

RULES_FILE = Path(__file__).resolve().parents[3] / "rules" / "mail_senders.json"
_RULES: dict[str, Any] = json.loads(RULES_FILE.read_text())
SHARED_DOMAINS = frozenset(_RULES["shared_domains"])
COMMON_WORD_NAMES = frozenset(_RULES["common_word_names"])
BIG_COMPANIES: dict[str, tuple[str, ...]] = {
    name: tuple(domains) for name, domains in _RULES["big_companies"].items()
}
ALERT_SITES = tuple(_RULES["alert_sites"])
HIRING_SYSTEMS = tuple(_RULES["hiring_systems"])
_SECOND_LEVEL = frozenset({"co", "com", "org", "net", "ac", "gov", "edu"})
_ADDRESS_IN_NAME = re.compile(r"[\w.+-]{1,64}@([\w-]{1,63}(?:\.[\w-]{1,63})+)")
_CLAIM = re.compile(
    r"\b(?:recruiter|recruiting|talent acquisition|hr|human resources|hiring manager|hiring team"
    r"|careers? team)\s+(?:at|from|with|for)\s+([A-Za-z][\w&-]{1,30})|\b(?:on behalf of"
    r"|representing)\s+([A-Za-z][\w&-]{1,30})",
    re.I,
)


@dataclass(frozen=True)
class SenderFlag:
    code: str
    reason: str
    quote: str  # the header or words that show it
    weak: bool = False  # only a note: it alone does not stop a reply draft


def sender_checks(message: Message) -> list[SenderFlag]:
    """Each sign that the sender may not be who it says. An empty list means none was seen."""
    name, address = address_of(message.sender)
    user, _, domain = address.partition("@")
    domain = domain.strip(".")
    if not user or "." not in domain:
        reason = "The sender's address cannot be read, so nobody can tell who sent this."
        return [SenderFlag("sender_unreadable", reason, message.sender[:160] or "(no sender)")]
    checks = (
        _other_address(name, domain),
        _lookalike(domain),
        _claim(name, domain, visible_text(message)[:20_000]),
        _brand_in_domain(domain),
        _reply_to(message.reply_to, domain),
        _authentication(message.auth_results, domain),
    )
    return [c for c in checks if c is not None]


def registrable(domain: str) -> str:
    """The part of a domain a company registers: "careers.juniper.example" -> "juniper.example"."""
    # shortcut: a short list of two-part endings (co.uk, com.au); use the Public Suffix List
    # when foreign domains matter.
    parts = domain.lower().strip(".").split(".")
    two_part = len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in _SECOND_LEVEL
    return ".".join(parts[-3:] if two_part else parts[-2:])


def _label(domain: str) -> str:
    return registrable(domain).split(".")[0]


def _within(domain: str, sites: tuple[str, ...]) -> bool:
    return any(domain == s or domain.endswith("." + s) for s in sites)


def is_alert_site(address: str) -> bool:
    return _within(address.rpartition("@")[2].lower(), ALERT_SITES)


def is_hiring_system(address: str) -> bool:
    return _within(address.rpartition("@")[2].lower(), HIRING_SYSTEMS)


_OFFICIAL = {brand: (f"{brand}.com", *others) for brand, others in BIG_COMPANIES.items()}
_KNOWN = (*ALERT_SITES, *HIRING_SYSTEMS, *(d for ds in _OFFICIAL.values() for d in ds))
# Names of job sites and hiring systems worth guarding; "hiring" (hiring.cafe) is an everyday
# word in staffing domains.
_SITE_NAMES = {_label(d) for d in (*ALERT_SITES, *HIRING_SYSTEMS)} - {"hiring"}


def _known(domain: str) -> bool:
    return _within(domain, _KNOWN)


def stops_draft(code: str, address: str) -> bool:
    """Whether a stored flag alone stops a reply draft, as the weak rule of sender_checks says,
    for mail kept only with its sender's address and the codes of its flags."""
    if code == "auth_missing":
        return False
    if code in ("dmarc_fail", "spf_dkim_fail"):
        return _known(address.rpartition("@")[2].strip(".").lower())
    return True


def _sends_for_others(domain: str) -> bool:
    """A job site or hiring system that sends mail for many employers."""
    return _label(domain) in SHARED_DOMAINS and domain not in FREE_MAIL and _known(domain)


def _owns(domain: str, brand: str) -> bool:
    return _within(domain, _OFFICIAL[brand])


def _other_address(name: str, domain: str) -> SenderFlag | None:
    m = _ADDRESS_IN_NAME.search(name)
    if not m or registrable(m[1]) == registrable(domain):
        return None
    return SenderFlag(
        "name_shows_other_address",
        f"The name shows the address {m[0]}, but the mail really comes from {domain}.",
        name[:160],
    )


_WORD = re.compile(r"[A-Za-z]{3,30}")
_CAMEL_PART = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+")


def _brand_word(text: str) -> str | None:
    """A big company named in text, also glued into a word ("MicrosoftCareers") or written with
    look-alike letters; an everyday-word name ("target") only with a capital."""
    for m in _WORD.finditer(text.translate(_FOLD)):
        words: list[str] = [m[0], *_CAMEL_PART.findall(m[0])]
        for word in words:
            brand = word.lower()
            if brand in BIG_COMPANIES and (brand not in COMMON_WORD_NAMES or word[0].isupper()):
                return brand
    return None


def _claim(name: str, domain: str, body: str) -> SenderFlag | None:
    """A big company's name in the sender name (or "recruiter at <company>" in a free-mail
    text) while the address is not that company's."""
    free = domain in FREE_MAIL
    if _sends_for_others(domain):
        return None
    brand, shown = _brand_word(name), name
    if brand is None and free:
        m = _CLAIM.search(body)
        brand, shown = (_brand_word(m[1] or m[2]), m[0]) if m else (None, "")
    if brand is None or _owns(domain, brand):
        return None
    company = brand.capitalize()
    if free:
        reason = f"Says it is from {company} but writes from a free mail address ({domain})."
        return SenderFlag("free_mail_claims_company", reason, shown[:160])
    reason = f"The name says {company}, but the address is at {domain}, not a {company} domain."
    return SenderFlag("name_domain_mismatch", reason, shown[:160])


def _brand_in_domain(domain: str) -> SenderFlag | None:
    label = _label(domain)
    if _known(domain):
        return None
    for brand in (*BIG_COMPANIES, *_SITE_NAMES):
        parts = label.split("-")
        inside = (brand in parts and parts != [brand]) or (len(brand) >= 6 and brand in label)
        if inside and label != brand:
            company = brand.capitalize()
            reason = f"The domain {domain} uses the name {company}, but it is not {company}'s."
            return SenderFlag("brand_in_domain", reason, domain)
    return None


_PROTECTED = frozenset(BIG_COMPANIES) | _SITE_NAMES
_DIGIT_LOOKS = str.maketrans("01i|35$", "olllees")


def _skeleton(text: str) -> str:
    """What a name looks like at a glance: rn reads as m, 0 as o, 1 and i as l."""
    return (
        text.translate(_FOLD).lower().replace("rn", "m").replace("vv", "w").translate(_DIGIT_LOOKS)
    )


_PROTECTED_LOOKS = {_skeleton(name): name for name in _PROTECTED}


def _lookalike(domain: str) -> SenderFlag | None:
    if _known(domain):
        return None
    shown = _unicode(_label(domain))
    for part in (shown, *shown.split("-")):
        if part in _PROTECTED:
            if part != shown:
                continue  # a name inside a longer domain: brand_in_domain says so
            reason = f"The domain {domain} uses the name {part} with an ending {part} does not use."
            return SenderFlag("lookalike_domain", reason, domain)
        looks = _skeleton(part)
        name = _PROTECTED_LOOKS.get(looks) or next(
            (n for s, n in _PROTECTED_LOOKS.items() if len(s) >= 5 and _one_edit(looks, s)), None
        )
        if name:
            reason = f"The domain {domain} looks like {name} but is a different address."
            return SenderFlag("lookalike_domain", reason, domain)
    return None


def _unicode(label: str) -> str:
    """An international domain written as xn--... shown in its own letters."""
    if not label.startswith("xn--"):
        return label
    try:
        return label.encode("ascii").decode("idna")
    except UnicodeError:
        return label


def _one_edit(a: str, b: str) -> bool:
    """True when a and b differ by one added, removed, changed or swapped letter."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    i = next((k for k, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
    swapped = len(a) == len(b) and a[i : i + 2] == b[i : i + 2][::-1] and a[i + 2 :] == b[i + 2 :]
    return a[i + 1 :] == b[i + 1 :] or a[i:] == b[i + 1 :] or a[i + 1 :] == b[i:] or swapped


def _reply_to(reply_to: str, domain: str) -> SenderFlag | None:
    reply = address_of(reply_to)[1]
    other = reply.rpartition("@")[2].strip(".")
    if not other or registrable(other) == registrable(domain):
        return None
    if _sends_for_others(domain) and other not in FREE_MAIL:
        return None  # a hiring system sends, the company's recruiter gets the answer
    reason = f"Answers would go to {other}, not to {domain} that sent the mail."
    return SenderFlag("reply_to_differs", reason, f"Reply-To: {reply}"[:160])


GMAIL = "mx.google.com"


def _authentication(headers: tuple[str, ...] | None, domain: str) -> SenderFlag | None:
    """What Gmail's own check of the sender (SPF, DKIM, DMARC) says about the From domain.
    A failed check is strong for a big company, a job site or a hiring system, which all sign
    their mail; for anyone else (a small vendor's mail setup is often incomplete, and forwarded
    mail fails too) it is a note."""
    if headers is None:
        return None
    results = _gmail_results(headers)
    if results is None:
        reason = "Gmail's check of who sent this mail is not in it, so the sender is not confirmed."
        return SenderFlag("auth_missing", reason, "(no Authentication-Results from Gmail)", True)
    company = registrable(domain)

    def ours(value: str) -> bool:
        found = value.strip('"').rpartition("@")[2].strip(".")
        return "." in found and registrable(found) == company

    def aligned_pass(method: str, result: str, props: dict[str, str]) -> bool:
        if method == "dkim":
            signer = props.get("header.d") or props.get("header.i", "")
        else:
            signer = props.get("smtp.mailfrom", "") if method == "spf" else ""
        return result == "pass" and ours(signer)

    dmarc = {o for m, o, p in results if m == "dmarc" and ours(p.get("header.from", domain))}
    aligned = "pass" in dmarc or any(aligned_pass(*r) for r in results)
    weak, quote = not _known(domain), f"Authentication-Results: {headers[0]}"[:160]
    if "fail" in dmarc:
        reason = f"Gmail says this mail failed the sender check {domain} set up for its own mail."
        return SenderFlag("dmarc_fail", reason, quote, weak)
    if not aligned:
        reason = f"Gmail could not confirm that {domain} really sent this mail."
        return SenderFlag("spf_dkim_fail", reason, quote, weak)
    return None


def _gmail_results(headers: tuple[str, ...]) -> list[tuple[str, str, dict[str, str]]] | None:
    """Each (method, result, properties) of the topmost Authentication-Results header that
    Gmail (authserv-id mx.google.com) wrote; None when there is no such header.

    Gmail adds its header on top when the mail arrives. Headers further down were written
    before that, by the sender's own servers or by anyone, and may be forged, even one that
    names mx.google.com; so only the topmost mx.google.com header counts."""
    for header in headers:
        authserv, *parts = _uncommented(header).lower().split(";")
        if authserv.split()[:1] != [GMAIL]:
            continue
        results = []
        for part in parts:
            words = part.split()
            method, equals, result = (words or [""])[0].partition("=")
            if equals and method and result:
                props = dict(w.partition("=")[::2] for w in words[1:])
                results.append((method.partition("/")[0], result, props))
        return results
    return None


def _uncommented(text: str) -> str:
    """The header without its (comments), which can nest and hold ";"; a quoted string keeps
    its brackets. An unclosed comment runs to the end. One pass: linear on hostile text."""
    out: list[str] = []
    depth, quoted, escaped = 0, False, False
    for ch in text:
        if escaped:
            escaped = False
        elif ch == "\\":
            escaped = True
        elif quoted:
            quoted = ch != '"'
        elif ch == "(":
            depth += 1
            continue
        elif ch == ")" and depth:
            depth -= 1
            continue
        elif depth == 0:
            quoted = ch == '"'
        if depth == 0:
            out.append(ch)
    return "".join(out)
