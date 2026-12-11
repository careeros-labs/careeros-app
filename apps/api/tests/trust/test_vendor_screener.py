"""The vendor screener card (CO-TRUST-02): the first mail from an unknown vendor asks Yes / No /
Later; Yes is a good trust sign, No mutes the vendor's mail for 90 days (it stays), Later asks
again in 7 days. Everything is made up."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from careeros_api.trust import rdap
from tests.network.test_vendors import log_rtr, unique
from tests.support.client import signed_in_client
from tests.trust.test_vendor_trust_api import add_mail, fresh

MAILS = "/api/v1/mail/messages"


def put(client: TestClient, key: str, answer: str) -> Response:
    return client.put(f"/api/v1/vendors/{key}/screen", json={"answer": answer})


def vendor() -> tuple[str, str]:
    """A made-up vendor name and its mail domain."""
    name = unique("Harbor Talent")
    return name, f"{name.lower().replace(' ', '')}.example"


def mails(client: TestClient, **params: bool) -> dict[str, Any]:
    got = client.get(MAILS, params=params)
    assert got.status_code == 200, got.text
    return dict(got.json())


@pytest.fixture(autouse=True)
def no_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    async def unknown(domain: str) -> None:
        return None

    monkeypatch.setattr(rdap, "registered_on", unknown)


def test_co_trust_02_first_mail_from_an_unknown_vendor_asks(admin_db: str) -> None:
    email, ravi = fresh(admin_db, "Ravi")
    _, domain = vendor()
    add_mail(admin_db, ravi, f"sam@{domain}", [])
    with signed_in_client(email) as client:
        item = mails(client)["items"][0]
    assert item["screener"] == {
        "vendor_key": domain,
        "ask": True,
        "answer": None,
        "muted_until": None,
    }


def test_co_trust_02_no_card_for_free_mail_scam_signs_or_a_vendor_you_know(admin_db: str) -> None:
    email, ravi = fresh(admin_db, "Ravi")
    name, domain = vendor()
    add_mail(admin_db, ravi, "apex.recruiter@gmail.com", [])
    add_mail(admin_db, ravi, f"sam@scam{domain}", ["reply_to_differs"])
    add_mail(admin_db, ravi, f"sam@{domain}", [])
    with signed_in_client(email) as client:
        log_rtr(client, vendor=name, title="Java Developer")
        items = mails(client)["items"]
    assert [i["screener"]["ask"] for i in items] == [False, False, False]


def test_co_trust_02_yes_is_kept_and_the_card_never_returns(admin_db: str) -> None:
    email, ravi = fresh(admin_db, "Ravi")
    _, domain = vendor()
    add_mail(admin_db, ravi, f"sam@mail.{domain}", [])
    with signed_in_client(email) as client:
        got = put(client, domain, "yes")
        item = mails(client)["items"][0]
    assert got.status_code == 200
    assert (got.json()["answer"], got.json()["muted_until"], got.json()["ask_again_at"]) == (
        "yes",
        None,
        None,
    )
    assert item["screener"] == {
        "vendor_key": domain,
        "ask": False,
        "answer": "yes",
        "muted_until": None,
    }


def test_co_trust_02_yes_shows_as_a_good_trust_sign(admin_db: str) -> None:
    email, ravi = fresh(admin_db, "Ravi")
    name, domain = vendor()
    add_mail(admin_db, ravi, f"sam@{domain}", [])
    with signed_in_client(email) as client:
        made = client.post("/api/v1/network/vendors", json={"name": name}).json()
        put(client, domain, "yes")
        trust = client.get(f"/api/v1/network/vendors/{made['id']}/trust").json()
    assert trust["level"] == "known"
    assert trust["said_yes_on"] == datetime.now(UTC).date().isoformat()
    assert all(
        r["code"] in {"young_domain", "old_domain", "domain_age_unknown"} for r in trust["reasons"]
    )


def test_co_trust_02_no_mutes_for_90_days_and_keeps_the_mail(admin_db: str) -> None:
    email, ravi = fresh(admin_db, "Ravi")
    _, domain = vendor()
    add_mail(admin_db, ravi, f"sam@{domain}", [])
    add_mail(admin_db, ravi, "kim@other-vendor.example", [])
    with signed_in_client(email) as client:
        got = put(client, domain, "no")
        shown = mails(client)
        everything = mails(client, include_muted=True)
    until = datetime.fromisoformat(got.json()["muted_until"])
    assert timedelta(days=89, hours=23) < until - datetime.now(UTC) < timedelta(days=90, hours=1)
    assert [i["from_address"] for i in shown["items"]] == ["kim@other-vendor.example"]
    assert shown["muted_count"] == 1
    assert len(everything["items"]) == 2
    muted = next(i for i in everything["items"] if i["from_address"].endswith(domain))
    assert muted["screener"]["answer"] == "no"
    assert muted["screener"]["ask"] is False
    with psycopg.connect(admin_db) as conn:  # the mail is kept
        n = conn.execute(
            "SELECT count(*) FROM mail_messages WHERE user_id = %s", (ravi.user_id,)
        ).fetchone()
    assert n == (2,)


def test_co_trust_02_the_person_can_change_the_answer(admin_db: str) -> None:
    email, ravi = fresh(admin_db, "Ravi")
    _, domain = vendor()
    add_mail(admin_db, ravi, f"sam@{domain}", [])
    with signed_in_client(email) as client:
        put(client, domain, "no")
        put(client, domain, "yes")
        shown = mails(client)
    assert shown["muted_count"] == 0
    assert shown["items"][0]["screener"]["answer"] == "yes"


def test_co_trust_02_later_hides_the_card_for_7_days(admin_db: str) -> None:
    email, ravi = fresh(admin_db, "Ravi")
    _, domain = vendor()
    add_mail(admin_db, ravi, f"sam@{domain}", [])
    with signed_in_client(email) as client:
        got = put(client, domain, "later")
        hidden = mails(client)["items"][0]["screener"]
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE vendor_screens SET ask_again_at = now() - interval '1 minute'"
                " WHERE user_id = %s",
                (ravi.user_id,),
            )
        again = mails(client)["items"][0]["screener"]
    ask = datetime.fromisoformat(got.json()["ask_again_at"])
    assert timedelta(days=6, hours=23) < ask - datetime.now(UTC) < timedelta(days=7, hours=1)
    assert hidden == {"vendor_key": domain, "ask": False, "answer": "later", "muted_until": None}
    assert again == {"vendor_key": domain, "ask": True, "answer": "later", "muted_until": None}


def test_co_trust_02_another_persons_answer_is_never_seen(admin_db: str) -> None:
    (ravi_email, ravi), (meera_email, meera) = fresh(admin_db, "Ravi"), fresh(admin_db, "Meera")
    _, domain = vendor()
    add_mail(admin_db, ravi, f"sam@{domain}", [])
    add_mail(admin_db, meera, f"sam@{domain}", [])
    with signed_in_client(ravi_email) as client:
        put(client, domain, "no")
    with signed_in_client(meera_email) as client:
        seen = mails(client)
    assert seen["muted_count"] == 0
    assert seen["items"][0]["screener"] == {
        "vendor_key": domain,
        "ask": True,
        "answer": None,
        "muted_until": None,
    }


def test_co_trust_02_needs_sign_in_and_a_domain(admin_db: str) -> None:
    email, _ = fresh(admin_db, "Sam")
    with signed_in_client(email) as client:
        bad = put(client, "not a domain", "yes")
        wrong = put(client, "harbor.example", "maybe")
        client.cookies.clear()
        out = put(client, "harbor.example", "yes")
    assert (bad.status_code, wrong.status_code, out.status_code) == (422, 422, 401)


def test_co_trust_02_refuses_free_mail_as_a_vendor(admin_db: str) -> None:
    email, _ = fresh(admin_db, "Sam")
    with signed_in_client(email) as client:
        assert put(client, "gmail.com", "yes").status_code == 422


def test_co_trust_02_refuses_a_sub_domain_as_a_vendor(admin_db: str) -> None:
    email, _ = fresh(admin_db, "Sam")
    _, domain = vendor()
    with signed_in_client(email) as client:
        assert put(client, f"mail.{domain}", "yes").status_code == 422


def test_co_trust_02_nothing_else_is_kept_but_the_answer(admin_db: str) -> None:
    email, _ = fresh(admin_db, "Sam")
    with signed_in_client(email) as client:
        got = put(client, f"{uuid7().hex[-8:]}.example", "yes")
    assert set(got.json()) == {"vendor_key", "answer", "answered_at", "muted_until", "ask_again_at"}
