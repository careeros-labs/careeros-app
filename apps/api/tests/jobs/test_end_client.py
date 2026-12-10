"""CO-RTR-03: a vendor or staffing posting that names no end client says so, so the person asks
before any RTR. The client is read by code from the posting's own words. Fictional data.
"""

import psycopg
import pytest
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio


async def posted(ingest_pool: AsyncConnectionPool, admin_db: str, text: str, kind: str) -> str:
    """A public job with this text, posted by this kind of company."""
    marker = await seed(ingest_pool)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        row = conn.execute(
            "SELECT id FROM jobs WHERE title = %s", (f"Java Developer {marker}",)
        ).fetchone()
        assert row is not None
        conn.execute("UPDATE jobs SET raw_text = %s WHERE id = %s", (text, row[0]))
        poster = {"value": kind, "quote": None, "source": "rules", "confidence": 0.9}
        conn.execute(
            "UPDATE job_facts SET facts = facts || %s WHERE job_id = %s",
            (Jsonb({"poster_kind": poster}), row[0]),
        )
    return str(row[0])


async def test_co_rtr_03_a_staffing_post_without_a_client_says_so(
    ingest_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    unnamed = await posted(
        ingest_pool, admin_db, "Java role for our client in Dallas.", "staffing_agency"
    )
    named = await posted(
        ingest_pool, admin_db, "Java role. End client: Example Bank. Dallas.", "staffing_agency"
    )
    direct = await posted(ingest_pool, admin_db, "Join our Java team in Dallas.", "employer")
    with signed_in_client("ravi@example.com") as client:
        cards = {i: client.get(f"/api/v1/jobs/{i}").json() for i in (unnamed, named, direct)}
    assert cards[unnamed]["end_client_unknown"] is True
    assert cards[named]["end_client_unknown"] is False
    assert cards[named]["end_client"]["value"] == "Example Bank"
    assert cards[named]["end_client"]["quote"] == "End client: Example Bank"
    assert cards[direct]["end_client_unknown"] is False  # the employer is its own client


@pytest.mark.parametrize(
    "words",
    [
        "End client: Confidential",
        "End Client: Fortune 500 company",
        "End client is not disclosed",
        "End client: a leading bank in Texas",
        "End client: TBD",
        "End client: N/A",
        "End client: Will be disclosed on call",
        "End client: Undisclosed",
        "End client: One of the big four",
        "End client: shared after the call",
        "End client: TBA",
        "End client: an Example Bank",
    ],
)
def test_co_rtr_03_a_hidden_client_is_not_a_named_one(words: str) -> None:
    from careeros_api.jobs.requisitions import end_client_said

    assert end_client_said(f"Java role. {words}. Dallas.") is None


def test_co_rtr_03_client_words_are_read_whole() -> None:
    from careeros_api.jobs.requisitions import end_client_said

    assert end_client_said("End client: Example Bank N.A. Dallas.") == (
        "Example Bank N.A",
        "End client: Example Bank N.A",
    )
    said = end_client_said("Role: Java.\nClient: Example Bank.\nDallas.")  # its own line
    assert said is not None
    assert said[0] == "Example Bank"
    assert end_client_said("Strong client facing skills needed.") is None


async def test_co_rtr_03_the_posters_own_name_is_not_a_client(
    ingest_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    job = await posted(ingest_pool, admin_db, "Java role.", "staffing_agency")
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT c.name FROM jobs j JOIN companies c ON c.id = j.company_id WHERE j.id = %s",
            (job,),
        ).fetchone()
    assert row is not None
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("UPDATE jobs SET raw_text = %s WHERE id = %s", (f"End client: {row[0]}.", job))
    with signed_in_client("ravi@example.com") as client:
        card = client.get(f"/api/v1/jobs/{job}").json()
    assert card["end_client_unknown"] is True


@pytest.mark.parametrize(
    "words",
    [
        "Client: Will share upon submission",
        "Client: Will disclose after RTR",
        "Client: Disclosed after interview",
        "Client: Cannot disclose",
        "Client: Can't disclose at this stage",
        "Client: Under NDA",
        "Client: NDA",
        "Client: Not shared",
        "Client: Private",
        "Client: Fortune-500 bank",
        "Client: Banking domain",
        "Client: Healthcare",
        "Client: Direct client",
        "Client: Implementation Partner: Infosys",
        "Skills: Java, Email client: Outlook",
        "Thick client: Swing apps",
    ],
)
def test_co_rtr_03_more_hidden_or_wrong_clients_are_not_names(words: str) -> None:
    from careeros_api.jobs.requisitions import end_client_said

    assert end_client_said(f"Java role.\n{words}\nDallas.") is None


def test_co_rtr_03_real_names_still_count() -> None:
    from careeros_api.jobs.requisitions import end_client_said

    for words, name in (
        ("Client: Wells Fargo", "Wells Fargo"),
        ("End Client - Bank of America", "Bank of America"),
        ("Direct client: Example Bank", "Example Bank"),
    ):
        said = end_client_said(f"Java role.\n{words}\nDallas.")
        assert said is not None, words
        assert said[0] == name
