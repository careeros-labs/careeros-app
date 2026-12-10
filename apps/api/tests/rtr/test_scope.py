"""The RTR scope check (before signing) and the vendor's submission receipt (after signing)."""

import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid7

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.account.service import build_export
from careeros_api.identity import Principal
from careeros_api.platform import crypto
from careeros_api.rtr.scope import confirmation_draft, find_req, scope_warnings
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World
from tests.support.client import signed_in_client

OPEN = "I authorize Apex Staffing to represent me for any position with any of our clients."
NARROW = (
    "I, Ravi, give Apex Staffing the right to represent me to Example Bank for the Data"
    " Engineer role, Req ID: EB-4471, at $85/hr C2C. This RTR is valid for 45 days."
)


def codes(text: str, end_client: str | None = None) -> set[str]:
    return {w.code for w in scope_warnings(text, end_client)}


def test_n7_open_ended_rtr_warns_for_client_req_rate_and_time() -> None:
    assert {"client", "req", "rate", "time", "any_position"} <= codes(OPEN)


def test_n7_narrow_rtr_warns_nothing() -> None:
    assert codes(NARROW, "Example Bank") == set()
    assert find_req(NARROW) == "EB-4471"


def test_n7_more_than_one_client_or_no_end_date_warns() -> None:
    two = "Client: Example Bank\nClient: Example Health\nReq #EB-4471 at $85/hr until 2027-01-31."
    forever = "For Example Bank, req EB-4471, at $85/hr. Valid until revoked in writing."
    assert codes(two) == {"many_clients"}
    assert codes(forever, "Example Bank") == {"time"}


def test_n7_draft_holds_the_real_values_and_leaves_gaps() -> None:
    draft = confirmation_draft("Example Bank", "EB-4471", "85.00", "c2c", "2026-12-01")
    assert "submitted me to Example Bank for req EB-4471 at $85.00/hr C2C" in draft
    assert "I signed the RTR on 2026-12-01" in draft
    empty = confirmation_draft(None, None, None, None, "2026-12-01")
    assert "[please fill: end client]" in empty
    assert "[please fill: req ID]" in empty
    assert "[please fill: rate]" in empty
    assert "$" not in empty


URL = "/api/v1/rtr"
KEK = crypto.load_kek(Settings(data_key=DATA_KEY))


def log(client: TestClient, **fields: Any) -> Any:
    made = client.post(URL, json=fields, headers={"Idempotency-Key": str(uuid7())})
    assert made.status_code == 201, made.text
    return made.json()


def test_n7_paste_check_warns_and_suggests_narrower_wording(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        found = client.post(f"{URL}/scope-check", json={"text": OPEN, "vendor": "Apex Staffing"})
        narrow = client.post(
            f"{URL}/scope-check", json={"text": NARROW, "end_client": "Example Bank"}
        )
    assert found.status_code == 200, found.text
    body = found.json()
    assert {w["code"] for w in body["warnings"]} >= {"client", "req", "rate", "time"}
    assert all(w["text"] for w in body["warnings"])
    assert "[please fill: end client], req [please fill: req ID]" in body["suggested_wording"]
    assert "valid 45 days" in body["suggested_wording"]
    assert narrow.json() == {"warnings": [], "suggested_wording": None}


def test_n7_stored_rtr_shows_check_draft_and_confirmation_counts(world: World) -> None:
    vendor = f"Apex {uuid7().hex[-8:]}"
    with signed_in_client("ravi@example.com") as client:
        one = log(
            client,
            vendor=vendor,
            title="Data Engineer",
            end_client="Example Bank",
            rate_per_hour="85.00",
            tax_term="c2c",
            signed_at="2026-12-01T09:00:00Z",
            rtr_text=NARROW,
        )
        log(client, vendor=vendor, title="SRE", rtr_text=OPEN)
        log(client, vendor=f"Other {vendor}", title="SRE")
        before = client.get(f"{URL}/{one['id']}/scope").json()
        confirmed = client.put(f"{URL}/{one['id']}/confirmation", json={})
        again = client.put(f"{URL}/{one['id']}/confirmation", json={})
        undone = client.delete(f"{URL}/{one['id']}/confirmation")
    assert before["check"] == {"warnings": [], "suggested_wording": None}
    assert "Example Bank for req EB-4471 at $85.00/hr C2C" in before["confirmation_draft"]
    assert (before["confirmed_at"], before["vendor_confirmed"], before["vendor_rtrs"]) == (
        None,
        0,
        2,
    )
    assert confirmed.status_code == 200, confirmed.text
    after = confirmed.json()
    assert after["confirmed_at"] is not None
    assert (after["vendor_confirmed"], after["vendor_rtrs"]) == (1, 2)
    # Pressing it again keeps the first date.
    assert again.json()["confirmed_at"] == after["confirmed_at"]
    assert undone.json()["confirmed_at"] is None
    assert undone.json()["vendor_confirmed"] == 0


def test_n7_no_text_saved_means_no_check(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        rtr = log(client, vendor="Apex Staffing", title="SRE")
        found = client.get(f"{URL}/{rtr['id']}/scope").json()
    assert found["check"] is None
    assert "[please fill: end client]" in found["confirmation_draft"]


def test_n7_a_mail_link_must_be_ones_own_mail(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        rtr = log(client, vendor="Apex Staffing", title="SRE")
        linked = client.put(
            f"{URL}/{rtr['id']}/confirmation", json={"mail_message_id": str(uuid7())}
        )
    assert linked.status_code == 404


def test_n7_another_person_gets_404_and_writes_need_csrf(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        held = log(ravi, vendor="Apex Staffing", title="SRE")
        del ravi.headers["X-CSRF-Token"]
        no_csrf = ravi.put(f"{URL}/{held['id']}/confirmation", json={})
        no_csrf_undo = ravi.delete(f"{URL}/{held['id']}/confirmation")
        ravi.cookies.clear()
        signed_out = ravi.get(f"{URL}/{held['id']}/scope")
    with signed_in_client("meera@example.com") as meera:
        read = meera.get(f"{URL}/{held['id']}/scope")
        confirm = meera.put(f"{URL}/{held['id']}/confirmation", json={})
        undo = meera.delete(f"{URL}/{held['id']}/confirmation")
    assert no_csrf.json()["error"]["code"] == "csrf_failed"
    assert no_csrf_undo.json()["error"]["code"] == "csrf_failed"
    assert signed_out.status_code == 401
    assert (read.status_code, confirm.status_code, undo.status_code) == (404, 404, 404)


@pytest.mark.anyio
async def test_n7_export_holds_the_confirmations(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    with signed_in_client("ravi@example.com") as client:
        rtr = log(client, vendor="Apex Staffing", title="SRE")
        assert client.put(f"{URL}/{rtr['id']}/confirmation", json={}).status_code == 200
    who = Principal(world.ravi.user_id, world.ravi.workspace_id, b"")
    data = json.loads(await build_export(app_pool, KEK, who, datetime.now(UTC)))
    assert rtr["id"] in [c["rtr_id"] for c in data["rtr_confirmations"]]
