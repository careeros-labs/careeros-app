"""CO-MAIL-06: CareerOS never sends mail about offers, pay talks, legal or work status, or ID, tax
and bank papers on its own. Today nothing on main sends mail at all; these tests hold that, and
they check the automatic simple replies (PR #120: mail/outbox.py) the moment that code lands:

- only one module may call Gmail's send (mail/drafts.py), and only one may ask for its scope
  (mail/gmail.py);
- the automatic path answers only recruiter and vendor mail (outbox.ANSWERED), never an offer,
  a rejection, an assessment, a one-time code or anything else;
- it asks the same gate as a draft first (inbox.draft_refusal → mailrules.may_draft), which
  refuses any mail that names an ID, tax or bank paper;
- its fixed texts state no rate, work status or paper.
"""

import ast
import importlib
import importlib.util
import re
from pathlib import Path
from typing import get_args

from careeros_api import mailrules
from careeros_api.mail import signals

SRC = Path(signals.__file__).resolve().parents[1]
# The most the automatic path may ever answer; an offer or a pay talk is never in it.
AUTO_MAY_ANSWER = frozenset({"recruiter_outreach", "vendor_requirement"})
NEVER_AUTO = frozenset({"offer", "rejection", "assessment", "otp", "interview", "info_request"})
SEND_CALLS = re.compile(r"/messages/send|/drafts/send")
SEND_SCOPE = "auth/gmail.send"
STATES_A_FACT = re.compile(
    r"\$\s*\d|\b\d+\s*(?:/hr|an hour|per hour|k\b)|authori[sz]ed|\bvisa\b|citizen|green card"
    r"|sponsor|\bssn\b|passport|\bi-9\b|\bw-?9\b|bank",
    re.IGNORECASE,
)


def test_co_mail_06_only_one_module_may_send_mail() -> None:
    senders = [
        str(p.relative_to(SRC)) for p in SRC.rglob("*.py") if SEND_CALLS.search(p.read_text())
    ]
    scopes = [str(p.relative_to(SRC)) for p in SRC.rglob("*.py") if SEND_SCOPE in p.read_text()]
    assert set(senders) <= {"mail/drafts.py"}, senders
    assert set(scopes) <= {"mail/gmail.py"}, scopes


def test_co_mail_06_the_auto_path_never_answers_an_offer_or_a_paper_request() -> None:
    assert not AUTO_MAY_ANSWER & NEVER_AUTO
    assert set(get_args(mailrules.Category)) >= AUTO_MAY_ANSWER  # the rules' own category names
    if importlib.util.find_spec("careeros_api.mail.outbox") is None:
        return  # no automatic sending on main yet: the allow-list above is what it must meet
    outbox = importlib.import_module("careeros_api.mail.outbox")
    assert set(outbox.ANSWERED) <= AUTO_MAY_ANSWER, outbox.ANSWERED
    calls = {
        ast.unparse(node.func)
        for node in ast.walk(ast.parse(Path(outbox.__file__ or "").read_text()))
        if isinstance(node, ast.Call)
    }
    assert "inbox.draft_refusal" in calls  # the document and sender gate of every draft


def test_co_mail_06_automatic_texts_state_no_rate_status_or_paper() -> None:
    replies = importlib.import_module("careeros_api.mail.replies")
    texts = getattr(replies, "_SIMPLE", {})
    for kind, text in texts.items():
        assert not STATES_A_FACT.search(text), (kind, text)
