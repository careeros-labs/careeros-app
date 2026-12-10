"""F10 / CO-PROF-09: what a vendor needs to submit the person, from their own records, for the one
submit card (#89). Never an SSN, birth date, visa number or ID; work status only in the person's
own confirmed word. Nothing is sent. Fictional people."""

from uuid import uuid7

from fastapi.testclient import TestClient

from careeros_api.bench.card import build
from careeros_api.evidence.schemas import CaseStudyOut, SkillProof
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.files import pdf_with_lines
from tests.today.test_today import fresh_email

URL = "/api/v1/me/bench-card"


def _study(title: str, result: str) -> CaseStudyOut:
    # model_construct: these lines skip the input checks on purpose, to test the card's own filter.
    return CaseStudyOut.model_construct(
        id=uuid7(), title=title, result=result, built=None, sources_missing=0
    )


def test_f10_a_line_with_a_private_number_never_reaches_the_card() -> None:
    card = build(
        prefs={"titles": ["Data Engineer 123-45-6789"], "skills": []},
        contact={},
        answers={"start_date": "Born 01/02/1990", "notice_period": "Passport no. X1234567"},
        proof=[SkillProof(skill="Spark", level="proven")],
        studies=[_study("Payroll", "SSN 123-45-6789 fixed."), _study("Loads", "Took 40 minutes.")],
    )
    assert card.title is None
    assert card.available_from is None
    assert card.notice is None
    assert card.highlights == ["Loads: Took 40 minutes."]


def test_f10_immigration_and_id_numbers_never_reach_the_card() -> None:
    lines = [
        "Green card # A123-456-789",
        "EAD card number IOE0912345678",
        "USCIS case EAC2190012345",
        "Driver license D1234567",
        "My EAD expires soon",
        "Alien number on file",
        "Receipt number pending",
    ]
    card = build(
        prefs={"skills": []},
        contact={},
        answers={},
        proof=[],
        studies=[_study("Paperwork", line) for line in lines] + [_study("Loads", "Took 40 min.")],
    )
    assert card.highlights == ["Loads: Took 40 min."]


def test_f10_the_card_comes_from_the_persons_own_records(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        profile = client.post("/api/v1/profiles", json={"name": "Main"}).json()
        base = f"/api/v1/profiles/{profile['id']}"
        prefs = {
            "titles": ["Data Engineer"],
            "skills": ["Airflow", "Spark"],
            "workplace": "remote_preferred",
            "rate_floors": [
                {"tax_term": "c2c", "amount": "85.00", "currency": "USD", "period": "hour"}
            ],
            "work_status": "green_card",
            "work_status_consent": True,
        }
        assert client.put(f"{base}/preferences", json=prefs).status_code == 200
        contact = {
            "first_name": "Asha",
            "last_name": "Rao",
            "city": "Dallas",
            "state": "TX",
            "linkedin_url": "https://www.linkedin.com/in/asha-rao-example",
            "years_experience": 8,
        }
        assert client.put(f"{base}/contact", json=contact).status_code == 200
        client.put(f"{base}/answers/start_date", json={"answer": "4 January 2027"})
        client.put(f"{base}/answers/notice_period", json={"answer": "2 weeks"})
        client.put(f"{base}/answers/relocate", json={"answer": True})
        story = client.post(
            "/api/v1/evidence", json={"action": "Rewrote the joins in Spark.", "skills": ["Spark"]}
        ).json()
        client.post(
            "/api/v1/case-studies",
            json={
                "title": "Faster loads",
                "evidence_ids": [story["id"]],
                "result": "Loads finish in 40 minutes. Reports are ready by 7 am.",
            },
        )
        card = client.get(URL).json()
    assert (card["name"], card["title"], card["years_experience"]) == (
        "Asha Rao",
        "Data Engineer",
        8,
    )
    assert card["work_status"] == "Green card holder (US permanent resident)"
    assert (card["available_from"], card["notice"], card["relocate"]) == (
        "4 January 2027",
        "2 weeks",
        True,
    )
    assert (card["location"], card["workplace"]) == ("Dallas, TX", "Remote preferred")
    assert [(s["skill"], s["level"]) for s in card["skills"]] == [
        ("Spark", "proven"),
        ("Airflow", "mentioned"),
    ]
    assert card["highlights"] == ["Faster loads: Loads finish in 40 minutes."]
    assert card["links"] == [
        {"label": "LinkedIn", "url": "https://www.linkedin.com/in/asha-rao-example"}
    ]
    assert card["missing"] == []


def test_f10_an_empty_profile_says_what_to_fill(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        card = client.get(URL).json()
    assert (card["work_status"], card["skills"], card["highlights"], card["links"]) == (
        None,
        [],
        [],
        [],
    )
    assert card["missing"] == [
        "your name",
        "your work status (Profile, with your OK)",
        "your W2 or C2C rate (Profile)",
        "your start date (answer bank)",
        "a confirmed story for a skill (Evidence)",
    ]


def _resume(http: TestClient, *jobs: str) -> str:
    lines = ("Lina Example", "lina@example.com", "Experience", *jobs, f"Ref {uuid7().hex[-8:]}")
    made = http.post("/api/v1/resumes", files={"file": ("r.pdf", pdf_with_lines(*lines), "x")})
    assert made.status_code == 201, made.text
    return str(made.json()["id"])


def _confirm(http: TestClient, resume_id: str, line: int, **fields: object) -> None:
    answer = http.put(f"/api/v1/resumes/{resume_id}/engagements/{line}", json=fields)
    assert answer.status_code == 200, answer.text


def test_co_parse_02_the_card_names_the_current_client_only_as_the_person_confirmed_it(
    world: World,
) -> None:
    with signed_in_client(fresh_email()) as client:
        before = client.get(URL).json()
        resume_id = _resume(
            client,
            "Client A Bank (via Vendor Y Staffing) | Data Engineer | Jan 2023 - Present",
            "- Built pipelines",
            "Client B Retail | ETL Developer | 2020 - 2022",
        )
        _confirm(client, resume_id, 6, client="Client B Retail", tax_type="w2")
        past_only = client.get(URL).json()
        _confirm(
            client,
            resume_id,
            4,
            client="Client A Bank",
            employer_of_record="Lina Tech LLC",
            tax_type="c2c",
        )
        card = client.get(URL).json()
    empty = (None, None, None)
    assert (before["current_client"], before["employer_of_record"], before["tax_type"]) == empty
    # A confirmed job whose line does not say Present is never taken as the current one.
    assert (
        past_only["current_client"],
        past_only["employer_of_record"],
        past_only["tax_type"],
    ) == empty
    assert (card["current_client"], card["employer_of_record"], card["tax_type"]) == (
        "Client A Bank",
        "Lina Tech LLC",
        "C2C",
    )


def test_co_parse_02_present_counts_only_as_the_end_of_a_date_range(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        resume_id = _resume(
            client,
            "Data Engineer, Now Corp, 2020 - 2022",  # 81's probes: a name, not a date
            "- Built loads",
            "Client: Current Health | 2019 - 2021",
            "- Built claims",
            "Client: Client C Air | Mar'23 - Till Date",
        )
        _confirm(client, resume_id, 4, client="Now Corp")
        _confirm(client, resume_id, 6, client="Current Health")
        names_only = client.get(URL).json()["current_client"]
        _confirm(client, resume_id, 8, client="Client C Air")
        card = client.get(URL).json()["current_client"]
    assert (names_only, card) == (None, "Client C Air")
