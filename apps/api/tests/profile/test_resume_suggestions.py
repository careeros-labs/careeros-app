"""CO-PROF-01/02, CO-PARSE-01: facts read from a resume, each with its line, never saved by this
endpoint. Rules first; the free local model may add facts, but only ones its line really holds."""

import json
from typing import Any
from uuid import uuid7

from fastapi.testclient import TestClient

from careeros_api.platform import ai_budget
from careeros_api.tailor.ai import Model
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.files import pdf_with_lines
from tests.tailor.test_local_ai import server

LINES = (
    "Ravi Kumar",
    "ravi@example.com | 555-0100 | Austin, TX",
    "Experience",
    "Senior Data Engineer | Example Bank | Mar 2021 - Present",
    "- Built nightly Airflow pipelines into Postgres",
    "Example Health",
    "Software Developer, 2018 - 2021",
    "- Wrote SQL reports",
    "Education",
    "BSc Computer Science, Example University, 2014 - 2018",
    "Skills",
    "Python, Terraform",
)


def upload(client: TestClient) -> str:
    pdf = pdf_with_lines(*LINES, f"Ref {uuid7().hex[-8:]}")
    made = client.post("/api/v1/resumes", files={"file": ("r.pdf", pdf, "x")})
    assert made.status_code in (200, 201), made.text
    return str(made.json()["id"])


def suggestions(client: TestClient, resume_id: str) -> list[dict[str, Any]]:
    found = client.get(f"/api/v1/resumes/{resume_id}/profile-suggestions")
    assert found.status_code == 200, found.text
    return list(found.json())


def use_model(client: TestClient, inner: Model) -> None:
    state: Any = client.app.state  # type: ignore[attr-defined]
    rules = ai_budget.load_rules()
    state.resume_ai = ai_budget.BudgetedModel(inner, state.pool, state.secret, rules, "local")


def pairs(items: list[dict[str, Any]], source: str = "rules") -> set[tuple[str, str, int]]:
    return {(i["kind"], i["value"], i["line"]) for i in items if i["source"] == source}


def test_co_prof_01_rules_read_titles_and_skills_with_their_lines(world: World) -> None:
    with signed_in_client("ravi.sug1@example.com") as client:
        found = pairs(suggestions(client, upload(client)))
    assert ("title", "Senior Data Engineer", 4) in found
    assert ("title", "Software Developer", 7) in found
    assert not [f for f in found if f[0] == "title" and f[2] > 7]  # Education is no job
    assert {("skill", "Airflow", 5), ("skill", "PostgreSQL", 5), ("skill", "SQL", 8)} <= found
    assert ("skill", "Python", 12) in found
    assert ("skill", "Terraform", 12) in found


def test_co_prof_02_nothing_is_saved_and_known_facts_are_left_out(world: World) -> None:
    with signed_in_client("ravi.sug2@example.com") as client:
        resume_id = upload(client)
        made = client.post("/api/v1/profiles", json={"name": "Main"}).json()
        saved = {"titles": ["senior data engineer"], "skills": ["python"]}
        assert (
            client.put(f"/api/v1/profiles/{made['id']}/preferences", json=saved).status_code == 200
        )
        found = pairs(suggestions(client, resume_id))
        assert client.get(f"/api/v1/profiles/{made['id']}/preferences").json()["skills"] == [
            "python"
        ]
    assert ("title", "Senior Data Engineer", 4) not in found
    assert ("skill", "Python", 12) not in found
    assert ("title", "Software Developer", 7) in found


def test_another_persons_resume_is_not_found(world: World) -> None:
    with signed_in_client("ravi.sug3@example.com") as client:
        resume_id = upload(client)
    with signed_in_client("meera.sug3@example.com") as other:
        assert other.get(f"/api/v1/resumes/{resume_id}/profile-suggestions").status_code == 404


def answer(*facts: dict[str, Any]) -> str:
    return json.dumps({"facts": list(facts)})


def test_the_local_model_adds_facts_but_only_ones_its_line_holds(world: World) -> None:
    good = {"kind": "skill", "value": "Airflow pipelines", "line": 5}
    invented = {"kind": "skill", "value": "Kubernetes", "line": 5}
    wrong_line = {"kind": "title", "value": "Data Engineer", "line": 99}
    model, sent = server(answer(good, invented, wrong_line))
    with signed_in_client("ravi.sug4@example.com", ai_provider="local") as client:
        use_model(client, model)
        items = suggestions(client, upload(client))
    assert ("skill", "Airflow pipelines", 5) in pairs(items, "local_model")
    assert not [i for i in items if i["value"] in ("Kubernetes", "Data Engineer")]
    assert ("title", "Senior Data Engineer", 4) in pairs(items)  # rules facts stay
    assert len(sent) == 1
    assert "Example Bank" in sent[0]["messages"][1]["content"]


def test_a_failing_or_garbled_model_returns_the_rules_result(world: World) -> None:
    with signed_in_client("ravi.sug5@example.com", ai_provider="local") as client:
        use_model(client, server("nope", "still nope")[0])
        garbled = suggestions(client, upload(client))
    assert ("title", "Senior Data Engineer", 4) in pairs(garbled)
    assert not pairs(garbled, "local_model")


def test_without_the_local_provider_the_model_is_never_asked(world: World) -> None:
    model, sent = server(answer({"kind": "skill", "value": "Python", "line": 12}))
    with signed_in_client("ravi.sug6@example.com") as client:  # provider is the default
        use_model(client, model)
        suggestions(client, upload(client))
    assert sent == []


def test_a_used_up_budget_returns_the_rules_result(world: World) -> None:
    model, sent = server()
    with signed_in_client("ravi.sug7@example.com", ai_provider="local") as client:
        state: Any = client.app.state  # type: ignore[attr-defined]
        rules = ai_budget.load_rules()
        rules.limits["ai_user_calls_per_day"] = 0
        state.resume_ai = ai_budget.BudgetedModel(model, state.pool, state.secret, rules, "local")
        items = suggestions(client, upload(client))
    assert sent == []
    assert ("title", "Senior Data Engineer", 4) in pairs(items)


def test_each_fact_has_a_sureness_a_quote_and_the_city_is_found(world: World) -> None:
    with signed_in_client("ravi.sug8@example.com") as client:
        items = suggestions(client, upload(client))
    by = {(i["kind"], i["value"]): i for i in items}
    assert by["location", "Austin, TX"]["line"] == 2
    assert by["title", "Senior Data Engineer"]["sureness"] == "sure"
    assert by["title", "Software Developer"]["sureness"] == "sure"
    assert by["skill", "Python"]["sureness"] == "sure"  # in the Skills list
    assert by["skill", "Airflow"]["sureness"] == "fairly_sure"
    assert "Example Bank" in by["title", "Senior Data Engineer"]["quote"]


def test_a_model_fact_is_an_estimate_with_its_line_quote(world: World) -> None:
    good = {"kind": "skill", "value": "Airflow pipelines", "line": 5}
    model, _ = server(answer(good))
    with signed_in_client("ravi.sug9@example.com", ai_provider="local") as client:
        use_model(client, model)
        items = suggestions(client, upload(client))
    fact = next(i for i in items if i["source"] == "local_model")
    assert fact["sureness"] == "estimate"
    assert fact["quote"] == "- Built nightly Airflow pipelines into Postgres"
