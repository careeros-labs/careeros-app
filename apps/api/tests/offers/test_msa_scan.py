"""CO-CTR-08: a keyword scan of text the person pastes. Highlights only; no AI, nothing stored."""

from tests.conftest import World
from tests.support.client import signed_in_client

URL = "/api/v1/contracts/scan"
TEXT = (
    "Vendor pays Contractor only after Client pays Vendor (pay-when-paid). Payment is net 60. "
    "Contractor agrees to a non-solicit for 12 months and a Non-Compete. This agreement "
    "auto-renews each year. Either party may terminate on 30 days written notice."
)


def test_co_ctr_08_finds_the_risky_words_and_shows_where(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        found = client.post(URL, json={"text": TEXT})
    body = found.json()
    assert found.status_code == 200, found.text
    keys = {hit["key"]: hit for hit in body["hits"]}
    assert set(keys) == {
        "pay_when_paid", "net_60", "non_solicit", "non_compete", "auto_renew", "termination_notice"
    }  # fmt: skip
    assert "Non-Compete" in keys["non_compete"]["excerpts"][0]
    assert keys["net_60"]["label"] == "Net 60 payment"
    assert "not legal advice" in body["note"].lower()
    assert body["ai_used"] is False


def test_co_ctr_08_a_clean_text_has_no_hits_and_net_600_is_not_net_60(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        clean = client.post(URL, json={"text": "Rate is $80 per hour. Net 30. Net 600 is silly."})
    assert clean.json()["hits"] == []


def test_co_ctr_08_needs_sign_in_and_refuses_empty_or_huge_text(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        empty = client.post(URL, json={"text": ""})
        huge = client.post(URL, json={"text": "x" * 60_001})
        client.cookies.clear()
        out = client.post(URL, json={"text": TEXT})
    assert (empty.status_code, huge.status_code, out.status_code) == (422, 422, 401)
