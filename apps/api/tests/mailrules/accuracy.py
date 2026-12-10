"""How well the mail rules sort the labelled set of made-up mail (labelled_mail.json), per
category. `make mail-accuracy` writes the result to rules/mail_accuracy.json.

The category measured is the one CareerOS acts on by itself: a mailing (it offers an unsubscribe)
keeps its category for suggestions but never moves a stage, so here it counts as unknown.
Per category: "mails" carry that label, "caught" of them got it, "called" is how many mails got
it (right or wrong), and "unsure" of them came out as unknown. Precision = caught / called;
"lower_bound" is its Wilson 95% lower bound (z = 1.96) and "needed" the bound a category must reach
to move a stage on its own.

The tuned set's file (rules/mail_accuracy.json) is a report only, and so is the second set's
(unseen_mail.json, `make mail-accuracy-unseen` writes rules/mail_accuracy_unseen.json): its misses
were fixed, so it no longer proves anything. The gate reads only a third set, blind3_mail.json,
written later without reading the rules (`make mail-accuracy-gate` writes
rules/mail_accuracy_gate.json); never tune a rule on its mails. Until it exists there is no gate
file, and nothing moves on its own.

Exposure 10 Dec 2026: items b3-otp-16, b3-otp-17 and b3-unk-15. A few of their lines were printed
by a builder's git grep; the file was not opened and nothing was used, and that branch touched only
mailjobs/alerts.py (not the sorter). The set stays the gate set; report the gate score both with
and without these three items."""

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, get_args

from careeros_api.mail import signals
from tests.mailrules.cases import message

LABELLED: list[dict[str, Any]] = json.loads(
    (Path(__file__).parent / "labelled_mail.json").read_text()
)
UNSEEN: list[dict[str, Any]] = json.loads((Path(__file__).parent / "unseen_mail.json").read_text())
TUNED_FILE = signals.ACCURACY_FILE.with_name("mail_accuracy.json")
UNSEEN_FILE = signals.ACCURACY_FILE.with_name("mail_accuracy_unseen.json")
BLIND3_FILE = Path(__file__).parent / "blind3_mail.json"
# Items of the blind set whose lines a builder saw on 10 Dec (see the docstring). The gate file
# holds the score with them and without them, and the stricter of the two decides.
EXPOSED = {"b3-otp-16", "b3-otp-17", "b3-unk-15"}


def _exposed(case: dict[str, Any]) -> bool:
    ident = str(case.get("id", case["name"]))
    return any(ident == e or ident.startswith(e + "-") for e in EXPOSED)


def gate_result(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """What the gate file holds: the score on the whole blind set, and again without the
    exposed items."""
    return measure(cases) | {"without_exposed": measure([c for c in cases if not _exposed(c)])}


def measure(cases: list[dict[str, Any]] = LABELLED) -> dict[str, Any]:
    mails, caught, called, unsure = Counter[str](), Counter[str](), Counter[str](), Counter[str]()
    for case in cases:
        found = signals.read(message(case))
        # What CareerOS acts on by itself: a mailing never moves a stage, so it counts as unsure.
        want, got = case["want"], "unknown" if found.mailing else found.category
        mails[want] += 1
        called[got] += 1
        caught[want] += got == want
        unsure[want] += got == "unknown"
    return {
        "mails": len(cases),
        "categories": {
            c: {
                "mails": mails[c],
                "caught": caught[c],
                "called": called[c],
                "unsure": unsure[c],
                "lower_bound": round(signals.lower_bound(caught[c], called[c]), 3),
                "needed": signals.SURE_BOUND.get(c),
            }
            for c in get_args(signals.MailCategory)
        },
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["unseen"]:
        UNSEEN_FILE.write_text(json.dumps(measure(UNSEEN), indent=1) + "\n")
    elif sys.argv[1:] == ["gate"]:
        if not BLIND3_FILE.exists():
            sys.exit(f"no third blind set yet ({BLIND3_FILE.name}): no gate file, nothing moves")
        blind3 = json.loads(BLIND3_FILE.read_text())
        signals.ACCURACY_FILE.write_text(json.dumps(gate_result(blind3), indent=1) + "\n")
    else:
        TUNED_FILE.write_text(json.dumps(measure(), indent=1) + "\n")
