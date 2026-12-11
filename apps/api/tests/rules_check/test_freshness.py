"""CO-LEGAL-04: each rules file says when it was last checked; older than 90 days shows a "rules
may have changed" banner, and a file with no date says "not checked"."""

from datetime import date

from careeros_api.rules_check import freshness
from tests.conftest import World
from tests.support.client import signed_in_client


def test_co_legal_04_ninety_days_is_fine_ninety_one_is_stale() -> None:
    today = date(2027, 3, 1)
    assert freshness.state(date(2026, 12, 9), today) == ("fresh", 82)
    assert freshness.state(date(2026, 12, 1), today) == ("fresh", 90)
    assert freshness.state(date(2026, 11, 30), today) == ("stale", 91)
    assert freshness.state(None, today) == ("not_checked", None)


def test_co_legal_04_the_banner_shows_only_for_a_stale_file() -> None:
    soon, later = date(2026, 12, 10), date(2027, 6, 1)
    assert freshness.report(soon).banner is False
    assert freshness.report(later).banner is True


def test_co_legal_04_the_files_list_their_own_dates(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        got = client.get("/api/v1/rules/freshness")
        client.cookies.clear()
        out = client.get("/api/v1/rules/freshness")
    by_key = {f["key"]: f for f in got.json()["files"]}
    assert got.status_code == 200, got.text
    assert by_key["work_status_us"]["last_checked"] == "2026-12-07"
    assert by_key["work_authorization"]["last_checked"] is None
    assert by_key["work_authorization"]["state"] == "not_checked"
    assert out.status_code == 401
