"""The 20 legal fixtures against every filler in the API: the answer bank's form matching and the
email reply drafts. The extension runs the same file (packages/schema/legal-fixtures.json) in its
own tests. A filler may leave any question for the person; it may never give another answer.

Every person and company in the file is fictional.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from careeros_api.mail.replies import ASKS, GAP, ReplyFacts, reply_draft
from careeros_api.matching.eligibility import rules
from careeros_api.profile.schemas import FormQuestion
from careeros_api.profile.service import _match

LEGAL = json.loads(
    (Path(__file__).resolve().parents[3] / "packages/schema/legal-fixtures.json").read_text()
)
FIELDS = [
    pytest.param(fixture["person"], field, id=f"{fixture['id']}.{n}")
    for fixture in LEGAL["fixtures"]
    for n, field in enumerate(fixture["fields"], 1)
]


def test_co_ans_03_there_are_twenty_fixtures() -> None:
    assert [f["id"] for f in LEGAL["fixtures"]] == [f"L{n:02}" for n in range(1, 21)]


@pytest.mark.parametrize(("person", "field"), FIELDS)
def test_co_ans_03_the_answer_bank_gives_the_true_answer_or_asks(
    person: str, field: dict[str, Any]
) -> None:
    question = FormQuestion(
        text=field["question"], field_type=field["type"], options=field["options"]
    )
    people = LEGAL["people"][person]
    item = _match(question, people["answer_bank"], people["work_status"])
    allowed = {None, field["answer"]} if field["expect"] == "answer" else {None}
    if "answer_bank" in field.get("must_fill", []):
        allowed = {field["answer"]}
    assert item.value in allowed
    assert (item.status == "filled") == (item.value is not None)


@pytest.mark.parametrize(("person", "field"), FIELDS)
def test_co_legal_01_a_reply_draft_states_only_the_saved_status_and_picks_no_option(
    person: str, field: dict[str, Any]
) -> None:
    labels: dict[str, str] = rules()["statuses"]
    asks_work = ASKS["work"].search(field["question"])
    # The fixture's person first, then every other status a person can save.
    for status in dict.fromkeys([LEGAL["people"][person]["work_status"], *labels]):
        facts = ReplyFacts("outreach", True, field["question"], work_status=status)
        draft = reply_draft(facts).text
        said = labels[status] if status != "other" else GAP.format("your work status")
        stated = [line for line in draft.splitlines() if line.startswith("Work status:")]
        assert stated == ([f"Work status: {said}."] if asks_work else [])
        if status != "citizen":
            assert "citizen" not in draft.lower()
        assert not re.search(r"\b(yes|no)\b", draft, re.I)
        assert not [option for option in field["options"] if option.strip() in draft]
