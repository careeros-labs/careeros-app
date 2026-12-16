"""Profiles, preferences kept as versioned facts, and resume uploads."""

import psycopg
import pytest

from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.files import (
    billion_laughs_docx,
    broken_docx,
    docx_with,
    entity_docx,
    flate_bomb_pdf,
    lying_size_docx,
    pdf_with_lines,
    zip_bomb,
)

pytestmark = pytest.mark.anyio

PREFS = {
    "titles": ["Data Engineer", "Analytics Engineer"],
    "places": ["Dallas, TX"],
    "workplace": "remote_preferred",
    "employment_types": ["contract"],
    "tax_terms": ["c2c", "w2"],
    "rate_floors": [
        {"tax_term": "c2c", "amount": "70.00", "currency": "USD", "period": "hour"},
        {"tax_term": "w2", "amount": "60.00", "currency": "USD", "period": "hour"},
    ],
    "skills": ["Python", "Spark", "SQL"],
    "industries": ["Banking", "Health care"],
    "company_types": ["employer", "consulting"],
    "level_floor": "mid_level",
    "level_ceiling": "senior",
}


def test_co_prof_04_first_profile_is_the_default(world: World) -> None:
    with signed_in_client("lina@example.com") as client:
        first = client.post("/api/v1/profiles", json={"name": "Data roles"}).json()
        second = client.post("/api/v1/profiles", json={"name": "Analyst roles"}).json()
        listed = client.get("/api/v1/profiles").json()
    assert (first["is_default"], second["is_default"]) == (True, False)
    assert [p["name"] for p in listed] == ["Data roles", "Analyst roles"]


def test_co_prof_04_a_profile_can_be_renamed(world: World) -> None:
    with signed_in_client("lina@example.com") as client:
        profile = client.post("/api/v1/profiles", json={"name": "My profile"}).json()
        renamed = client.patch(f"/api/v1/profiles/{profile['id']}", json={"name": "Data roles"})
        empty = client.patch(f"/api/v1/profiles/{profile['id']}", json={"name": "  "})
    with signed_in_client("meera@example.com") as other:
        theirs = other.patch(f"/api/v1/profiles/{profile['id']}", json={"name": "Taken"})
    assert (renamed.status_code, renamed.json()["name"]) == (200, "Data roles")
    assert renamed.json()["is_default"] == profile["is_default"]
    assert (empty.status_code, theirs.status_code) == (422, 404)


def test_co_prof_05_preferences_round_trip_and_keep_history(world: World, admin_db: str) -> None:
    with signed_in_client("ravi@example.com") as client:
        profile = client.post("/api/v1/profiles", json={"name": "Contract data"}).json()
        url = f"/api/v1/profiles/{profile['id']}/preferences"
        saved = client.put(url, json=PREFS)
        changed = client.put(url, json=PREFS | {"skills": ["Python", "Kafka"]})
        read = client.get(url).json()
    assert saved.status_code == 200
    assert changed.json()["skills"] == ["Python", "Kafka"]
    assert read["rate_floors"][0] == {
        "tax_term": "c2c",
        "amount": "70.00",
        "currency": "USD",
        "period": "hour",
    }
    assert read["workplace"] == "remote_preferred"
    assert (read["level_floor"], read["level_ceiling"]) == ("mid_level", "senior")
    assert (read["industries"], read["company_types"]) == (
        ["Banking", "Health care"],
        ["employer", "consulting"],
    )
    with psycopg.connect(admin_db) as conn:
        versions: dict[str, int] = dict(
            conn.execute(
                "SELECT key, max(version) FROM profile_facts WHERE profile_id = %s GROUP BY key",
                (profile["id"],),
            ).fetchall()
        )
    assert versions["pref.skills"] == 2
    assert versions["pref.titles"] == 1


@pytest.mark.parametrize(
    "bad",
    [
        {
            "rate_floors": [
                {"tax_term": "c2c", "amount": "70.555", "currency": "USD", "period": "hour"}
            ]
        },
        {"rate_floors": [{"tax_term": "c2c", "amount": "-5", "currency": "USD", "period": "hour"}]},
        {"rate_floors": [{"tax_term": "c2c", "amount": "70", "currency": "usd", "period": "hour"}]},
        {
            "rate_floors": [
                {"tax_term": "corp", "amount": "70", "currency": "USD", "period": "hour"}
            ]
        },
        {
            "rate_floors": [
                {"tax_term": "w2", "amount": "60", "currency": "USD", "period": "hour"},
                {"tax_term": "w2", "amount": "65", "currency": "USD", "period": "hour"},
            ]
        },
        {"workplace": "anywhere"},
        {"surprise": 1},
        {"level_floor": "senior", "level_ceiling": "junior"},
        {"level_floor": "manager"},
        {"level_ceiling": "unknown"},
    ],
)
def test_co_prof_05_bad_preferences_are_refused(world: World, bad: dict[str, object]) -> None:
    with signed_in_client("ravi@example.com") as client:
        profile = client.post("/api/v1/profiles", json={"name": "Checks"}).json()
        response = client.put(f"/api/v1/profiles/{profile['id']}/preferences", json=bad)
    assert response.status_code == 422


def test_h7_another_users_profile_is_not_found(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        profile = ravi.post("/api/v1/profiles", json={"name": "Private"}).json()
    with signed_in_client("meera@example.com") as meera:
        url = f"/api/v1/profiles/{profile['id']}/preferences"
        assert meera.get(url).status_code == 404
        assert meera.put(url, json=PREFS).status_code == 404


def test_co_prof_01_a_pdf_becomes_numbered_lines_once(world: World) -> None:
    pdf = pdf_with_lines("Ravi Kumar", "Senior Data Engineer", "Python Spark SQL")
    with signed_in_client("ravi@example.com") as client:
        first = client.post("/api/v1/resumes", files={"file": ("ravi.pdf", pdf, "application/pdf")})
        again = client.post("/api/v1/resumes", files={"file": ("copy.pdf", pdf, "application/pdf")})
        lines = client.get(f"/api/v1/resumes/{first.json()['id']}/lines").json()["lines"]
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["id"] == again.json()["id"]
    assert (first.json()["already_uploaded"], again.json()["already_uploaded"]) == (False, True)
    assert first.json()["scanned"] is False
    assert lines == [
        {"n": 1, "text": "Ravi Kumar"},
        {"n": 2, "text": "Senior Data Engineer"},
        {"n": 3, "text": "Python Spark SQL"},
    ]


def test_co_prof_01_a_docx_keeps_paragraphs_and_tables(world: World) -> None:
    body = docx_with(["Meera Shah", "Business Analyst"], [["Skill", "Years"], ["SQL", "6"]])
    with signed_in_client("meera@example.com") as client:
        resume = client.post(
            "/api/v1/resumes", files={"file": ("meera.docx", body, "application/octet-stream")}
        ).json()
        lines = client.get(f"/api/v1/resumes/{resume['id']}/lines").json()["lines"]
    assert [line["text"] for line in lines] == [
        "Meera Shah",
        "Business Analyst",
        "Skill | Years",
        "SQL | 6",
    ]


def test_co_parse_06_a_scanned_pdf_gives_no_guessed_lines(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        resume = client.post(
            "/api/v1/resumes", files={"file": ("scan.pdf", pdf_with_lines(), "application/pdf")}
        ).json()
    assert resume["scanned"] is True
    assert resume["line_count"] == 0


@pytest.mark.parametrize(
    ("name", "body", "status"),
    [
        ("notes.txt", b"just text", 415),
        ("fake.pdf", b"<html>not a pdf</html>", 415),
        ("bomb.docx", zip_bomb(), 413),
        ("huge.pdf", b"%PDF-" + b"0" * 10_000_001, 413),
        ("broken.docx", broken_docx(), 415),
        ("laughs.docx", billion_laughs_docx(), 415),
        ("lying.docx", lying_size_docx(), 415),
        ("bomb.pdf", flate_bomb_pdf(), 415),
    ],
)
def test_co_prof_01_only_safe_pdf_and_docx_files_are_read(
    world: World, name: str, body: bytes, status: int
) -> None:
    with signed_in_client("ravi@example.com") as client:
        response = client.post("/api/v1/resumes", files={"file": (name, body, "application/pdf")})
    assert response.status_code == status


def test_h7_another_users_resume_is_not_found(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        resume = ravi.post(
            "/api/v1/resumes",
            files={"file": ("r.pdf", pdf_with_lines("Private line"), "application/pdf")},
        ).json()
    with signed_in_client("meera@example.com") as meera:
        assert meera.get(f"/api/v1/resumes/{resume['id']}/lines").status_code == 404
        assert resume["id"] not in [r["id"] for r in meera.get("/api/v1/resumes").json()]


def test_co_prof_01_xml_entities_are_ignored_never_expanded(world: World) -> None:
    """Do not "fix" the missing text by turning entity expansion on: that opens XXE attacks."""
    with signed_in_client("ravi@example.com") as client:
        resume = client.post(
            "/api/v1/resumes", files={"file": ("e.docx", entity_docx(), "application/pdf")}
        ).json()
        lines = client.get(f"/api/v1/resumes/{resume['id']}/lines").json()["lines"]
    assert "SECRET" not in " ".join(line["text"] for line in lines)


def test_security_work_status_needs_consent(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        profile = client.post("/api/v1/profiles", json={"name": "Status check"}).json()
        url = f"/api/v1/profiles/{profile['id']}/preferences"
        refused = client.put(url, json=PREFS | {"work_status": "green_card"})
        saved = client.put(
            url, json=PREFS | {"work_status": "green_card", "work_status_consent": True}
        )
    assert (refused.status_code, refused.json()["error"]["code"]) == (422, "consent_required")
    assert saved.status_code == 200
    assert (saved.json()["work_status"], saved.json()["work_status_consent"]) == (
        "green_card",
        True,
    )
