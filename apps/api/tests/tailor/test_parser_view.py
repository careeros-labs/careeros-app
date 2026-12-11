"""CO-ATS-03 "What an ATS reads": our own exported Word file, read back by our own parser, with the
fields and order that survived. A file that cannot be read gets no score. Never "passes the ATS".
Every person here is fictional."""

from typing import Any

import pytest

from careeros_api.tailor.parser_view import SIZE_LIMIT, read_back
from careeros_api.tailor.schemas import DocumentLine, DocumentOut
from careeros_api.tailor.versions import as_docx, export_file
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.tailor.test_tailoring import KEY
from tests.tailor.test_versions import Pools, draft, job

pytestmark = pytest.mark.anyio

LINES = [
    "Ravi Kumar",
    "ravi@example.com | +1 555 0100 | https://www.linkedin.com/in/ravi-example",
    "Experience",
    "Data Engineer, Example Bank, 2021 - 2024",
    "- Built nightly Airflow pipelines",
    "Skills",
    "Python, SQL",
]


def test_co_ats_03_our_own_file_reads_back_whole_and_in_order() -> None:
    view = read_back(LINES, as_docx(LINES))
    assert view.readable is True
    assert (view.parse_score, view.label) == (100, "Good")
    assert view.lines == LINES
    assert view.fields.model_dump() == {
        "name": "Ravi Kumar",
        "email": "ravi@example.com",
        "phone": "+1 555 0100",
        "links": ["https://www.linkedin.com/in/ravi-example"],
        "sections": ["Experience", "Skills"],
        "dates": 2,
    }
    assert (view.columns, view.unreadable_lines) == (1, 0)
    assert view.size_bytes < SIZE_LIMIT
    assert view.over_size_limit is False


async def test_co_ats_03_the_plain_lines_drop_control_characters_like_the_file() -> None:
    # Stored before uploads dropped control characters; the file drops them, so the list must too.
    lines = [DocumentLine.model_construct(text=t) for t in ["Ravi Kumar\x07", *LINES[1:]]]
    document = DocumentOut.model_construct(lines=lines)
    texts, exported = await export_file(None, None, None, document, "plain")  # type: ignore[arg-type]
    assert texts == LINES
    assert read_back(texts, exported).unreadable_lines == 0


def test_co_ats_03_lost_lines_lower_the_score_and_are_counted() -> None:
    lost = [line for line in LINES if "Example Bank" not in line and "@" not in line]
    view = read_back(LINES, as_docx(lost))
    assert view.unreadable_lines == 2
    assert view.fields.email is None
    assert view.parse_score is not None
    assert view.parse_score < 100


def test_co_ats_03_a_file_that_cannot_be_read_gets_no_score() -> None:
    view = read_back(LINES, b"not a word file" * 200_000)  # about 3 MB of noise
    assert (view.readable, view.parse_score, view.lines) == (False, None, [])
    assert view.label == "Could not read this file, so there is no score"
    assert view.over_size_limit is True


async def test_co_ats_03_parser_view_of_my_tailored_draft(pools: Pools, world: World) -> None:
    with signed_in_client("ravi@example.com", **KEY) as client:
        document = await draft(client, pools, await job(client, pools, "Example Health"))
        url = f"/api/v1/documents/{document['id']}/parser-view"
        mine = client.get(url)
        consultant = client.get(url, params={"layout": "consultant"})
    with signed_in_client("meera@example.com", **KEY) as other:
        theirs = other.get(url)
    assert mine.status_code == 200, mine.text
    body: dict[str, Any] = mine.json()
    assert body["readable"] is True
    assert body["lines"] == [line["text"] for line in document["lines"]]
    assert body["fields"]["name"] == "Ravi Kumar"
    assert theirs.status_code == 404
    # The consultant file the person may download is the one read back (81 on CO-ATS-03).
    assert consultant.status_code == 200, consultant.text
    assert "Example Bank | Data Engineer | 2021 - 2024" in consultant.json()["lines"]
