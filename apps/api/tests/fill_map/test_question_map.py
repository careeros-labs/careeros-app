"""CO-APP-14 shared question map: a person confirms that a form question (ATS, field path, hash of
its words) takes one of their answer KEYS, never an answer. Their own confirmations apply to them;
everyone else gets a mapping only once 10 different people confirmed it (pooled.MIN_PEOPLE).
Every person here is made up."""

import json
from datetime import UTC, datetime
from uuid import uuid7

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.account.service import build_export
from careeros_api.identity import Principal
from careeros_api.insights.pooled import MIN_PEOPLE
from careeros_api.platform import crypto
from careeros_api.platform.db import scoped_tx
from careeros_api.profile.answers import KEYS
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY
from tests.support.client import signed_in_client

# Every test needs the shared throwaway database (made by the world fixture).
pytestmark = pytest.mark.usefixtures("world")

URL = "/api/v1/fill/question-map"
KEK = crypto.load_kek(Settings(data_key=DATA_KEY))


def email() -> str:
    return f"filler.{uuid7().hex[-10:]}@example.com"


def question(path: str, answer_key: str = "firstName") -> dict[str, str]:
    return {
        "ats": "lever",
        "field_path": path,
        "question_hash": "abcd1234",
        "answer_key": answer_key,
    }


def others_confirm(admin_db: str, path: str, answer_key: str, people: int) -> list[object]:
    """`people` other made-up people, each in their own workspace, confirm the same mapping;
    returns their user ids."""
    ids = []
    with psycopg.connect(admin_db, autocommit=True) as conn:
        for _ in range(people):
            ws = conn.execute(
                "INSERT INTO workspaces (kind, name) VALUES ('personal', 'P') RETURNING id"
            ).fetchone()
            user = conn.execute(
                "INSERT INTO users (email, name) VALUES (%s, 'x') RETURNING id", (email(),)
            ).fetchone()
            assert ws is not None
            assert user is not None
            conn.execute(
                "INSERT INTO question_confirmations (workspace_id, user_id, ats, field_path,"
                " question_hash, answer_key) VALUES (%s, %s, 'lever', %s, 'abcd1234', %s)",
                (ws[0], user[0], path, answer_key),
            )
            ids.append(user[0])
    return ids


def test_co_app_14_a_confirmation_is_the_persons_own_and_read_back() -> None:
    path = f"q_{uuid7().hex[-6:]}"
    with signed_in_client(email()) as client:
        saved = client.put(URL, json=question(path))
        mine = client.get(URL, params={"ats": "lever"}).json()["items"]
    with signed_in_client(email()) as other:
        theirs = other.get(URL, params={"ats": "lever"}).json()["items"]
    assert saved.status_code == 204, saved.text
    assert {
        "field_path": path,
        "question_hash": "abcd1234",
        "answer_key": "firstName",
        "source": "you",
    } in mine
    assert all(i["field_path"] != path for i in theirs)


@pytest.mark.parametrize(
    "answer_key", ["Ravi Kumar", "ravi@example.com", "favourite_food", "", "x" * 70]
)
def test_co_app_14_only_a_known_answer_key_is_kept_never_an_answer(answer_key: str) -> None:
    with signed_in_client(email()) as client:
        refused = client.put(URL, json=question("q_1", answer_key))
    assert refused.status_code == 422, refused.text


def test_co_app_14_learned_and_bank_keys_are_kept() -> None:
    with signed_in_client(email()) as client:
        for key in ("notice_period", "years_with_python", "q_0123456789abcdef", "currentCompany"):
            assert client.put(URL, json=question(f"q_{key}", key)).status_code == 204, key


def test_co_app_14_a_shared_mapping_needs_ten_different_people(admin_db: str) -> None:
    path = f"q_{uuid7().hex[-6:]}"
    assert MIN_PEOPLE == 10
    others_confirm(admin_db, path, "currentCompany", MIN_PEOPLE - 1)
    with signed_in_client(email()) as client:
        nine = client.get(URL, params={"ats": "lever"}).json()["items"]
    others_confirm(admin_db, path, "currentCompany", 1)
    with signed_in_client(email()) as client:
        ten = client.get(URL, params={"ats": "lever"}).json()["items"]
    assert all(i["field_path"] != path for i in nine)
    shared = {"field_path": path, "question_hash": "abcd1234", "answer_key": "currentCompany"}
    assert shared | {"source": "people"} in ten


def test_co_app_14_your_own_wins_and_a_tie_gives_nothing(admin_db: str) -> None:
    mine, tie = f"q_{uuid7().hex[-6:]}", f"q_{uuid7().hex[-6:]}"
    others_confirm(admin_db, mine, "currentCompany", MIN_PEOPLE)
    others_confirm(admin_db, tie, "city", MIN_PEOPLE)
    others_confirm(admin_db, tie, "state", MIN_PEOPLE)
    with signed_in_client(email()) as client:
        client.put(URL, json=question(mine, "currentTitle"))
        items = client.get(URL, params={"ats": "lever"}).json()["items"]
    found = {i["field_path"]: (i["answer_key"], i["source"]) for i in items}
    assert found[mine] == ("currentTitle", "you")
    assert tie not in found


@pytest.mark.anyio
async def test_co_app_14_confirmations_are_in_download_everything(
    app_pool: AsyncConnectionPool, admin_db: str
) -> None:
    person = email()
    with signed_in_client(person) as client:
        client.put(URL, json=question("q_export", "lastName"))
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT u.id, m.workspace_id FROM users u JOIN memberships m ON m.user_id = u.id"
            " WHERE u.email = %s",
            (person,),
        ).fetchone()
    assert row is not None
    data = json.loads(
        await build_export(app_pool, KEK, Principal(row[0], row[1], b""), datetime.now(UTC))
    )
    assert {
        "ats": "lever",
        "field_path": "q_export",
        "question_hash": "abcd1234",
        "answer_key": "lastName",
    } in [
        {k: c[k] for k in ("ats", "field_path", "question_hash", "answer_key")}
        for c in data["fill"]["question_map"]
    ]


@pytest.mark.anyio
async def test_co_app_14_the_app_never_reads_another_persons_confirmations(
    app_pool: AsyncConnectionPool, admin_db: str
) -> None:
    path = f"q_{uuid7().hex[-6:]}"
    others_confirm(admin_db, path, "firstName", 3)
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT u.id, m.workspace_id FROM users u JOIN memberships m ON m.user_id = u.id"
            " LIMIT 1"
        ).fetchone()
    assert row is not None
    async with scoped_tx(app_pool, user_id=row[0], workspace_id=row[1]) as conn:
        seen = await (
            await conn.execute(
                "SELECT count(*) FROM question_confirmations WHERE field_path = %s", (path,)
            )
        ).fetchone()
    assert seen == (0,)


def test_co_app_14_the_shared_function_is_narrow(admin_db: str) -> None:
    path = f"q_{uuid7().hex[-6:]}"
    others_confirm(admin_db, path, "city", MIN_PEOPLE - 1)
    with psycopg.connect(admin_db) as conn:
        cur = conn.execute("SELECT * FROM question_map_shared('lever', %s)", (MIN_PEOPLE,))
        rows = cur.fetchall()
        columns = [d.name for d in cur.description or []]
        others_confirm(admin_db, path, "city", 1)  # now 10 people
        lowered = conn.execute("SELECT * FROM question_map_shared('lever', 2)").fetchall()
        config, owner = conn.execute(
            "SELECT proconfig, pg_get_userbyid(proowner) FROM pg_proc"
            " WHERE proname = 'question_map_shared'"
        ).fetchone() or (None, None)
    # Counts only, never ids; never a row below MIN_PEOPLE; its search_path is pinned.
    assert columns == ["field_path", "question_hash", "answer_key", "people"]
    assert all(r[3] >= MIN_PEOPLE for r in rows)
    assert all(r[0] != path for r in rows)
    assert lowered == []  # a caller can never ask for fewer than 10 people
    assert config == ["search_path=public, pg_temp"]
    assert owner == "careeros_pooled"


SHARING = "/api/v1/fill/question-map/sharing"
DISCLOSURE = (
    "Help others fill forms: share which saved-answer KEY fits a form question (never your"
    " answers; counted only when 10+ people agree)"
)


def shared_paths() -> set[str]:
    with signed_in_client(email()) as client:
        items = client.get(URL, params={"ats": "lever"}).json()["items"]
    return {i["field_path"] for i in items if i["source"] == "people"}


def test_co_app_14_sharing_is_on_by_default_with_its_disclosure_and_can_be_turned_off() -> None:
    with signed_in_client(email()) as client:
        first = client.get(SHARING).json()
        off = client.put(SHARING, json={"share": False})
        after = client.get(SHARING).json()
    assert first == {"share": True, "disclosure": DISCLOSURE}
    assert off.status_code == 200, off.text
    assert after == {"share": False, "disclosure": DISCLOSURE}


def test_co_app_14_a_person_who_turned_sharing_off_is_never_counted(admin_db: str) -> None:
    path = f"q_{uuid7().hex[-6:]}"
    people = others_confirm(admin_db, path, "currentCompany", MIN_PEOPLE)
    assert path in shared_paths()
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE users SET settings = settings || '{\"share_fill_keys\": false}' WHERE id = %s",
            (people[0],),
        )
    assert path not in shared_paths()  # 9 left: below 10, so nobody gets it


def test_co_app_14_legal_keys_are_never_shared_but_stay_yours(admin_db: str) -> None:
    path = f"q_{uuid7().hex[-6:]}"
    others_confirm(admin_db, path, "us_citizen", MIN_PEOPLE)
    assert path not in shared_paths()
    with signed_in_client(email()) as client:
        client.put(URL, json=question(path, "sponsorship"))
        mine = client.get(URL, params={"ats": "lever"}).json()["items"]
    assert {(i["field_path"], i["answer_key"], i["source"]) for i in mine} >= {
        (path, "sponsorship", "you")
    }


def test_co_app_14_the_function_itself_never_returns_a_legal_or_eeo_key(admin_db: str) -> None:
    # Defense in depth: any caller of question_map_shared, not only this service.
    legal = sorted(k for k, (_, is_legal) in KEYS.items() if is_legal)
    paths = {key: f"q_{uuid7().hex[-6:]}" for key in legal}
    for key, path in paths.items():
        others_confirm(admin_db, path, key, MIN_PEOPLE)
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT * FROM question_map_shared('lever', %s)", (MIN_PEOPLE,)
        ).fetchall()
    assert not {r[0] for r in rows} & set(paths.values())
    assert all(not r[2].startswith("eeo_") for r in rows)


def test_co_app_14_an_odd_setting_value_never_breaks_the_map(admin_db: str) -> None:
    path = f"q_{uuid7().hex[-6:]}"
    people = others_confirm(admin_db, path, "currentCompany", MIN_PEOPLE)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE users SET settings = settings || %s::jsonb WHERE id = %s",
            ('{"share_fill_keys": "maybe"}', people[0]),
        )
    assert path in shared_paths()  # on unless exactly false; and no error for anyone


SWITCHES = "/api/v1/fill/question-map/switches"


def test_co_prof_07_fill_switches_default_to_fill_and_are_saved_per_person() -> None:
    with signed_in_client(email()) as client:
        first = client.get(SWITCHES).json()
        saved = client.put(SWITCHES, json={"switches": {"phone": "ask", "linkedin": "never"}})
        after = client.get(SWITCHES).json()
        answer = client.put(SWITCHES, json={"switches": {"phone": "ravi@example.com"}})
        unknown = client.put(SWITCHES, json={"switches": {"password": "never"}})
    with signed_in_client(email()) as other:
        theirs = other.get(SWITCHES).json()
    assert first == {"switches": {}}
    assert saved.status_code == 200, saved.text
    assert after == {"switches": {"phone": "ask", "linkedin": "never"}}
    assert answer.status_code == 422
    assert unknown.status_code == 422
    assert theirs == {"switches": {}}
