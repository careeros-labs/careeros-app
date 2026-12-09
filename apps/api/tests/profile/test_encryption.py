"""Resumes and work status are stored encrypted with a key per person (book data.md §6).

The database is read as admin to prove what is really stored; people and files are fictional.
"""

import base64
import hashlib
import secrets
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool
from pydantic import SecretStr

from careeros_api.main import create_app
from careeros_api.platform import crypto
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.mail import MemoryMailer
from careeros_api.profile import service
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.support.client import signed_in_client
from tests.support.files import pdf_with_lines

pytestmark = pytest.mark.anyio

KEK = crypto.load_kek(Settings(data_key=DATA_KEY))
STATUS = {"work_status": "green_card", "work_status_consent": True}


def _me(client: TestClient) -> tuple[UUID, UUID]:
    me = client.get("/api/v1/me").json()
    return UUID(me["id"]), UUID(me["workspace_id"])


def _upload(client: TestClient, pdf: bytes) -> Any:
    return client.post("/api/v1/resumes", files={"file": ("cv.pdf", pdf, "application/pdf")})


def _lines(client: TestClient, resume_id: object) -> list[str]:
    found = client.get(f"/api/v1/resumes/{resume_id}/lines").json()["lines"]
    return [line["text"] for line in found]


def _profile(client: TestClient) -> tuple[str, str]:
    profile = client.post("/api/v1/profiles", json={"name": "Data roles"}).json()
    return profile["id"], f"/api/v1/profiles/{profile['id']}/preferences"


def test_h8_resume_and_work_status_round_trip_but_are_stored_encrypted(
    world: World, admin_db: str
) -> None:
    pdf = pdf_with_lines("Zanele Okafor", "Quantum Ledger Engineer")
    with signed_in_client("zara@example.com") as client:
        resume = _upload(client, pdf).json()
        again = _upload(client, pdf)
        lines = _lines(client, resume["id"])
        profile_id, url = _profile(client)
        client.put(url, json=STATUS)
        client.put(url, json=STATUS)
        prefs = client.get(url).json()
    assert (again.status_code, again.json()["id"]) == (200, resume["id"])
    assert lines == ["Zanele Okafor", "Quantum Ledger Engineer"]
    assert (prefs["work_status"], prefs["work_status_consent"]) == ("green_card", True)
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT body, text, body_enc, text_enc, sha256 FROM resumes WHERE id = %s",
            (resume["id"],),
        ).fetchone()
        facts = conn.execute(
            "SELECT key, version, value::text, value_enc FROM profile_facts WHERE profile_id = %s",
            (profile_id,),
        ).fetchall()
    assert row is not None
    body, text, body_enc, text_enc, mark = row
    assert (body, text) == (None, None)
    assert b"Zanele" not in body_enc
    assert b"Zanele" not in text_enc
    assert mark != hashlib.sha256(pdf).digest()  # a keyed mark, not a hash anyone can recompute
    stored = {key: (version, value, sealed) for key, version, value, sealed in facts}
    assert stored["pref.work_status"][:2] == (1, "null")  # saved twice, changed once
    assert stored["pref.work_status"][2] is not None
    assert stored["pref.work_status_consent"] == (1, "true", None)  # the dated OK stays readable
    assert all("green_card" not in value for _, _, value, _ in facts)
    assert all(b"green_card" not in sealed for _, _, _, sealed in facts if sealed)


def test_h8_a_value_moved_to_another_person_or_column_cannot_be_read(
    world: World, admin_db: str
) -> None:
    with signed_in_client("tomas@example.com") as tomas:
        theirs = _upload(tomas, pdf_with_lines("Tomas Rivera private line")).json()
    with signed_in_client("noor@example.com") as noor:
        mine = _upload(noor, pdf_with_lines("Noor Haddad")).json()
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE resumes SET text_enc = (SELECT text_enc FROM resumes WHERE id = %s)"
                " WHERE id = %s",
                (theirs["id"], mine["id"]),
            )
            with pytest.raises(crypto.UnreadableError):
                _lines(noor, mine["id"])
            conn.execute("UPDATE resumes SET text_enc = body_enc WHERE id = %s", (mine["id"],))
            with pytest.raises(crypto.UnreadableError):
                _lines(noor, mine["id"])


async def test_h8_a_wrong_master_key_refuses_to_start_and_never_gives_garbage(
    world: World, app_pool: AsyncConnectionPool
) -> None:
    with signed_in_client("kofi@example.com") as client:
        user_id, workspace_id = _me(client)
        assert _upload(client, pdf_with_lines("Kofi Mensah")).status_code == 201
    other = SecretStr(base64.b64encode(secrets.token_bytes(32)).decode())
    settings = Settings(
        env="dev",
        database_url=as_role("careeros_app"),
        secret_key=SecretStr("test-only-secret"),
        data_key=other,
    )
    with (
        pytest.raises(RuntimeError, match="CAREEROS_DATA_KEY"),
        TestClient(create_app(settings, MemoryMailer())),
    ):
        pass
    same_id_other_key = crypto.Kek(id=KEK.id, key=secrets.token_bytes(32))
    async with scoped_tx(app_pool, user_id=user_id, workspace_id=workspace_id) as conn:
        assert len(await crypto.data_key(conn, KEK, user_id)) == 32
        for wrong in (crypto.load_kek(Settings(data_key=other)), same_id_other_key):
            with pytest.raises(crypto.UnreadableError):
                await crypto.data_key(conn, wrong, user_id)


async def test_h8_encrypt_existing_converts_old_plain_rows_once(
    world: World, admin_db: str, app_pool: AsyncConnectionPool
) -> None:
    pdf = pdf_with_lines("Yuki Tanaka", "Legacy plain line")
    with signed_in_client("yuki@example.com") as client:
        user_id, workspace_id = _me(client)
        profile_id, url = _profile(client)
        # Rows exactly as the code before encryption wrote them.
        with psycopg.connect(admin_db, autocommit=True) as conn:
            found = conn.execute(
                "INSERT INTO resumes (workspace_id, user_id, filename, content_type, size_bytes,"
                " sha256, body, text, line_count) VALUES (%s, %s, 'old.pdf', 'application/pdf',"
                " %s, %s, %s, %s, 2) RETURNING id",
                (
                    workspace_id,
                    user_id,
                    len(pdf),
                    hashlib.sha256(pdf).digest(),
                    pdf,
                    "Yuki Tanaka\nLegacy plain line",
                ),
            ).fetchone()
            for key, value in (
                ("pref.work_status", "green_card"),
                ("pref.work_status_consent", True),
            ):
                conn.execute(
                    "INSERT INTO profile_facts (workspace_id, profile_id, key, value, source,"
                    " confirmed_at, version, changed_by) VALUES (%s, %s, %s, %s, 'user', now(), 1,"
                    " %s)",
                    (workspace_id, profile_id, key, Jsonb(value), user_id),
                )
        assert found is not None
        resume_id = found[0]
        before = (_lines(client, resume_id), client.get(url).json()["work_status"])
        duplicate = _upload(client, pdf)
        first = await service.encrypt_existing(app_pool, KEK)
        second = await service.encrypt_existing(app_pool, KEK)
        after = (_lines(client, resume_id), client.get(url).json()["work_status"])
        duplicate_after = _upload(client, pdf)
    assert before == after == (["Yuki Tanaka", "Legacy plain line"], "green_card")
    assert (duplicate.status_code, duplicate.json()["id"]) == (200, str(resume_id))
    assert (duplicate_after.status_code, duplicate_after.json()["id"]) == (200, str(resume_id))
    assert (first, second) == ((1, 1), (0, 0))
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT body, text, body_enc IS NOT NULL, text_enc IS NOT NULL, sha256 FROM resumes"
            " WHERE id = %s",
            (resume_id,),
        ).fetchone()
        status = conn.execute(
            "SELECT value::text, value_enc IS NOT NULL FROM profile_facts"
            " WHERE profile_id = %s AND key = 'pref.work_status'",
            (profile_id,),
        ).fetchall()
    assert row is not None
    assert row[:4] == (None, None, True, True)
    assert row[4] != hashlib.sha256(pdf).digest()
    assert status == [("null", True)]


async def test_h8_shredding_a_key_makes_only_that_persons_data_unreadable(
    world: World, admin_db: str, app_pool: AsyncConnectionPool
) -> None:
    with signed_in_client("amara@example.com") as amara:
        kept = _upload(amara, pdf_with_lines("Amara Obi")).json()
    with signed_in_client("bodhi@example.com") as bodhi:
        user_id, _ = _me(bodhi)
        theirs = _upload(bodhi, pdf_with_lines("Bodhi Sharma")).json()
        _, url = _profile(bodhi)
        bodhi.put(url, json=STATUS)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):  # the app may never swap a key
        async with scoped_tx(app_pool, user_id=user_id, workspace_id=None) as conn:
            await conn.execute(
                "UPDATE user_keys SET dek_wrapped = '\\x00' WHERE user_id = %s", (user_id,)
            )
    async with scoped_tx(app_pool, user_id=user_id, workspace_id=None) as conn:
        assert await crypto.shred(conn, user_id) is True
    with signed_in_client("bodhi@example.com") as bodhi:
        for read in (lambda: _lines(bodhi, theirs["id"]), lambda: bodhi.get(url)):
            with pytest.raises(crypto.KeyDestroyedError):
                read()
        with pytest.raises(crypto.KeyDestroyedError):  # never a fresh key after shredding
            _upload(bodhi, pdf_with_lines("Bodhi Sharma again"))
    with signed_in_client("amara@example.com") as amara:
        assert _lines(amara, kept["id"]) == ["Amara Obi"]
    with psycopg.connect(admin_db) as conn:
        key = conn.execute(
            "SELECT dek_wrapped, destroyed_at IS NOT NULL FROM user_keys WHERE user_id = %s",
            (user_id,),
        ).fetchone()
    assert key == (None, True)


async def test_security_withdrawing_consent_deletes_the_status_history(
    world: World, admin_db: str, app_pool: AsyncConnectionPool
) -> None:
    with signed_in_client("lucia@example.com") as client:
        user_id, workspace_id = _me(client)
        profile_id, url = _profile(client)
        client.put(url, json={"skills": ["SQL"]} | STATUS)
        client.put(url, json={"skills": ["SQL", "Spark"], **STATUS, "work_status": "h1b"})
        withdrawn = client.put(url, json={"skills": ["SQL", "Spark"]})
        read = client.get(url).json()
    assert withdrawn.status_code == 200
    assert (read["work_status"], read["work_status_consent"]) == (None, False)
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT key, version, value::text, value_enc FROM profile_facts WHERE profile_id = %s",
            (profile_id,),
        ).fetchall()
    status_rows = {(k, v, value, sealed) for k, v, value, sealed in rows if "work_status" in k}
    assert status_rows == {
        ("pref.work_status", 1, "null", None),
        ("pref.work_status_consent", 1, "false", None),
    }
    assert max(v for k, v, _, _ in rows if k == "pref.skills") == 2  # other history is kept
    async with scoped_tx(app_pool, user_id=user_id, workspace_id=workspace_id) as conn:
        cur = await conn.execute(
            "DELETE FROM profile_facts WHERE profile_id = %s AND key = 'pref.skills'",
            (profile_id,),
        )
        assert cur.rowcount == 0  # the app may delete only the two work-status keys
