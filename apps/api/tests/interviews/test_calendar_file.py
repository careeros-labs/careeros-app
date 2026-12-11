"""CO-INT-03: a calendar file (.ics, RFC 5545) for one round, from what the person typed."""

import pytest
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.interviews.test_rounds import add, applications
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio


def unfolded(text: str) -> list[str]:
    return text.replace("\r\n ", "").split("\r\n")


async def test_co_int_03_a_round_downloads_as_a_calendar_file(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = applications(client, marker)[0]
        made = add(client, app["id"], with_whom="Priya; Example, Staffing\nline two")
        path = f"/api/v1/rounds/{made['id']}/calendar.ics"
        first, second = client.get(path), client.get(path)
    assert first.status_code == 200, first.text
    assert first.headers["content-type"].startswith("text/calendar")
    assert "attachment" in first.headers["content-disposition"]
    lines = unfolded(first.text)
    assert lines[0] == "BEGIN:VCALENDAR"
    assert lines[-2:] == ["END:VCALENDAR", ""]
    assert "VERSION:2.0" in lines
    assert "BEGIN:VEVENT" in lines
    assert "DTSTART:20270316T150000Z" in lines  # 10 am in Chicago (UTC-5) is 15:00 UTC
    assert "DTEND:20270316T153000Z" in lines
    assert f"UID:{made['id']}@careeros" in lines
    assert first.text == second.text  # the same round gives the same file
    assert all(len(line.encode()) <= 75 for line in first.text.split("\r\n"))
    body = "\r\n".join(lines)
    assert r"Priya\; Example\, Staffing\nline two" in body  # text is escaped
    assert "URL:https://meet.example.com/abc-defg" in lines
    assert "Ask about the client and the rate." not in body  # private notes stay out


async def test_co_int_03_a_round_without_an_end_lasts_one_hour(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = applications(client, marker)[0]
        made = add(client, app["id"], ends_at=None)
        got = client.get(f"/api/v1/rounds/{made['id']}/calendar.ics")
    assert "DTEND:20270316T160000Z" in unfolded(got.text)


async def test_co_int_03_calendar_file_needs_sign_in_and_the_owner(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as ravi:
        made = add(ravi, applications(ravi, marker)[0]["id"])
        path = f"/api/v1/rounds/{made['id']}/calendar.ics"
        ravi.cookies.clear()
        anonymous = ravi.get(path)
    with signed_in_client("meera@example.com") as meera:
        other = meera.get(path)
    assert (other.status_code, anonymous.status_code) == (404, 401)
