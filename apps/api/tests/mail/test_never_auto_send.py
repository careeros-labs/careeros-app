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


def _send_callers() -> dict[Path, ast.Module]:
    """Every module that calls mail.drafts.send (by any alias, or a from-import of send)."""
    out: dict[Path, ast.Module] = {}
    for path in SRC.rglob("*.py"):
        if path == SRC / "mail" / "drafts.py":
            continue
        tree = ast.parse(path.read_text())
        aliases = {"careeros_api.mail.drafts"}
        direct = False
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "careeros_api.mail":
                aliases |= {a.asname or a.name for a in node.names if a.name == "drafts"}
            if isinstance(node, ast.ImportFrom) and node.module == "careeros_api.mail.drafts":
                direct |= any(a.name == "send" for a in node.names)
            if isinstance(node, ast.Import):
                aliases |= {a.asname or a.name for a in node.names if a.name.endswith("drafts")}
        calls = any(
            isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr == "send"
            and ast.unparse(n.func.value) in aliases
            for n in ast.walk(tree)
        )
        if calls or direct:
            out[path] = tree
    return out


def test_co_mail_06_the_auto_path_never_answers_an_offer_or_a_paper_request() -> None:
    """Found by what it does, not by its name: any module that calls the send function outside a
    request handler is an automatic sender, and must answer only allowed mail through the gate."""
    assert not AUTO_MAY_ANSWER & NEVER_AUTO
    assert set(get_args(mailrules.Category)) >= AUTO_MAY_ANSWER  # the rules' own category names
    for path, tree in _send_callers().items():
        if path.name.endswith("router.py"):
            continue  # a person's own click (a request) may send what they read
        names = {
            t.id: node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Assign)
            for t in node.targets
            if isinstance(t, ast.Name)
        }
        assert "ANSWERED" in names, f"{path.name} sends on its own but states no ANSWERED"
        answered = set(ast.literal_eval(names["ANSWERED"].args[0]))  # type: ignore[attr-defined]
        assert answered <= AUTO_MAY_ANSWER, (path.name, answered)
        calls = {ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
        assert calls & {"inbox.draft_refusal", "draft_refusal"}, f"{path.name} skips the gate"


def test_co_mail_06_automatic_texts_state_no_rate_status_or_paper() -> None:
    replies = importlib.import_module("careeros_api.mail.replies")
    texts = getattr(replies, "_SIMPLE", {})
    for kind, text in texts.items():
        assert not STATES_A_FACT.search(text), (kind, text)
