"""Open to you: each job says whether THIS person can take it, from their own work status and the
same eligibility rules as the fit. Fictional people and postings only."""

from datetime import date
from typing import Any
from urllib.parse import urlparse
from uuid import uuid7

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs.open_to_you import LEGAL_NOTE, open_to_you
from careeros_api.matching.eligibility import rules
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

SEARCH = "/api/v1/jobs/search"
CITIZEN_ONLY = {"citizenship": {"value": "usc", "quote": "US citizens only"}}
NO_SPONSOR = {"sponsorship": {"value": "not_offered", "quote": "No visa sponsorship"}}


def test_citizen_only_is_not_open_to_a_green_card_holder_and_quotes_the_posting() -> None:
    got = open_to_you("green_card", CITIZEN_ONLY)
    assert got is not None
    assert (got.state, got.quote) == ("not_open", "US citizens only")
    assert "your work status is" in got.reason


@pytest.mark.parametrize("status", ["citizen", "green_card", "h1b", "opt", "stem_opt", "h4_ead"])
def test_co_legal_03_each_answer_shows_its_rule_link_date_and_not_legal_advice(status: str) -> None:
    got = open_to_you(status, NO_SPONSOR)
    assert got is not None
    source = rules()["sources"][status]
    assert (got.rule, got.rule_link) == (source["name"], source["url"])
    assert got.as_of == date.fromisoformat(rules()["checked"])
    assert got.note == LEGAL_NOTE
    assert "based on what you told us" in LEGAL_NOTE.lower()
    assert "not legal advice" in LEGAL_NOTE.lower()
    assert "DSO" in LEGAL_NOTE
    assert "immigration lawyer" in LEGAL_NOTE


def test_co_legal_03_every_rule_names_its_status_source_with_an_official_https_link() -> None:
    data = rules()
    for status, cells in data["rules"].items():
        source = data["sources"][status]
        assert {cell["source"] for cell in cells.values()} == {source["name"]}, status
        if status == "other":  # no rule for this status in CareerOS, so no link
            assert source["url"] is None
            continue
        url = urlparse(source["url"])
        assert url.scheme == "https", status
        assert (url.hostname or "").endswith(".gov"), status


def test_citizen_only_is_open_to_a_citizen() -> None:
    got = open_to_you("citizen", CITIZEN_ONLY)
    assert got is not None
    assert got.state == "open"


def test_no_sponsorship_closes_an_h1b_transfer_and_is_a_check_for_opt_with_the_quote() -> None:
    # An H-1B move needs a transfer petition: a refusal naming a visa is a clear no (traps-1).
    got = open_to_you("h1b", NO_SPONSOR)
    assert got is not None
    assert (got.state, got.quote) == ("not_open", "No visa sponsorship")
    got = open_to_you("opt", NO_SPONSOR)
    assert got is not None
    assert (got.state, got.quote) == ("check", "No visa sponsorship")
    assert "transfer petition" in open_to_you("h1b", NO_SPONSOR).reason  # type: ignore[union-attr]
    assert "sponsor your visa later" in open_to_you("opt", NO_SPONSOR).reason  # type: ignore[union-attr]


def test_an_unclear_posting_is_check_and_no_status_is_null_never_a_guess() -> None:
    got = open_to_you("green_card", {})
    assert got is not None
    assert got.state == "check"
    assert open_to_you(None, CITIZEN_ONLY) is None
    assert open_to_you("not_a_status", CITIZEN_ONLY) is None


def test_a_job_type_refusal_is_not_open_with_the_type_quote() -> None:
    stored: dict[str, Any] = {"tax_terms": {"value": ["c2c"], "quote": "C2C only"}}
    got = open_to_you("stem_opt", stored)
    assert got is not None
    assert (got.state, got.quote) == ("not_open", "C2C only")


def save_status(client: TestClient, status: str) -> None:
    profile = client.post("/api/v1/profiles", json={"name": "Java"}).json()
    saved = client.put(
        f"/api/v1/profiles/{profile['id']}/preferences",
        json={"titles": ["Java Developer"], "work_status": status, "work_status_consent": True},
    )
    assert saved.status_code == 200


def fresh_email() -> str:
    return f"open-{uuid7().hex[-10:]}@example.com"


async def test_search_and_detail_say_open_to_you_and_hide_and_count(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool, java_text="Spring Boot. C2C or W2. US citizens only.")
    with signed_in_client(fresh_email()) as ravi, signed_in_client(fresh_email()) as lina:
        save_status(ravi, "green_card")
        shown = ravi.get(SEARCH, params={"q": marker}).json()
        hidden = ravi.get(SEARCH, params={"q": marker, "hide_not_open": "true"}).json()
        java = next(i for i in shown["items"] if i["title"].startswith("Java"))
        detail = ravi.get(f"/api/v1/jobs/{java['id']}").json()
        other = lina.get(SEARCH, params={"q": marker}).json()  # lina saved no status
    assert java["open_to_you"]["state"] == "not_open"
    assert java["open_to_you"]["quote"] == "US citizens only"
    assert java["fit"]["label"] == "low"  # still scored: capped at Low with the posting's words
    assert shown["hidden_not_open"] == 0  # nothing hidden unless asked
    assert detail["open_to_you"] == java["open_to_you"]
    assert detail["fit"] == java["fit"]
    assert all(i["fit"] is not None for i in shown["items"])
    assert [i["title"].split(" zq")[0] for i in hidden["items"]] == [
        "Data Analyst",
        "React Engineer",
    ]
    assert (hidden["hidden_not_open"], hidden["approx_total"]) == (1, 2)
    assert all(i["open_to_you"] is None for i in other["items"])  # another's status never used
    assert other["hidden_not_open"] == 0
    assert all(i["fit"] is None or i["fit"]["score"] >= 0 for i in other["items"])
