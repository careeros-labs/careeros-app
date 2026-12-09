"""H12 slice 2 (CO-EVD-02/05): resume lines become DRAFTS the person confirms; never confirmed by
the app. Fictional resume text only."""

from datetime import date
from uuid import uuid7

from careeros_api.evidence import importer
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.files import pdf_with_lines

RESUME = [
    "Ravi Kumar",
    "Experience",
    "Data Engineer, Example Bank | Jan 2021 - Present",
    "- Built nightly pipelines in Spark for 40 teams.",
    "- Cut load time from 6 hours to 40 minutes.",
    "- Short.",
    "Education",
    "- B.Tech in Computer Science, 2018.",
]


def test_h12_bullets_under_a_dated_role_become_drafts_with_their_employer() -> None:
    lines = list(enumerate(RESUME, start=1))
    drafts = importer.drafts_from(lines, today=date(2026, 12, 9))
    assert drafts == [
        {
            "action": "Built nightly pipelines in Spark for 40 teams.",
            "where": "Example Bank",
            "source_line": 4,
        },
        {
            "action": "Cut load time from 6 hours to 40 minutes.",
            "where": "Example Bank",
            "source_line": 5,
        },
    ]


def test_h12_import_makes_drafts_once_and_they_prove_nothing_yet(world: World) -> None:
    with signed_in_client(f"import-{uuid7().hex[-10:]}@example.com") as client:
        none_yet = client.post("/api/v1/evidence/import-resume")
        pdf = pdf_with_lines(*RESUME)
        uploaded = client.post(
            "/api/v1/resumes", files={"file": ("cv.pdf", pdf, "application/pdf")}
        )
        assert uploaded.status_code == 201, uploaded.text
        first = client.post("/api/v1/evidence/import-resume")
        again = client.post("/api/v1/evidence/import-resume")
        body = client.get("/api/v1/evidence").json()
    assert none_yet.json() == {"made": 0, "message": "Upload a resume first."}
    assert first.json() == {
        "made": 2,
        "message": "2 drafts made. Check them: none count until you confirm.",
    }
    assert again.json()["made"] == 0
    drafts = [i for i in body["items"] if not i["verified"]]
    assert [(d["origin"], d["where"], d["source_line"]) for d in drafts] == [
        ("resume", "Example Bank", 4),
        ("resume", "Example Bank", 5),
    ]
    assert body["drafts"] == 2
    assert {p["skill"]: p["level"] for p in body["proof"]}.get("Spark") in (None, "mentioned")
