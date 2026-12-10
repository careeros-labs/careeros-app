"""A second labelled set (unseen_mail.json), written without reading the mail rules, so the
first set's scores can be checked. A report only: its misses were later fixed in the rules, so it
no longer proves anything; the gate reads a third set (tests/mailrules/test_accuracy.py)."""

import json
from collections import Counter
from typing import get_args

from careeros_api.mail import signals
from tests.mailrules.accuracy import UNSEEN, UNSEEN_FILE, measure


def test_co_mail_15_the_unseen_set_has_200_mails_with_20_of_each_category() -> None:
    counts = Counter(case["want"] for case in UNSEEN)
    assert len(UNSEEN) >= 200
    assert set(counts) == set(get_args(signals.MailCategory))
    assert min(counts.values()) >= 20, counts
    assert len({case["name"] for case in UNSEEN}) == len(UNSEEN)


def test_co_mail_15_the_unseen_results_file_matches_the_unseen_set() -> None:
    written = json.loads(UNSEEN_FILE.read_text())
    assert written == measure(UNSEEN), "out of date: run `make mail-accuracy-unseen`"
