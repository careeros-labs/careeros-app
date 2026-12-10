"""How far reading the job boards has got, in a few counts, so the Jobs page can say "still
collecting jobs" instead of a bare "no jobs match". It needs a sign-in and is counts only."""

from fastapi.testclient import TestClient

from careeros_api.main import create_app
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role

URL = "/api/v1/sources/summary"


def test_the_sources_summary_needs_sign_in(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as client:
        assert client.get(URL).status_code == 401


def test_the_sources_summary_is_counts_only(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    spec = create_app(settings, MemoryMailer()).openapi()
    assert spec["paths"][URL]["get"]["operationId"] == "getSourcesSummary"
    out = spec["components"]["schemas"]["SourcesSummary"]
    assert set(out["properties"]) == {
        "boards",
        "read",
        "waiting",
        "failing",
        "last_read_at",
        "collecting",
    }
    assert set(out["required"]) == set(out["properties"])
