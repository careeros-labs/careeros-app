"""Contact details are stored sealed; the extension reads a fill snapshot with a fill:read token.

The database is read as admin to prove what is really stored. Every person here is fictional.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.conftest import World
from tests.identity.test_extension_sign_in import REDIRECT, as_extension, code_for, exchange
from tests.support.client import signed_in_client

SNAPSHOT = "/api/v1/profiles/default/fill-snapshot"
CONTACT: dict[str, Any] = {
    "first_name": "Ravi",
    "last_name": "Kumar",
    "phone": "(312) 555-0142",
    "phone_consent": True,
    "city": "Springfield",
    "state": "IL",
    "country": "United States",
    "linkedin_url": "https://www.linkedin.com/in/ravi-kumar-example",
    "github_url": "https://github.com/ravi-kumar-example",
    "website_url": "https://ravi-kumar.example.com/",
    "years_experience": 7,
    "current_title": "Data Engineer",
    "current_company": "Northwind Example Corp",
}
PHONE_KEYS = ("contact.phone", "contact.phone_consent")
SNAPSHOT_KEYS = {
    "first_name",
    "last_name",
    "full_name",
    "email",
    "phone",
    "city",
    "state",
    "country",
    "linkedin_url",
    "github_url",
    "website_url",
    "years_experience",
    "current_title",
    "current_company",
    "rate_expectation",
}


@contextmanager
def person(email: str) -> Iterator[TestClient]:
    with signed_in_client(email, extension_redirects=REDIRECT) as client:
        yield client


def new_profile(client: TestClient, name: str = "Data roles") -> str:
    profile_id: str = client.post("/api/v1/profiles", json={"name": name}).json()["id"]
    return profile_id


def contact_url(profile_id: str) -> str:
    return f"/api/v1/profiles/{profile_id}/contact"


def bearer(client: TestClient, scope: str) -> dict[str, str]:
    """A token as the extension gets one; the client has no cookies afterwards."""
    code = code_for(client, scope=scope)
    as_extension(client)
    return {"Authorization": f"Bearer {exchange(client, code).json()['access_token']}"}


def facts(admin_db: str, profile_id: str) -> list[tuple[str, int, str, bytes | None]]:
    with psycopg.connect(admin_db) as conn:
        return conn.execute(
            "SELECT key, version, value::text, value_enc FROM profile_facts"
            " WHERE profile_id = %s AND key LIKE 'contact.%%' ORDER BY key, version",
            (profile_id,),
        ).fetchall()


def test_co_prof_contact_round_trips_and_every_value_is_sealed(world: World, admin_db: str) -> None:
    with person("ravi.contact@example.com") as client:
        profile_id = new_profile(client)
        saved = client.put(contact_url(profile_id), json=CONTACT | {"city": "  Springfield  "})
        again = client.put(contact_url(profile_id), json=CONTACT)
        read = client.get(contact_url(profile_id))
    assert (saved.status_code, again.status_code, read.status_code) == (200, 200, 200)
    assert saved.json() == CONTACT  # trimmed
    assert read.json() == CONTACT
    stored = facts(admin_db, profile_id)
    assert {key for key, *_ in stored} == {f"contact.{name}" for name in CONTACT}
    assert all(version == 1 for _, version, _, _ in stored)  # saved twice, changed once
    assert all(value == "null" and sealed for _, _, value, sealed in stored)
    for secret in ("Ravi", "Kumar", "555-0142", "ravi-kumar-example", "Northwind", "Springfield"):
        assert all(secret.encode() not in sealed for *_, sealed in stored if sealed)


def test_co_prof_contact_is_empty_before_anything_is_saved(world: World) -> None:
    with person("ravi.contact@example.com") as client:
        read = client.get(contact_url(new_profile(client)))
    assert read.status_code == 200
    assert read.json() == {name: None for name in CONTACT} | {"phone_consent": False}


def test_security_phone_needs_consent_in_the_same_request(world: World, admin_db: str) -> None:
    with person("ravi.contact@example.com") as client:
        profile_id = new_profile(client)
        refused = client.put(contact_url(profile_id), json=CONTACT | {"phone_consent": False})
        missing = client.put(contact_url(profile_id), json={"phone": "555-0143"})
    for response in (refused, missing):
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "consent_required"
        assert response.json()["error"]["details"] == {"field": "phone_consent"}
    assert facts(admin_db, profile_id) == []  # nothing at all was stored


def test_security_removing_the_phone_deletes_every_earlier_version(
    world: World, admin_db: str
) -> None:
    with person("ravi.contact@example.com") as client:
        profile_id = new_profile(client)
        client.put(contact_url(profile_id), json=CONTACT)
        client.put(contact_url(profile_id), json=CONTACT | {"phone": "(312) 555-0144"})
        before = facts(admin_db, profile_id)
        removed = client.put(contact_url(profile_id), json=CONTACT | {"phone": None})
        after = facts(admin_db, profile_id)
        read = client.get(contact_url(profile_id)).json()
    assert [v for key, v, _, _ in before if key == "contact.phone"] == [1, 2]
    assert removed.status_code == 200
    assert read["phone"] is None
    phone_rows = [(v, value, sealed) for key, v, value, sealed in after if key == "contact.phone"]
    assert phone_rows == [(1, "null", None)]  # only the "no phone" version is left
    kept = {key: v for key, v, _, _ in after if key not in PHONE_KEYS}
    assert kept == {f"contact.{n}": 1 for n in CONTACT if f"contact.{n}" not in PHONE_KEYS}


@pytest.mark.parametrize(
    ("field", "url"),
    [
        ("website_url", "javascript:alert(1)"),
        ("website_url", "http://127.0.0.1/admin"),
        ("website_url", "http://10.0.0.5/"),
        ("website_url", "https://localhost/me"),
        ("website_url", "ftp://ravi-kumar.example.com/"),
        ("linkedin_url", "https://ravi-kumar.example.com/in/ravi"),
        ("linkedin_url", "https://linkedin.com.evil.example/in/ravi"),
        ("github_url", "https://gitlab.com/ravi-kumar-example"),
        ("linkedin_url", "https://evil.com\\.linkedin.com/in/ravi"),
        ("linkedin_url", "https://evil.com%2elinkedin.com/in/ravi"),
        ("linkedin_url", "https://linkedin.com@evil.com/in/ravi"),
        ("linkedin_url", "https://EVIL.com\\.LinkedIn.com/in/ravi"),
    ],
)
def test_security_contact_links_must_be_public_and_on_the_right_site(
    world: World, admin_db: str, field: str, url: str
) -> None:
    with person("ravi.contact@example.com") as client:
        profile_id = new_profile(client)
        response = client.put(contact_url(profile_id), json={field: url})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "url_not_allowed"
    assert response.json()["error"]["details"]["field"] == field
    assert facts(admin_db, profile_id) == []


def test_co_prof_contact_refuses_odd_values(world: World) -> None:
    with person("ravi.contact@example.com") as client:
        url = contact_url(new_profile(client))
        answers = [
            client.put(url, json={"years_experience": 61}),
            client.put(url, json={"years_experience": -1}),
            client.put(url, json={"first_name": "R" * 101}),
            client.put(url, json={"phone": "call me maybe", "phone_consent": True}),
            client.put(url, json={"email": "ravi@example.com"}),  # the sign-in address, not here
        ]
    assert [a.status_code for a in answers] == [422] * 5


def test_co_prof_contact_of_another_workspace_is_not_found(world: World) -> None:
    with person("meera.contact@example.com") as meera:
        theirs = new_profile(meera)
        meera.put(contact_url(theirs), json=CONTACT | {"first_name": "Meera"})
    with person("ravi.contact@example.com") as ravi:
        read = ravi.get(contact_url(theirs))
        write = ravi.put(contact_url(theirs), json={"first_name": "Ravi"})
    assert (read.status_code, write.status_code) == (404, 404)


def test_co_app_02_fill_snapshot_with_the_web_session(world: World, admin_db: str) -> None:
    with person("ravi.snapshot@example.com") as client:
        profile_id = new_profile(client)
        new_profile(client, "Second, not default")
        client.put(contact_url(profile_id), json=CONTACT)
        client.put(
            f"/api/v1/profiles/{profile_id}/preferences",
            json={
                "titles": ["Quantum Ledger Analyst"],
                "rate_floors": [
                    {"tax_term": "w2", "amount": "60", "currency": "USD", "period": "hour"},
                    {"tax_term": "c2c", "amount": "75.5", "currency": "USD", "period": "hour"},
                ],
                "work_status": "green_card",
                "work_status_consent": True,
            },
        )
        response = client.get(SNAPSHOT)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert set(body) == SNAPSHOT_KEYS
    assert body == {
        **{name: value for name, value in CONTACT.items() if name != "phone_consent"},
        "full_name": "Ravi Kumar",
        "email": "ravi.snapshot@example.com",
        "rate_expectation": {
            "amount": "75.5",
            "currency": "USD",
            "period": "hour",
            "tax_term": "c2c",
        },
    }
    for never in ("work_status", "consent", "green_card", "Quantum", "titles"):
        assert never not in response.text


def test_co_app_02_fill_snapshot_with_a_fill_read_token(world: World) -> None:
    with person("ravi.token@example.com") as client:
        client.put(contact_url(new_profile(client)), json=CONTACT)
        headers = bearer(client, "fill:read")
        response = client.get(SNAPSHOT, headers=headers)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert (response.json()["phone"], response.json()["email"]) == (
        "(312) 555-0142",
        "ravi.token@example.com",
    )
    assert response.json()["rate_expectation"] is None


def test_co_app_02_fill_snapshot_refuses_other_scopes_and_strangers(world: World) -> None:
    with person("ravi.token@example.com") as client:
        save_only = client.get(SNAPSHOT, headers=bearer(client, "jobs:save"))
        nobody = client.get(SNAPSHOT)
        broken = client.get(SNAPSHOT, headers={"Authorization": "Bearer not-a-token"})
    assert (save_only.status_code, save_only.json()["error"]["code"]) == (403, "insufficient_scope")
    assert save_only.headers["www-authenticate"] == (
        'Bearer error="insufficient_scope", scope="fill:read"'
    )
    assert (nobody.status_code, nobody.json()["error"]["code"]) == (401, "unauthenticated")
    assert broken.status_code == 401


def test_co_app_02_fill_snapshot_never_shows_another_workspace(world: World) -> None:
    with person("meera.snapshot@example.com") as meera:
        meera.put(contact_url(new_profile(meera)), json=CONTACT | {"first_name": "Meera"})
    with person("ravi.alone@example.com") as ravi:
        response = ravi.get(SNAPSHOT)
    assert response.status_code == 200
    assert response.json() == {name: None for name in SNAPSHOT_KEYS} | {
        "email": "ravi.alone@example.com"
    }


def test_co_app_02_full_name_falls_back_to_the_account_name(world: World, admin_db: str) -> None:
    with person("meera.name@example.com") as client:
        client.put(contact_url(new_profile(client)), json={"first_name": "Meera"})
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE users SET name = 'Meera Iyer' WHERE email = %s", ("meera.name@example.com",)
            )
        body = client.get(SNAPSHOT).json()
    assert (body["first_name"], body["last_name"], body["full_name"]) == (
        "Meera",
        None,
        "Meera Iyer",
    )


def test_co_prof_01_linkedin_and_github_links_are_saved_as_https(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        profile = client.post("/api/v1/profiles", json={"name": "Links"}).json()
        url = f"/api/v1/profiles/{profile['id']}/contact"
        saved = client.put(
            url,
            json={
                "linkedin_url": "http://www.linkedin.com/in/ravi-example",
                "github_url": "HTTP://github.com/ravi-example",
                "website_url": "http://ravi.example.com/",
            },
        ).json()
        read = client.get(url).json()
    assert (
        saved["linkedin_url"] == read["linkedin_url"] == "https://www.linkedin.com/in/ravi-example"
    )
    assert read["github_url"] == "https://github.com/ravi-example"
    assert read["website_url"] == "http://ravi.example.com/"  # any site: kept as given
