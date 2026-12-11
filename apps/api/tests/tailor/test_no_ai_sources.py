"""The owner's rule (10 Dec 2026): Remote OK's job text never goes to the AI. Tailoring and cover
letters for a Remote OK job are refused before any run starts. Fictional people and jobs."""

from typing import Any

import psycopg
import pytest

from tests.conftest import World
from tests.support.client import signed_in_client
from tests.tailor.test_cover_letter import start as start_letter
from tests.tailor.test_tailoring import KEY, setup, start

pytestmark = pytest.mark.anyio


async def test_owner_10dec_a_remote_ok_job_is_never_sent_to_the_ai(
    pools: Any, world: World, admin_db: str
) -> None:
    with signed_in_client("nadia.noai@example.com", **KEY) as client:
        s = await setup(client, pools[0])
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("UPDATE jobs SET source = 'remoteok' WHERE id = %s", (s.job_id,))
        refused = [start(client, s), start_letter(client, s)]
    with psycopg.connect(admin_db) as conn:
        runs = conn.execute("SELECT count(*) FROM tailor_runs WHERE job_id = %s", (s.job_id,))
        assert runs.fetchone() == (0,)
    assert [(r.status_code, r.json()["error"]["code"]) for r in refused] == [
        (409, "ai_not_allowed_for_job")
    ] * 2
