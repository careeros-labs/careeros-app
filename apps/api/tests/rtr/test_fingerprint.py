"""CO-RTR-07: the same end client, a similar title, the same rate band and top skills within
7 days is the same job. It is a warning with the matched facts quoted, and never blocks."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient

from careeros_api.rtr.service import same_rate_band
from tests.conftest import World
from tests.rtr.test_ledger import URL, client_name, log
from tests.support.client import signed_in_client

TEXT = "Must have Python, Django and AWS. Nice to have Kafka."


def days_ago(n: int) -> str:
    return (datetime.now(UTC) - timedelta(days=n)).isoformat()


def check(client: TestClient, **fields: Any) -> dict[str, Any]:
    body = {"vendor": "Blue Vendor", "title": "Python Engineer", "rate_per_hour": "68"} | fields
    return client.post(f"{URL}/check", json=body).json()  # type: ignore[no-any-return]


def held(client: TestClient, bank: str, days: int, **fields: Any) -> dict[str, Any]:
    made = log(
        client,
        **{
            "vendor": "Apex Staffing",
            "end_client": bank,
            "title": "Sr Python Engineer",
            "rate_per_hour": "70",
            "rtr_text": TEXT,
            "signed_at": days_ago(days),
            **fields,
        },
    )
    assert made.status_code == 201, made.text
    return made.json()  # type: ignore[no-any-return]


def test_co_rtr_07_same_client_title_rate_and_skills_within_7_days_warns(world: World) -> None:
    bank = client_name()
    with signed_in_client("ravi@example.com") as client:
        first = held(client, bank, 2)
        out = check(client, end_client=bank, rtr_text=TEXT)
        saved = log(
            client, vendor="Blue Vendor", end_client=bank, title="Python Engineer", rtr_text=TEXT
        )
    [hit] = out["same_job_hints"]
    assert (hit["rtr_id"], hit["vendor"], hit["days_apart"]) == (first["id"], "Apex Staffing", 2)
    facts = {f["fact"]: (f["ours"], f["theirs"]) for f in hit["facts"]}
    assert facts["End client"] == (bank, bank)
    assert facts["Job title"] == ("Python Engineer", "Sr Python Engineer")
    assert facts["Rate"] == ("$68/hr", "$70/hr")
    ours, theirs = (set(side.split(", ")) for side in facts["Top skills"])
    assert ours == theirs == {"Python", "Django", "AWS"}
    assert out["blocked"] is False
    assert saved.status_code == 409  # the older client + title rule still asks for a reason


def test_co_rtr_07_eight_days_apart_is_not_the_same_job(world: World) -> None:
    bank = client_name()
    with signed_in_client("ravi@example.com") as client:
        held(client, bank, 8)
        out = check(client, end_client=bank, rtr_text=TEXT)
    assert out["same_job_hints"] == []


def test_co_rtr_07_other_client_or_unknown_facts_never_match(world: World) -> None:
    bank = client_name()
    with signed_in_client("ravi@example.com") as client:
        held(client, bank, 1)
        other = check(client, end_client=client_name(), rtr_text=TEXT)
        no_client = check(client, rtr_text=TEXT)
        no_rate = check(client, end_client=bank, rtr_text=TEXT, rate_per_hour=None)
        no_skills = check(client, end_client=bank)
        far_rate = check(client, end_client=bank, rtr_text=TEXT, rate_per_hour="95")
    for out in (other, no_client, no_rate, no_skills, far_rate):
        assert out["same_job_hints"] == []


def test_co_rtr_07_same_vendor_is_not_a_second_vendor(world: World) -> None:
    bank = client_name()
    with signed_in_client("ravi@example.com") as client:
        held(client, bank, 1)
        out = check(client, vendor="Apex Staffing", end_client=bank, rtr_text=TEXT)
    assert out["same_job_hints"] == []


def test_co_rtr_07_another_persons_rtrs_are_never_counted(world: World) -> None:
    bank = client_name()
    with signed_in_client("ravi@example.com") as ravi:
        held(ravi, bank, 1)
    with signed_in_client("meera@example.com") as meera:
        out = check(meera, end_client=bank, rtr_text=TEXT)
    assert out["same_job_hints"] == []


@pytest.mark.parametrize(("a", "b", "same"), [("70", "68", True), ("70", "50", False)])
def test_co_rtr_07_rate_band_is_about_ten_percent(a: str, b: str, same: bool) -> None:
    assert same_rate_band(Decimal(a), Decimal(b)) is same


def test_co_rtr_07_top_skills_follow_the_order_the_text_names_them() -> None:
    from careeros_api.rtr.service import top_skills

    text = "Must have Docker, Kafka, Python, AWS and Django. Nice to have Go."
    assert top_skills(text) == ["Docker", "Kafka", "Python"]
    assert top_skills("Nice to have Go. Must have Kafka and Docker.") == ["Kafka", "Docker", "Go"]


def test_co_rtr_07_top_skills_match_whole_words_only() -> None:
    from careeros_api.rtr.service import top_skills

    # "Java" sits inside "JavaScript", so the text order is Go, JavaScript, Java
    assert top_skills("Required: Go, JavaScript, Java, React") == ["Go", "JavaScript", "Java"]
    # "Go" inside "Good" does not count; Python is named first
    assert top_skills("Good team. Required: Python, Go") == ["Python", "Go"]
    # names with symbols keep their place
    assert top_skills("Required: C++, Python, Java, Go.") == ["C++", "Python", "Java"]
    # C# is not in the skill list, so it cannot be a top skill; the rest keep text order
    assert top_skills("C#, .NET, SQL, Azure") == [".NET", "SQL", "Azure"]


def test_co_rtr_07_two_wordings_of_one_job_with_skills_in_another_order_still_match(
    world: World,
) -> None:
    bank = client_name()
    with signed_in_client("ravi@example.com") as client:
        held(client, bank, 2, rtr_text="Must have Python, Django, AWS, Kafka and Docker.")
        out = check(
            client, end_client=bank, rtr_text="Must have Django, Python, Docker, AWS, Kafka."
        )
    assert len(out["same_job_hints"]) == 1
