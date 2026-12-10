"""CO-USR-04: a work-status rules file is used only as released (its sha256 in
rules/releases.json), a lawyer's review is a founders' record that is never changed, and until one
is recorded the person is told plainly that the rules have not been reviewed by a lawyer."""

import shutil
from pathlib import Path

import psycopg
import pytest

from careeros_api.platform import rules_release
from careeros_api.platform.rules_release import RulesNotReleasedError, released_text
from tests.conftest import World
from tests.status.test_status_clocks import fresh_email
from tests.support.client import signed_in_client

RULES = Path(rules_release.__file__).resolve().parents[3] / "rules"
NOT_REVIEWED = "These work-status rules have not been reviewed by a lawyer yet."


def test_co_usr_04_the_shipped_work_status_rules_are_released() -> None:
    for name in rules_release.WORK_STATUS_FILES:
        assert released_text(RULES / name)  # its sha256 matches releases.json


def test_co_usr_04_a_changed_rules_file_is_refused(tmp_path: Path) -> None:
    for name in ("releases.json", "status_clocks.json"):
        shutil.copy(RULES / name, tmp_path / name)
    changed = tmp_path / "status_clocks.json"
    changed.write_text(changed.read_text().replace('"h1b_grace_days": 60', '"h1b_grace_days": 61'))
    with pytest.raises(RulesNotReleasedError, match=r"status_clocks\.json"):
        released_text(changed)


def test_co_usr_04_a_rules_file_with_no_release_is_refused(tmp_path: Path) -> None:
    shutil.copy(RULES / "releases.json", tmp_path / "releases.json")
    (tmp_path / "extra_rules.json").write_text("{}")
    with pytest.raises(RulesNotReleasedError, match=r"extra_rules\.json"):
        released_text(tmp_path / "extra_rules.json")


@pytest.mark.anyio
async def test_co_usr_04_the_person_is_told_until_a_lawyer_review_is_recorded(
    world: World, admin_db: str
) -> None:
    with signed_in_client(fresh_email()) as client:
        before = client.get("/api/v1/me/status").json()
    async with await psycopg.AsyncConnection.connect(admin_db) as conn:
        await conn.execute("SET ROLE careeros_owner")
        await rules_release.record_review(
            conn, "status_clocks.json", "A. Lawyer (fictional)", "reviewed", None
        )
        await conn.commit()
    with signed_in_client(fresh_email()) as client:
        after = client.get("/api/v1/me/status").json()
    with psycopg.connect(admin_db) as conn:
        logged = conn.execute(
            "SELECT count(*) FROM legal.legal_log WHERE action = 'rules.review'"
        ).fetchone()
        conn.execute("DELETE FROM legal.legal_log WHERE action = 'rules.review'")
        conn.execute("ALTER TABLE rules_release DISABLE TRIGGER rules_release_keep")
        conn.execute("DELETE FROM rules_release")  # the shared test database, not a person's data
        conn.execute("ALTER TABLE rules_release ENABLE TRIGGER rules_release_keep")

    assert NOT_REVIEWED in before["note"]
    assert NOT_REVIEWED not in after["note"]
    assert logged is not None
    assert logged[0] == 1


def test_co_usr_04_a_review_row_is_never_changed_or_deleted(admin_db: str) -> None:
    with psycopg.connect(admin_db) as conn:
        conn.execute("SET ROLE careeros_owner")
        conn.execute(
            "INSERT INTO rules_release (rules_file, rules_version, file_sha256, reviewer,"
            " legal_review_state) VALUES ('status_clocks.json', 'x', repeat('a', 64), 'R', "
            "'changes_needed')"
        )
        changes = (
            "UPDATE rules_release SET reviewer = 'S'",
            "DELETE FROM rules_release",
            "TRUNCATE rules_release",
        )
        for change in changes:
            with pytest.raises(psycopg.errors.RaiseException), conn.transaction():
                conn.execute(change)
        conn.rollback()
