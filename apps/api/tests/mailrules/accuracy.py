"""How well the mail rules sort the labelled set of made-up mail (labelled_mail.json), per
category. `make mail-accuracy` writes the result to rules/mail_accuracy.json, the file that
decides which categories may move an application on their own.

The category measured is the one CareerOS acts on by itself: a mailing (it offers an unsubscribe)
keeps its category for suggestions but never moves a stage, so here it counts as unknown.
Per category: "mails" carry that label, "caught" of them got it, "called" is how many mails got
it (right or wrong), and "unsure" of them came out as unknown. Precision = caught / called."""

import json
from collections import Counter
from pathlib import Path
from typing import Any, get_args

from careeros_api.mail import signals
from tests.mailrules.cases import message

LABELLED: list[dict[str, Any]] = json.loads(
    (Path(__file__).parent / "labelled_mail.json").read_text()
)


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
            c: {"mails": mails[c], "caught": caught[c], "called": called[c], "unsure": unsure[c]}
            for c in get_args(signals.MailCategory)
        },
    }


if __name__ == "__main__":
    signals.ACCURACY_FILE.write_text(json.dumps(measure(), indent=1) + "\n")
