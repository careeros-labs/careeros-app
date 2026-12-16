"""CO-PROF-06/08 import half: a LinkedIn data-export ZIP or a JSON Resume file lands as unverified
profile facts (import.work, import.education, import.skills, import.certifications), sealed; the
person confirms one item at a time. The database is read as admin to prove what is stored. Every
person here is fictional."""

import io
import json
import zipfile

import psycopg

from tests.conftest import World
from tests.profile.test_contact import new_profile, person

POSITIONS = (
    "Company Name,Title,Description,Location,Started On,Finished On\n"
    'Example Consulting Inc,Data Engineer,Built pipelines,"Dallas, TX",Mar 2021,Jun 2024\n'
    "Acme Bank,Analyst,Reports. My SSN is 123-45-6789,Remote,Jan 2019,Feb 2021\n"
)
EDUCATION = (
    "School Name,Start Date,End Date,Notes,Degree Name,Activities\n"
    "State University,2015,2017,,MS Computer Science,\n"
)
SKILLS = "Name\nPython\nSQL\n"
CERTS = (
    "Name,Url,Authority,Started On,Finished On,License Number\n"
    "AWS Solutions Architect,https://aws.example/cert,Amazon,Jun 2023,Jun 2026,ABC-123\n"
)


def imports_url(profile_id: str, tail: str = "") -> str:
    return f"/api/v1/profiles/{profile_id}/imports{tail}"


def stored(admin_db: str, profile_id: str) -> list[tuple[str, int, str | None, bytes | None]]:
    with psycopg.connect(admin_db) as conn:
        return conn.execute(
            "SELECT key, version, value::text, value_enc FROM profile_facts"
            " WHERE profile_id = %s AND key LIKE 'import.%%' ORDER BY key, version",
            (profile_id,),
        ).fetchall()


def linkedin_zip() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("Positions.csv", POSITIONS)
        archive.writestr("Education.csv", EDUCATION)
        archive.writestr("Skills.csv", SKILLS)
        archive.writestr("Certifications.csv", CERTS)
        archive.writestr("messages.csv", "FROM,TO,CONTENT\nrecruiter@example.com,ravi,call me")
    return buffer.getvalue()


def test_co_prof_08_linkedin_zip_lands_as_unverified_sealed_facts(
    world: World, admin_db: str
) -> None:
    with person("ravi.import@example.com") as client:
        profile_id = new_profile(client)
        done = client.post(
            imports_url(profile_id),
            files={"file": ("Basic_LinkedInDataExport.zip", linkedin_zip(), "application/zip")},
        )
        listed = client.get(imports_url(profile_id))
        confirmed = client.post(imports_url(profile_id, "/work/0/confirm"))
        after = client.get(imports_url(profile_id))
    assert done.status_code == 200, done.text
    body = done.json()
    assert body["skipped"] == 1  # the position holding an SSN is never stored
    assert [w["name"] for w in body["work"]] == ["Example Consulting Inc"]
    assert body["work"][0] == {
        "name": "Example Consulting Inc",
        "position": "Data Engineer",
        "summary": "Built pipelines",
        "location": "Dallas, TX",
        "start_date": "Mar 2021",
        "end_date": "Jun 2024",
        "type": None,
        "status": "unverified",
    }
    assert body["education"] == [
        {
            "institution": "State University",
            "study_type": "MS Computer Science",
            "area": None,
            "start_date": "2015",
            "end_date": "2017",
            "status": "unverified",
        }
    ]
    assert body["skills"] == [
        {"name": "Python", "status": "unverified"},
        {"name": "SQL", "status": "unverified"},
    ]
    assert body["certifications"] == [
        {
            "name": "AWS Solutions Architect",
            "issuer": "Amazon",
            "date": "Jun 2023",
            "url": "https://aws.example/cert",
            "status": "unverified",
        }
    ]  # the licence number is never kept
    assert listed.json() == {k: v for k, v in body.items() if k != "skipped"}
    assert confirmed.status_code == 200
    assert after.json()["work"][0]["status"] == "verified"
    assert after.json()["skills"][0]["status"] == "unverified"
    rows = stored(admin_db, profile_id)
    assert [(key, version) for key, version, _, _ in rows] == [
        ("import.certifications", 1),
        ("import.education", 1),
        ("import.skills", 1),
        ("import.work", 1),
        ("import.work", 2),
    ]
    assert all(value == "null" and sealed for _, _, value, sealed in rows)
    assert all(b"Example Consulting" not in sealed for *_, sealed in rows if sealed)


def test_co_prof_08_json_resume_file_uses_the_same_mapping(world: World) -> None:
    resume = {
        "basics": {"name": "Ravi"},
        "work": [
            {
                "name": "Acme",
                "position": "Developer",
                "startDate": "2020-01",
                "endDate": "2021-06",
                "summary": "Web apps",
                "location": "Remote",
                "type": "contract",
            }
        ],
        "education": [{"institution": "Tech Institute", "studyType": "BS", "area": "Physics"}],
        "skills": [{"name": "Python", "level": "Master", "keywords": ["pandas"]}],
        "certificates": [{"name": "CKA", "issuer": "CNCF", "date": "2024-02-01"}],
    }
    with person("ravi.json@example.com") as client:
        profile_id = new_profile(client)
        done = client.post(
            imports_url(profile_id),
            files={"file": ("resume.json", json.dumps(resume).encode(), "application/json")},
        )
        odd = client.post(
            imports_url(profile_id), files={"file": ("notes.txt", b"hello", "text/plain")}
        )
        again = client.post(
            imports_url(profile_id),
            files={"file": ("resume.json", json.dumps(resume).encode(), "application/json")},
        )
        missing = client.post(imports_url(profile_id, "/skills/9/confirm"))
    assert done.status_code == 200, done.text
    body = done.json()
    assert body["work"][0]["type"] == "contract"
    assert body["work"][0]["start_date"] == "2020-01"
    assert body["education"][0] == {
        "institution": "Tech Institute",
        "study_type": "BS",
        "area": "Physics",
        "start_date": None,
        "end_date": None,
        "status": "unverified",
    }
    assert body["skills"] == [{"name": "Python", "status": "unverified"}]
    assert body["certifications"][0]["issuer"] == "CNCF"
    assert odd.status_code == 415
    assert missing.status_code == 404
    assert again.json()["skills"] == [{"name": "Python", "status": "unverified"}]


def test_co_prof_08_a_confirmed_item_stays_confirmed_when_the_file_comes_again(
    world: World,
) -> None:
    resume = {"skills": [{"name": "Python"}, {"name": "SQL"}]}
    file = {"file": ("resume.json", json.dumps(resume).encode(), "application/json")}
    with person("ravi.again@example.com") as client:
        profile_id = new_profile(client)
        client.post(imports_url(profile_id), files=file)
        client.post(imports_url(profile_id, "/skills/0/confirm"))
        again = client.post(imports_url(profile_id), files=file)
    assert [s["status"] for s in again.json()["skills"]] == ["verified", "unverified"]


def test_co_prof_08_unreadable_files_are_refused_not_a_crash(world: World) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("Skills.csv", "Name\n" + "Python\n" * 200)
    raw = bytearray(buffer.getvalue())
    start = raw.index(b"Skills.csv") + len(b"Skills.csv")
    raw[start + 2 : start + 12] = b"\xff" * 10  # the deflate stream is damaged
    cases = {
        "list_is_a_number.json": json.dumps({"work": 5}).encode(),
        "nested.json": b"[" * 100_000 + b"]" * 100_000,
        "damaged.zip": bytes(raw),
    }
    with person("ravi.odd@example.com") as client:
        profile_id = new_profile(client)
        codes = {
            name: client.post(imports_url(profile_id), files={"file": (name, body)}).status_code
            for name, body in cases.items()
        }
    assert codes == {"list_is_a_number.json": 200, "nested.json": 415, "damaged.zip": 415}


def test_co_prof_08_lists_are_capped_at_fifty_items(world: World) -> None:
    resume = {"skills": [{"name": f"Skill {n}"} for n in range(80)]}
    with person("ravi.cap@example.com") as client:
        profile_id = new_profile(client)
        done = client.post(
            imports_url(profile_id),
            files={"file": ("resume.json", json.dumps(resume).encode(), "application/json")},
        )
    assert done.status_code == 200
    assert len(done.json()["skills"]) == 50
    assert done.json()["skipped"] == 30
