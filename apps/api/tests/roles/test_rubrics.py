"""CO-ROLE-01 role rubric and CO-ROLE-02 job rubric, rules only: what recruiters check for a
target role, what one posting asks for (each with its quote), and the person's proof for each.
Fictional people and jobs."""

from fastapi.testclient import TestClient

from careeros_api.evidence.schemas import ProofLevel
from careeros_api.main import create_app
from careeros_api.platform.mail import MemoryMailer
from careeros_api.roles.rubric import job_priorities, role_family, role_for, rules
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.jobs.test_capture import CAPTURE, new_marker, posting
from tests.support.client import signed_in_client
from tests.today.test_today import fresh_email

POSTING = "\n".join(
    [
        "Requirements:",
        "- 5+ years of experience building data pipelines.",
        "- Strong SQL and Kafka are required.",
        "- Experience in healthcare is a must.",
        "Nice to have: Airflow is a plus.",
        "You will provide production support for our pipelines.",
        "We offer great healthcare benefits.",
    ]
)
NO_SPONSOR = {"value": "not_offered", "quote": "No visa sponsorship is available for this role"}


def nobody_has_proof(words: list[str]) -> tuple[ProofLevel, int]:
    return "none", 0


def test_co_role_01_a_title_finds_its_role_family() -> None:
    assert role_family("Senior Data Engineer") == "data_engineer"
    assert role_family("Backend Software Engineer (Python)") == "backend"
    assert role_family("Power BI Data Analyst") == "data_analyst"
    assert role_family("Zebra Keeper") is None


def test_co_role_01_the_team_after_the_comma_names_the_role() -> None:
    assert role_family("Software Engineer, Data Platform") == "data_engineer"
    assert role_family("Software Engineer - Data Infrastructure") == "data_engineer"
    assert role_family("Software Engineer, Payments") == "backend"


def test_co_role_01_every_family_has_8_to_15_priorities_with_why_and_proof() -> None:
    for family in rules()["families"].values():
        assert 8 <= len(family["priorities"]) <= 15, family["name"]
        for p in family["priorities"]:
            assert p["weight"] in {"high", "medium", "low"}
            assert p["why"], p["name"]
            assert p["good_proof"], p["name"]
            assert p["words"], p["name"]


def test_co_role_01_the_target_title_that_fits_the_job_wins() -> None:
    titles = ["Data Engineer", "Backend Engineer"]
    assert role_for(titles, "Python Backend Developer") == ("backend", "Backend Engineer")
    # A job outside every target role still shows the person's own first target.
    assert role_for(["Data Engineer"], "Frontend Developer") == ("data_engineer", "Data Engineer")
    # No target titles: the job's own title names the role.
    assert role_for([], "Data Engineer II") == ("data_engineer", None)
    assert role_for(["Zebra Keeper"], "Zebra Keeper") is None


def test_co_role_02_job_priorities_quote_the_posting_and_split_must_from_nice() -> None:
    found = job_priorities(
        POSTING,
        {"sponsorship": NO_SPONSOR, "clearance": {"value": "unknown"}},
        ["Kafka"],
        nobody_has_proof,
    )
    rows = [(p.kind, p.name, p.need, p.quote) for p in found]
    assert rows == [
        ("work_authorization", "No visa sponsorship", "must", NO_SPONSOR["quote"]),
        ("skill", "SQL", "must", "- Strong SQL and Kafka are required."),
        ("skill", "Kafka", "must", "- Strong SQL and Kafka are required."),
        ("domain", "Healthcare", "must", "- Experience in healthcare is a must."),
        ("skill", "data pipelines", "listed", POSTING.splitlines()[1]),
        ("years", "5+ years", "listed", "- 5+ years of experience building data pipelines."),
        ("hidden", "On-call ownership", "listed", POSTING.splitlines()[5]),
        ("skill", "Airflow", "nice", "Nice to have: Airflow is a plus."),
    ]
    hidden = next(p for p in found if p.kind == "hidden")
    assert hidden.why
    # Proof is not something stories can give for work status or years: the person checks it.
    assert {p.kind: p.proof for p in found if p.proof is None}.keys() == {
        "work_authorization",
        "years",
    }


def test_co_role_02_benefits_and_plain_words_are_not_priorities() -> None:
    text = "We offer healthcare and insurance benefits. Go above and beyond. Founded 20 years ago."
    assert job_priorities(text, {}, ["Go"], nobody_has_proof) == []


def test_co_role_02_a_capital_word_first_in_a_sentence_is_not_always_the_tool() -> None:
    text = "Express interest by May 1.\nExcel in a team that ships.\n- Excel at speed."
    assert job_priorities(text, {}, [], nobody_has_proof) == []
    tools = "Excel and Power BI are required.\n- Express or Fastify APIs."
    assert [p.name for p in job_priorities(tools, {}, [], nobody_has_proof)][:2] == [
        "Excel",
        "Power BI",
    ]
    assert "Express" in [p.name for p in job_priorities(tools, {}, [], nobody_has_proof)]


def test_co_role_02_years_and_domain_about_the_company_are_not_asked_of_you() -> None:
    text = (
        "Our company has 20 years of experience serving healthcare clients.\n"
        "The company has 15 years of experience in banking.\n"
        "We have served insurance clients for 30 years of industry experience."
    )
    assert job_priorities(text, {}, [], nobody_has_proof) == []
    mine = "You bring 3+ years of experience in healthcare."
    found = job_priorities(mine, {}, [], nobody_has_proof)
    assert [(p.kind, p.name) for p in found] == [("years", "3+ years"), ("domain", "Healthcare")]


def test_co_role_02_we_or_our_asking_for_someone_is_still_about_you() -> None:
    text = (
        "We are looking for someone with 5+ years of experience in banking.\n"
        "Our ideal candidate has 3+ years of experience in insurance."
    )
    found = job_priorities(text, {}, [], nobody_has_proof)
    assert sorted((p.kind, p.name) for p in found) == [
        ("domain", "Banking"),
        ("domain", "Insurance"),
        ("years", "3+ years"),
        ("years", "5+ years"),
    ]


def test_co_role_02_hiring_and_seeking_sentences_are_about_you() -> None:
    asks = {
        "We're hiring a data engineer with 7+ years of experience in fintech.": "Fintech",
        "Seeking 4 years of experience in retail.": "Retail",
        "Join us with 2+ years of experience in logistics.": "Logistics",
        "We're looking to add 6 years of experience in telecom.": "Telecom",
    }
    for sentence, domain in asks.items():
        found = job_priorities(sentence, {}, [], nobody_has_proof)
        assert [p.kind for p in found] == ["years", "domain"], sentence
        assert found[1].name == domain


def test_co_role_02_a_skill_and_its_other_name_count_once() -> None:
    found = job_priorities(
        "Postgres is required. PostgreSQL tuning is a plus.", {}, [], nobody_has_proof
    )
    assert [(p.name, p.need) for p in found] == [("PostgreSQL", "must")]


def job_with(client: TestClient, marker: str, text: str) -> str:
    html = "".join(f"<p>{line}</p>" for line in text.splitlines())
    made = client.post(
        CAPTURE,
        json={
            "url": f"https://careers.example.com/{marker}",
            "posting": posting(marker, title=f"Data Engineer {marker}", description=html),
        },
    )
    assert made.status_code == 201, made.text
    job_id: str = made.json()["id"]
    return job_id


def test_co_role_01_02_rubrics_show_the_persons_proof_per_priority(world: World) -> None:
    marker = new_marker()
    with signed_in_client(fresh_email()) as client:
        profile = client.post("/api/v1/profiles", json={"name": "Data"}).json()
        prefs = {"titles": ["Data Engineer"], "skills": ["Airflow"]}
        saved = client.put(f"/api/v1/profiles/{profile['id']}/preferences", json=prefs)
        assert saved.status_code == 200, saved.text
        for story in ("Built Kafka consumers for order events.", "Moved billing to Kafka topics."):
            assert client.post("/api/v1/evidence", json={"action": story}).status_code == 201
        job_id = job_with(client, marker, f"{POSTING}\nNo visa sponsorship is available.")
        answer = client.get(f"/api/v1/jobs/{job_id}/rubric")
    assert answer.status_code == 200, answer.text
    body = answer.json()
    proof = {p["name"]: (p["need"], p["proof"], p["stories"]) for p in body["priorities"]}
    assert proof["Kafka"] == ("must", "proven", 2)
    assert proof["Airflow"] == ("nice", "mentioned", 0)
    assert proof["SQL"] == ("must", "none", 0)
    assert proof["No visa sponsorship"] == ("must", None, 0)
    role = body["role"]
    assert (role["role"], role["target_title"]) == ("Data Engineer", "Data Engineer")
    streaming = next(p for p in role["priorities"] if "Kafka" in p["name"])
    assert (streaming["proof"], streaming["stories"]) == ("proven", 2)
    assert body["note"]


def test_co_role_01_without_target_titles_the_job_title_names_the_role(world: World) -> None:
    marker = new_marker()
    with signed_in_client(fresh_email()) as client:
        made = client.post(
            CAPTURE,
            json={"url": f"https://careers.example.com/{marker}", "posting": posting(marker)},
        )
        body = client.get(f"/api/v1/jobs/{made.json()['id']}/rubric").json()
    assert body["role"]["role"] == "Backend Engineer"
    assert body["role"]["target_title"] is None


def test_h7_meera_cannot_read_the_rubric_of_ravis_private_job(world: World) -> None:
    marker = new_marker()
    with signed_in_client("ravi@example.com") as client:
        job_id = job_with(client, marker, POSTING)
        assert client.get(f"/api/v1/jobs/{job_id}/rubric").status_code == 200
    with signed_in_client("meera@example.com") as client:
        assert client.get(f"/api/v1/jobs/{job_id}/rubric").status_code == 404


def test_co_role_02_rubric_needs_sign_in(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as client:
        response = client.get("/api/v1/jobs/0193b0a0-0000-7000-8000-000000000101/rubric")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"
