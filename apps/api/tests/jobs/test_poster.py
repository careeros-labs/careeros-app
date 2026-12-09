"""Who posted a job: proof for every answer, unknown when there is none."""

import pytest

from careeros_api.jobs.poster import poster_kind


@pytest.mark.parametrize(
    ("company", "text", "own_board", "kind", "quote"),
    [
        ("Acme Robotics", "Build APIs in Python.", True, "employer", None),
        ("Robert Half", "Build APIs in Python.", True, "staffing_agency", "Robert Half"),
        ("Robert Half Inc.", "Build APIs.", True, "staffing_agency", "Robert Half Inc."),
        ("Blue Peak Staffing LLC", "", False, "staffing_agency", "Blue Peak Staffing LLC"),
        ("Infosys Limited", "", False, "consulting", "Infosys Limited"),
        (
            "Northwind",
            "Remote role. Our client, a large bank, needs a Python developer.",
            False,
            "staffing_agency",
            "Our client, a large bank, needs a Python developer.",
        ),
        (
            "Bright Consulting Group",
            "We hire on behalf of our client in Dallas.",
            True,
            "consulting",
            "We hire on behalf of our client in Dallas.",
        ),
        (
            "Northwind",
            "Hiring now. We are a staffing firm in Ohio.",
            True,
            "staffing_agency",
            "We are a staffing firm in Ohio.",
        ),
        (
            "Northwind",
            "Remote. Northwind is a staffing agency for nurses.",
            False,
            "staffing_agency",
            "Northwind is a staffing agency for nurses.",
        ),
        (
            "Northwind",
            "We are not a staffing agency; this is a direct hire.",
            True,
            "employer",
            None,
        ),
        (
            "Northwind",
            "This position is with a staffing firm partner? No - we are the employer.",
            True,
            "employer",
            None,
        ),
        ("Northwind", "We work with a staffing agency for payroll.", True, "employer", None),
        ("Northwind", "Staffing agencies need not apply.", False, "unknown", None),
        ("Northwind", "You will support our client success team.", True, "employer", None),
    ],
)
def test_co_ing_07_poster_kind_has_proof(
    company: str, text: str, own_board: bool, kind: str, quote: str | None
) -> None:
    fact = poster_kind(company, text, own_board)
    assert fact["value"] == kind
    assert fact.get("quote") == quote


def test_co_ing_07_a_consulting_name_alone_is_not_a_vendor() -> None:
    assert (
        poster_kind("Bright Consulting Group", "Build APIs.", own_board=True)["value"] == "employer"
    )
    assert poster_kind("Bright Consulting Group", "Build APIs.", own_board=False) == {
        "value": "unknown"
    }


def test_co_ing_07_no_sign_is_unknown() -> None:
    assert poster_kind("Northwind", "Build APIs.", own_board=False) == {"value": "unknown"}
    assert poster_kind(None, "Build APIs.", own_board=True) == {"value": "unknown"}
