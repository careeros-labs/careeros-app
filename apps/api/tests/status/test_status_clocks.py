"""L1 work permit clocks: end dates stored only with the person's OK, sealed with their key,
private even inside a workspace; days left and warnings worked out on read."""

from datetime import UTC, date, datetime, timedelta
from uuid import uuid7

import psycopg

from careeros_api.status import clocks
from tests.conftest import World
from tests.support.client import signed_in_client

URL = "/api/v1/me/status"


def fresh_email() -> str:
    return f"status-{uuid7().hex[-10:]}@example.com"


def today() -> date:
    return datetime.now(UTC).date()


def test_l1_a_date_needs_the_persons_ok_first(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        refused = client.put(f"{URL}/ead_end", json={"ends_on": "2027-06-30", "consent": False})
        after = client.get(URL).json()
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "consent_required"
    assert after["clocks"] == []


def test_l1_days_left_and_the_ead_renewal_window(world: World) -> None:
    soon = today() + timedelta(days=150)
    later = today() + timedelta(days=400)
    with signed_in_client(fresh_email()) as client:
        ead = client.put(f"{URL}/ead_end", json={"ends_on": soon.isoformat(), "consent": True})
        opt = client.put(f"{URL}/opt_end", json={"ends_on": later.isoformat(), "consent": True})
        body = client.get(URL).json()
    assert (ead.status_code, opt.status_code) == (200, 200)
    by_kind = {c["kind"]: c for c in body["clocks"]}
    assert by_kind["ead_end"]["days_left"] == 150
    assert by_kind["ead_end"]["act"].startswith("You can file to renew now.")
    assert "TPS and a STEM OPT extension differ" in by_kind["ead_end"]["act"]
    assert by_kind["ead_end"]["source"].startswith("Federal Register 2025-19702")
    assert by_kind["opt_end"]["days_left"] == 400
    assert by_kind["opt_end"]["act"] is None
    assert by_kind["ead_end"]["needs_confirm"] is False
    assert body["note"].startswith("General information, not legal advice.")
    assert body["checked"] == "2026-12-09"


def test_l1_the_date_is_sealed_and_private_to_the_person(world: World, admin_db: str) -> None:
    ends = date(2027, 6, 30)
    with signed_in_client(fresh_email()) as client:
        saved = client.put(f"{URL}/ead_end", json={"ends_on": ends.isoformat(), "consent": True})
    with psycopg.connect(admin_db, autocommit=True) as conn:
        row = conn.execute(
            "SELECT ends_on_enc FROM status_dates WHERE id = %s", (saved.json()["id"],)
        ).fetchone()
    assert row is not None
    assert b"2027" not in bytes(row[0])
    with signed_in_client("meera@example.com") as meera:
        assert all(c["id"] != saved.json()["id"] for c in meera.get(URL).json()["clocks"])


def test_l1_saving_again_reconfirms_and_old_dates_ask_to_be_confirmed(
    world: World, admin_db: str
) -> None:
    with signed_in_client(fresh_email()) as client:
        first = client.put(f"{URL}/opt_end", json={"ends_on": "2027-08-01", "consent": True})
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE status_dates SET confirmed_at = now() - interval '91 days' WHERE id = %s",
                (first.json()["id"],),
            )
        stale = client.get(URL).json()["clocks"][0]
        again = client.put(f"{URL}/opt_end", json={"ends_on": "2027-09-01", "consent": True})
    assert stale["needs_confirm"] is True
    assert again.json()["id"] == first.json()["id"]
    assert again.json()["ends_on"] == "2027-09-01"
    assert again.json()["needs_confirm"] is False


def test_l1_delete_one_or_everything(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        for kind in ("ead_end", "opt_end", "stem_opt_end"):
            client.put(f"{URL}/{kind}", json={"ends_on": "2027-08-01", "consent": True})
        one = client.delete(f"{URL}/ead_end")
        left = [c["kind"] for c in client.get(URL).json()["clocks"]]
        everything = client.delete(URL)
        after = client.get(URL).json()["clocks"]
    assert (one.status_code, everything.status_code) == (204, 204)
    assert sorted(left) == ["opt_end", "stem_opt_end"]
    assert after == []


def test_l1_an_unknown_kind_is_refused(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        bad = client.put(f"{URL}/passport", json={"ends_on": "2027-08-01", "consent": True})
    assert bad.status_code == 422


def test_l1_rules_older_than_90_days_say_they_may_have_changed() -> None:
    checked = date(2026, 12, 9)
    assert clocks.rules_may_have_changed(checked, date(2027, 3, 9)) is False
    assert clocks.rules_may_have_changed(checked, date(2027, 3, 10)) is True


# The OPT counter, as a pure function first. Book: idea/people.md (Lina).
def test_l1_day_90_is_29_aug_2027_when_opt_starts_1_jun_with_no_job() -> None:
    start = date(2027, 6, 1)
    assert clocks.days_without_work(start, date(2027, 8, 29), worked=[]) == 90
    assert clocks.days_without_work(start, date(2027, 6, 1), worked=[]) == 1
    assert clocks.days_without_work(start, date(2027, 5, 31), worked=[]) == 0


def test_l1_worked_days_do_not_count_and_overlaps_count_once() -> None:
    start = date(2027, 6, 1)
    worked = [
        (date(2027, 6, 11), date(2027, 6, 20)),
        (date(2027, 6, 15), date(2027, 6, 30)),  # overlaps the first: counted once
    ]
    # 1 Jun to 10 Jul is 40 days; 11 to 30 Jun (20 days) were worked.
    assert clocks.days_without_work(start, date(2027, 7, 10), worked=worked) == 20


def test_l1_a_typed_sevis_count_wins_and_only_later_days_are_added() -> None:
    start = date(2027, 6, 1)
    # The DSO said 30 days as of 30 Jun; 1 to 10 Jul adds 10 more.
    sevis = (30, date(2027, 6, 30))
    assert clocks.days_without_work(start, date(2027, 7, 10), worked=[], sevis=sevis) == 40
