"""The match sort is in the contract before it is built, so the web can be built on mocks."""

from tests.conftest import World
from tests.support.client import signed_in_client

SEARCH = "/api/v1/jobs/search"


def test_b18_match_sort_answers_not_built_until_it_is_built(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        answer = client.get(SEARCH, params={"sort": "match"})
    assert answer.status_code == 501
    assert answer.json()["error"]["code"] == "not_built"


def test_b18_match_sort_needs_sign_in(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        client.cookies.clear()
        assert client.get(SEARCH, params={"sort": "match"}).status_code == 401
