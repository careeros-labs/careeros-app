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


UNEMPLOYMENT = f"{URL}/unemployment"


def opt_from(client, days_ago: int, **extra: object):  # type: ignore[no-untyped-def]
    start = today() - timedelta(days=days_ago)
    body = {"opt_start": start.isoformat(), "consent": True, **extra}
    return client.put(UNEMPLOYMENT, json=body)


def contract(client, tax_term: str, starts: date):  # type: ignore[no-untyped-def]
    offer = client.post(
        "/api/v1/offers",
        json={
            "tax_term": tax_term,
            "rate_amount": "70",
            "start_date": starts.isoformat(),
            "duration_months": 6,
        },
    ).json()
    made = client.post(
        f"/api/v1/offers/{offer['id']}/accept", json={}, headers={"Idempotency-Key": str(uuid7())}
    )
    assert made.status_code == 201, made.text


def test_l1_the_opt_counter_needs_the_ok_and_counts_from_the_start_day(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        refused = client.put(
            UNEMPLOYMENT, json={"opt_start": today().isoformat(), "consent": False}
        )
        saved = opt_from(client, 9)
        counter = client.get(URL).json()["unemployment"]
    assert refused.status_code == 422
    assert saved.status_code == 200, saved.text
    assert (counter["days_used"], counter["limit"], counter["days_left"]) == (10, 90, 80)
    assert counter["from_sevis"] is False
    assert counter["warning"] is None
    assert counter["note"].startswith("Your estimate")


def test_l1_stem_opt_raises_the_limit_to_150_and_the_dso_count_wins(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        later = (today() + timedelta(days=500)).isoformat()
        client.put(f"{URL}/stem_opt_end", json={"ends_on": later, "consent": True})
        yesterday = (today() - timedelta(days=1)).isoformat()
        opt_from(client, 40, sevis_days=30, sevis_as_of=yesterday)
        counter = client.get(URL).json()["unemployment"]
        half = client.put(
            UNEMPLOYMENT,
            json={"opt_start": yesterday, "sevis_days": 3, "consent": True},
        )
    assert (counter["days_used"], counter["limit"], counter["from_sevis"]) == (31, 150, True)
    assert half.status_code == 422  # a DSO count needs its "as of" date


def test_l1_w2_work_counts_but_c2c_does_not_on_stem_opt(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        opt_end = today() - timedelta(days=15)
        client.put(f"{URL}/opt_end", json={"ends_on": opt_end.isoformat(), "consent": True})
        later = (today() + timedelta(days=500)).isoformat()
        client.put(f"{URL}/stem_opt_end", json={"ends_on": later, "consent": True})
        opt_from(client, 29)  # 30 days so far
        contract(client, "c2c", today() - timedelta(days=19))
        with_c2c = client.get(URL).json()["unemployment"]
        contract(client, "w2", today() - timedelta(days=4))
        with_w2 = client.get(URL).json()["unemployment"]
    # C2C from day 11: counts as work only up to the OPT end (day 15), not on STEM OPT.
    # 30 days - 5 C2C days on OPT = 25; a W2 job for the last 5 days takes off 5 more.
    assert with_c2c["days_used"] == 25
    assert with_w2["days_used"] == 20


def test_l1_the_counter_warns_from_day_60_of_90(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        opt_from(client, 64)
        counter = client.get(URL).json()["unemployment"]
    assert counter["days_used"] == 65
    assert counter["warning"] == "Day 65 of 90 without a job. Talk to your DSO now."


def test_l1_the_counter_can_be_deleted_alone_or_with_everything(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        opt_from(client, 3)
        alone = client.delete(UNEMPLOYMENT)
        after_one = client.get(URL).json()["unemployment"]
        opt_from(client, 3)
        everything = client.delete(URL)
        after_all = client.get(URL).json()["unemployment"]
    assert (alone.status_code, everything.status_code) == (204, 204)
    assert after_one is None
    assert after_all is None


def test_l1_the_opt_start_and_the_dso_count_are_sealed(world: World, admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        saved = client.put(
            UNEMPLOYMENT,
            json={
                "opt_start": "2027-06-01",
                "sevis_days": 42,
                "sevis_as_of": "2027-07-01",
                "consent": True,
            },
        )
    assert saved.status_code == 200, saved.text
    with psycopg.connect(admin_db, autocommit=True) as conn:
        row = conn.execute(
            "SELECT opt_start_enc, sevis_enc FROM status_unemployment WHERE id = %s",
            (saved.json()["id"],),
        ).fetchone()
    assert row is not None
    assert b"2027" not in bytes(row[0])
    assert b"days" not in bytes(row[1])


def test_l1_nested_and_earlier_work_periods_are_cut_and_counted_once() -> None:
    start = date(2027, 6, 1)
    worked = [
        (date(2027, 5, 1), date(2027, 6, 5)),  # began before OPT: only 1 to 5 Jun count
        (date(2027, 6, 10), date(2027, 6, 30)),
        (date(2027, 6, 12), date(2027, 6, 14)),  # inside the one above
    ]
    # 1 to 30 Jun is 30 days; 5 + 21 worked days leave 4.
    assert clocks.days_without_work(start, date(2027, 6, 30), worked=worked) == 4


def test_co_usr_09_a_document_number_or_image_is_refused_not_stored(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        for extra in (
            "passport_number",
            "i20_number",
            "ead_card_number",
            "green_card_number",
            "scan",
        ):
            body = {"ends_on": "2027-06-30", "consent": True, extra: "A12345678"}
            assert client.put(f"{URL}/ead_end", json=body).status_code == 422
        body = {"opt_start": "2026-06-01", "consent": True, "passport_number": "X1"}
        assert client.put(f"{URL}/unemployment", json=body).status_code == 422
        assert client.get(URL).json()["clocks"] == []


def test_co_usr_09_the_status_tables_have_no_place_for_a_document(admin_db: str) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        columns = [
            r[0]
            for r in conn.execute(
                "SELECT column_name FROM information_schema.columns"
                " WHERE table_schema = 'public'"
                " AND table_name IN ('status_dates', 'status_unemployment')"
            )
        ]
    assert columns, "status tables not found"
    for name in columns:
        assert not any(w in name for w in ("passport", "number", "image", "scan", "photo", "ssn"))
