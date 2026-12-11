"""Optional If-Match on contracts and timesheets: a stale version is refused (409), a fresh one or
none is saved, and every answer carries the new version as an ETag."""

from collections.abc import Callable
from typing import Any
from uuid import uuid7

import pytest
from fastapi.testclient import TestClient

from careeros_api.platform.errors import InvalidVersionError
from careeros_api.platform.versions import wanted_version
from tests.conftest import World
from tests.support.client import signed_in_client


def contract(client: TestClient) -> Any:
    offer = client.post(
        "/api/v1/offers",
        json={"tax_term": "c2c", "rate_amount": "85", "start_date": "2026-01-05"},
    ).json()
    return client.post(
        f"/api/v1/offers/{offer['id']}/accept", json={}, headers={"Idempotency-Key": str(uuid7())}
    ).json()


Change = Callable[[TestClient, dict[str, Any], dict[str, str], int], Any]


def end_contract(client: TestClient, c: dict[str, Any], headers: dict[str, str], n: int) -> Any:
    return client.patch(
        f"/api/v1/contracts/{c['id']}", json={"end_reason": f"r{n}"}, headers=headers
    )


def mark_terms(client: TestClient, c: dict[str, Any], headers: dict[str, str], n: int) -> Any:
    state = "ask" if n % 2 else "in_contract"
    return client.patch(
        f"/api/v1/contracts/{c['id']}/terms", json={"items": {"renewal": state}}, headers=headers
    )


def extend(client: TestClient, c: dict[str, Any], headers: dict[str, str], n: int) -> Any:
    return client.post(
        f"/api/v1/contracts/{c['id']}/extensions",
        json={"end_date": f"203{n}-01-01"},
        headers=headers,
    )


@pytest.mark.parametrize("change", [end_contract, mark_terms, extend])
def test_co_ctr_01_contract_changes_check_an_optional_if_match(
    world: World, change: Change
) -> None:
    with signed_in_client("ravi@example.com") as client:
        c = contract(client)
        assert c["version"] == 1
        fresh = change(client, c, {"If-Match": '"1"'}, 1)
        stale = change(client, c, {"If-Match": '"1"'}, 2)
        missing = change(client, c, {}, 3)
        now = client.get(f"/api/v1/contracts/{c['id']}")
    assert fresh.status_code in (200, 201), fresh.text
    assert fresh.headers["ETag"] == '"2"'
    assert (stale.status_code, stale.json()["error"]["code"]) == (409, "conflict")
    assert missing.status_code in (200, 201)
    assert missing.headers["ETag"] == '"3"'
    assert (now.json()["version"], now.headers["ETag"]) == (3, '"3"')


def test_co_ctr_05_timesheet_changes_check_an_optional_if_match(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        c = contract(client)
        sheet = client.post(
            "/api/v1/timesheets",
            json={"contract_id": c["id"], "week_start": "2026-01-05", "hours": "40"},
        ).json()
        url = f"/api/v1/timesheets/{sheet['id']}"
        fresh = client.patch(url, json={"hours": "38"}, headers={"If-Match": '"1"'})
        stale = client.patch(url, json={"hours": "36"}, headers={"If-Match": '"1"'})
        missing = client.patch(url, json={"hours": "35"})
        odd = client.patch(url, json={"hours": "34"}, headers={"If-Match": "abc"})
    assert (sheet["version"], fresh.status_code, fresh.headers["ETag"]) == (1, 200, '"2"')
    assert (stale.status_code, stale.json()["error"]["code"]) == (409, "conflict")
    assert (missing.status_code, missing.json()["version"]) == (200, 3)
    assert odd.status_code == 422


@pytest.mark.parametrize("tag", ['"3"', 'W/"3"', "3"])
def test_co_ctr_01_a_version_tag_is_read_in_its_usual_forms(tag: str) -> None:
    assert wanted_version(tag) == 3


@pytest.mark.parametrize("tag", ["²", '"²"', "٣", "1234567890", "", "-1", "3.0"])
def test_co_ctr_01_only_plain_digits_are_a_version(tag: str) -> None:
    with pytest.raises(InvalidVersionError):
        wanted_version(tag)


def test_co_ctr_01_a_strange_if_match_is_a_422_not_a_crash(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        c = contract(client)
        answer = client.patch(
            f"/api/v1/contracts/{c['id']}",
            json={"end_reason": "x"},
            # The raw Latin-1 byte, as a broken or hostile client would send it.
            headers={b"If-Match": "²".encode("latin-1")},
        )
    assert answer.status_code == 422


def test_co_ctr_05_deleting_a_week_checks_an_optional_if_match(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        c = contract(client)
        weeks = [
            client.post(
                "/api/v1/timesheets",
                json={"contract_id": c["id"], "week_start": monday, "hours": "40"},
            ).json()
            for monday in ("2026-01-05", "2026-01-12", "2026-01-19")
        ]
        stale = client.delete(f"/api/v1/timesheets/{weeks[0]['id']}", headers={"If-Match": '"7"'})
        fresh = client.delete(f"/api/v1/timesheets/{weeks[1]['id']}", headers={"If-Match": '"1"'})
        missing = client.delete(f"/api/v1/timesheets/{weeks[2]['id']}")
        left = [
            t["id"]
            for t in client.get("/api/v1/timesheets", params={"contract_id": c["id"]}).json()[
                "items"
            ]
        ]
    assert (stale.status_code, stale.json()["error"]["code"]) == (409, "conflict")
    assert (fresh.status_code, missing.status_code) == (204, 204)
    assert left == [weeks[0]["id"]]
