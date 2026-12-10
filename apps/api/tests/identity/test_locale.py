"""CO-FND-13: each person has a locale and a currency (en-US and USD until they change them), on
their own row only. Fictional people."""

from uuid import uuid7

import psycopg
import pytest

from tests.support.client import signed_in_client

ME = "/api/v1/me"


def fresh_email() -> str:
    return f"locale-{uuid7().hex[-10:]}@example.com"


def test_co_fnd_13_a_new_person_starts_en_us_and_usd(admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        me = client.get(ME).json()
    assert (me["locale"], me["currency"]) == ("en-US", "USD")


def test_co_fnd_13_change_one_or_both_and_it_stays(admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        both = client.patch(ME, json={"locale": "en-IN", "currency": "INR"})
        assert both.status_code == 200, both.text
        one = client.patch(ME, json={"currency": "CAD"})
        again = client.get(ME).json()
    assert (both.json()["locale"], both.json()["currency"]) == ("en-IN", "INR")
    assert (one.json()["locale"], one.json()["currency"]) == ("en-IN", "CAD")
    assert (again["locale"], again["currency"]) == ("en-IN", "CAD")


def test_co_fnd_13_one_change_keeps_the_other_fields(admin_db: str) -> None:
    """One PATCH /me: what is left out stays, for the time zone too."""
    with signed_in_client(fresh_email()) as client:
        client.patch(ME, json={"timezone": "Asia/Kolkata", "locale": "en-IN"})
        client.patch(ME, json={"currency": "INR"})
        kept = client.get(ME).json()
        client.patch(ME, json={"timezone": None})
        cleared = client.get(ME).json()
    assert (kept["timezone"], kept["locale"], kept["currency"]) == ("Asia/Kolkata", "en-IN", "INR")
    assert (cleared["timezone"], cleared["locale"], cleared["currency"]) == (None, "en-IN", "INR")


@pytest.mark.parametrize(
    "body",
    [
        {"locale": "xx"},
        {"locale": "en_US"},
        {"currency": "usd"},
        {"currency": "BTC"},
        {"locale": None},
        {"time_zone": "UTC"},
    ],
)
def test_co_fnd_13_only_known_values_are_saved(admin_db: str, body: dict[str, object]) -> None:
    with signed_in_client(fresh_email()) as client:
        refused = client.patch(ME, json=body)
        me = client.get(ME).json()
    assert refused.status_code == 422, refused.text
    assert (me["locale"], me["currency"]) == ("en-US", "USD")


def test_co_fnd_13_a_change_needs_sign_in_and_touches_only_your_row(admin_db: str) -> None:
    with signed_in_client(fresh_email()) as other:
        other_id = other.get(ME).json()["id"]
    with signed_in_client(fresh_email()) as client:
        assert client.patch(ME, json={"currency": "EUR"}).status_code == 200
        client.cookies.clear()
        assert client.patch(ME, json={"currency": "GBP"}).status_code == 401
    with psycopg.connect(admin_db) as conn:
        row = conn.execute("SELECT locale, currency FROM users WHERE id = %s", (other_id,))
        assert row.fetchone() == ("en-US", "USD")
