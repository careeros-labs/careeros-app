"""Resume versions: every approved tailored resume, its Word file, and one pin per company or end
client. The model is always a fake here."""

import io
import re
import zipfile
from typing import Any
from uuid import UUID, uuid7

import docx
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform.db import scoped_tx
from careeros_api.tailor import repo, versions
from tests.conftest import World
from tests.mail.test_reply_drafts import save_preferences
from tests.support.client import signed_in_client
from tests.support.files import pdf_with_lines
from tests.support.jobs import seed
from tests.tailor.test_tailoring import GOOD, KEY, RESUME, Setup, fake, setup, start, work

pytestmark = pytest.mark.anyio

Pools = tuple[AsyncConnectionPool, AsyncConnectionPool, AsyncConnectionPool]
VERSIONS = "/api/v1/resume-versions"
WARNINGS = "/api/v1/resumes/warnings"


@pytest.fixture
def pools(
    ingest_pool: AsyncConnectionPool, app_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool
) -> Pools:
    return ingest_pool, app_pool, queue_pool


def client_name() -> str:
    return f"Example Bank {uuid7().hex[-6:]}"


def parts(content: bytes) -> dict[str, bytes]:
    """A Word file's entries and their bytes, without the zip's save times."""
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        return {name: z.read(name) for name in z.namelist()}


async def job(client: TestClient, pools: Pools, end_client: str) -> Setup:
    return await setup(client, pools[0], f"Airflow and SQL. End client: {end_client}.")


async def draft(client: TestClient, pools: Pools, s: Setup) -> dict[str, Any]:
    started = start(client, s)
    await work(pools[1], pools[2], fake(GOOD))
    task = client.get(f"/api/v1/tasks/{started.json()['task_id']}").json()
    document: dict[str, Any] = client.get(task["result"]).json()
    return document


async def approved(client: TestClient, pools: Pools, s: Setup) -> dict[str, Any]:
    """A draft with its added line accepted, then approved."""
    url = f"/api/v1/documents/{(await draft(client, pools, s))['id']}"
    added = client.get(url).json()["changes"][1]["id"]
    client.patch(f"{url}/changes/{added}", json={"status": "accepted"}, headers={"If-Match": '"1"'})
    answer = client.post(f"{url}/approve", headers={"If-Match": '"2"'})
    assert answer.status_code == 200, answer.text
    document: dict[str, Any] = answer.json()
    return document


def pin(client: TestClient, document: dict[str, Any], on: str) -> Any:
    return client.put(f"/api/v1/documents/{document['id']}/pin", json={"on": on})


def listed(client: TestClient) -> dict[str, dict[str, Any]]:
    return {
        v["document_id"]: v for v in client.get(VERSIONS, params={"limit": 100}).json()["items"]
    }


async def test_co_tlr_10_versions_are_my_approved_resumes_only(pools: Pools, world: World) -> None:
    bank = client_name()
    with signed_in_client("ravi@example.com", **KEY) as client:
        s = await job(client, pools, bank)
        version = await approved(client, pools, s)
        unfinished = await draft(client, pools, s)
        mine = listed(client)
        title = client.get(f"/api/v1/jobs/{s.job_id}").json()["title"]
    with signed_in_client("meera@example.com", **KEY) as other:
        theirs = listed(other)
    found = mine[version["id"]]
    assert (found["job_id"], found["job_title"], found["status"]) == (s.job_id, title, "approved")
    assert found["company"].startswith("Example Health ")
    assert (found["end_client"], found["pinned_for"]) == (bank, [])
    assert found["approved_at"] >= version["created_at"]
    assert unfinished["id"] not in mine
    assert version["id"] not in theirs


async def test_co_tlr_09_word_file_holds_the_approved_lines_in_order(
    pools: Pools, world: World
) -> None:
    with signed_in_client("ravi@example.com", **KEY) as client:
        s = await job(client, pools, client_name())
        version = await approved(client, pools, s)
        unfinished = await draft(client, pools, s)
        answer = client.get(f"/api/v1/documents/{version['id']}/docx")
        early = client.get(f"/api/v1/documents/{unfinished['id']}/docx")
    with signed_in_client("meera@example.com", **KEY) as other:
        stranger = other.get(f"/api/v1/documents/{version['id']}/docx")
    assert answer.status_code == 200, answer.text
    assert answer.headers["content-type"] == (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    assert re.fullmatch(
        r'attachment; filename="Example-Health-zq\w+-Java-Developer-zq\w+-resume\.docx"',
        answer.headers["content-disposition"],
    )
    file = docx.Document(io.BytesIO(answer.content))
    assert [p.text for p in file.paragraphs] == [line["text"] for line in version["lines"]]
    assert GOOD[1]["text"] in [p.text for p in file.paragraphs]
    # Plain for parsers: one column, no tables or pictures.
    assert (len(file.tables), len(file.inline_shapes)) == (0, 0)
    assert (early.status_code, early.json()["error"]["code"]) == (409, "conflict")
    assert stranger.status_code == 404


async def test_co_tlr_10_an_approved_document_never_changes(
    pools: Pools, world: World, admin_db: str
) -> None:
    with signed_in_client("ravi@example.com", **KEY) as client:
        version = await approved(client, pools, await job(client, pools, client_name()))
        change = version["changes"][0]["id"]
        refused = client.patch(
            f"/api/v1/documents/{version['id']}/changes/{change}",
            json={"status": "accepted"},
            headers={"If-Match": f'"{version["version"]}"'},
        )
        with psycopg.connect(admin_db) as conn:
            owner = conn.execute(
                "SELECT user_id, workspace_id FROM documents WHERE id = %s", (version["id"],)
            ).fetchone()
        assert owner is not None
        # Even a bug in the code cannot change it: the database refuses as the app's role.
        async with scoped_tx(pools[1], user_id=owner[0], workspace_id=owner[1]) as conn:
            cur = await conn.execute(
                "UPDATE document_changes SET status = 'rejected' WHERE document_id = %s",
                (version["id"],),
            )
            changed = cur.rowcount
        later = client.get(f"/api/v1/documents/{version['id']}").json()
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "conflict")
    assert changed == 0
    assert later["lines"] == version["lines"]


async def test_co_tlr_14_one_pin_per_company_and_pinning_again_replaces_it(
    pools: Pools, world: World
) -> None:
    with signed_in_client("ravi@example.com", **KEY) as client:
        s = await job(client, pools, client_name())
        first, second = await approved(client, pools, s), await approved(client, pools, s)
        unfinished = await draft(client, pools, s)
        pinned = pin(client, first, "company")
        repinned = pin(client, second, "company")
        on_client = pin(client, first, "end_client")
        versions = listed(client)
        hints = client.get(f"/api/v1/jobs/{s.job_id}/resume-pins").json()
        unpinned = client.delete(f"/api/v1/documents/{first['id']}/pin/end_client")
        after = client.get(f"/api/v1/jobs/{s.job_id}/resume-pins").json()
        too_early = pin(client, unfinished, "company")
        wild = pin(client, first, "vendor")
    assert [pinned.status_code, repinned.status_code, on_client.status_code] == [200, 200, 200]
    assert (versions[first["id"]]["pinned_for"], versions[second["id"]]["pinned_for"]) == (
        ["end_client"],
        ["company"],
    )
    assert sorted((h["on"], h["document_id"]) for h in hints) == [
        ("company", second["id"]),
        ("end_client", first["id"]),
    ]
    assert unpinned.status_code == 204
    assert [(h["on"], h["document_id"]) for h in after] == [("company", second["id"])]
    assert (too_early.status_code, too_early.json()["error"]["code"]) == (409, "conflict")
    assert wild.status_code == 422


async def test_co_tlr_14_pinned_hint_shows_for_the_same_end_client_at_another_company(
    pools: Pools, world: World
) -> None:
    bank = client_name()
    with signed_in_client("ravi@example.com", **KEY) as client:
        version = await approved(client, pools, await job(client, pools, bank))
        pin(client, version, "end_client")
        same_client = await job(client, pools, bank.upper())
        other = await job(client, pools, client_name())
        hint = client.get(f"/api/v1/jobs/{same_client.job_id}/resume-pins").json()
        none = client.get(f"/api/v1/jobs/{other.job_id}/resume-pins").json()
    assert hint == [{"document_id": version["id"], "on": "end_client", "name": bank.upper()}]
    assert none == []


async def test_h7_another_person_cannot_download_pin_or_see_my_pins(
    pools: Pools, world: World
) -> None:
    with signed_in_client("ravi@example.com", **KEY) as client:
        s = await job(client, pools, client_name())
        version = await approved(client, pools, s)
        pin(client, version, "company")
    with signed_in_client("meera@example.com", **KEY) as other:
        answers = [
            other.get(f"/api/v1/documents/{version['id']}/docx"),
            pin(other, version, "company"),
            other.delete(f"/api/v1/documents/{version['id']}/pin/company"),
        ]
        hints = other.get(f"/api/v1/jobs/{s.job_id}/resume-pins").json()
    assert [a.status_code for a in answers] == [404, 404, 404]
    assert hints == []


def test_co_tlr_14_pins_need_sign_in_and_the_csrf_token(world: World) -> None:
    document = {"id": str(uuid7())}
    with signed_in_client("ravi@example.com", **KEY) as client:
        unknown = pin(client, document, "company")
        del client.headers["X-CSRF-Token"]
        no_csrf = pin(client, document, "company")
        no_csrf_unpin = client.delete(f"/api/v1/documents/{document['id']}/pin/company")
        client.cookies.clear()
        signed_out = [
            client.get(VERSIONS),
            client.get(f"/api/v1/documents/{document['id']}/docx"),
            client.get(f"/api/v1/jobs/{UUID(int=1)}/resume-pins"),
        ]
    assert unknown.status_code == 404
    assert [no_csrf.json()["error"]["code"], no_csrf_unpin.json()["error"]["code"]] == [
        "csrf_failed",
        "csrf_failed",
    ]
    assert [a.status_code for a in signed_out] == [401, 401, 401]


def save_name(client: TestClient, first: str, last: str) -> None:
    [profile] = [p for p in client.get("/api/v1/profiles").json() if p["is_default"]]
    url = f"/api/v1/profiles/{profile['id']}/contact"
    answer = client.put(url, json={"first_name": first, "last_name": last})
    assert answer.status_code == 200, answer.text


async def test_co_tlr_09_consultant_word_file_from_my_own_lines(pools: Pools, world: World) -> None:
    with signed_in_client("ravi@example.com", **KEY) as client:
        version = await approved(client, pools, await job(client, pools, client_name()))
        url = f"/api/v1/documents/{version['id']}/docx"
        plain = client.get(url)
        save_preferences(client, skills=["SQL", "Snowflake"])
        save_name(client, "Ravi", "Kumar")
        answer = client.get(url, params={"layout": "consultant"})
        save_preferences(client, skills=["SQL"], work_status="green_card", work_status_consent=True)
        with_status = client.get(url, params={"layout": "consultant"})
        same_plain = client.get(url, params={"layout": "plain"})
        wild = client.get(url, params={"layout": "fancy"})
    with signed_in_client("meera@example.com", **KEY) as other:
        stranger = other.get(url, params={"layout": "consultant"})
    assert answer.status_code == 200, answer.text
    assert re.fullmatch(
        r'attachment; filename="Ravi_Kumar_JavaDeveloperzq\w+\.docx"',
        answer.headers["content-disposition"],
    )
    paragraphs = [p.text for p in docx.Document(io.BytesIO(answer.content)).paragraphs]
    lines = [line["text"] for line in version["lines"]]
    role = lines.index("Data Engineer, Example Bank, 2021 - 2024")
    # The heading in place of the role line; the job's own lines; then the tools they name.
    assert paragraphs[:role] == lines[:role]
    assert paragraphs[role] == "Example Bank | Data Engineer | 2021 - 2024"
    assert paragraphs[role + 1 : role + 3] == lines[role + 1 : role + 3]
    assert paragraphs[role + 3] == "Environment: Airflow, Postgres, SQL"
    assert not any("authorization" in p.lower() for p in paragraphs)
    file = docx.Document(io.BytesIO(with_status.content))
    assert [p.text for p in file.paragraphs][2] == "Work authorization: Green card"
    assert (len(file.tables), len(file.inline_shapes), len(file.sections)) == (0, 0, 1)
    assert not any(p.text for s in file.sections for p in s.header.paragraphs)
    # The same file inside: each zip entry also stores its save time, so raw bytes may differ.
    assert (parts(same_plain.content), same_plain.headers["content-disposition"]) == (
        parts(plain.content),
        plain.headers["content-disposition"],
    )
    assert wild.status_code == 422
    assert stranger.status_code == 404


async def test_co_tlr_09_control_characters_from_a_pdf_never_break_the_word_file(
    pools: Pools, world: World
) -> None:
    # Some PDFs carry terminal colour codes or a bell in their text layer.
    noisy = (f"{RESUME[0]}\x07", f"{RESUME[1]} \x1b[0m", *RESUME[2:])
    with signed_in_client("ravi@example.com", **KEY) as client:
        marker = await seed(pools[0], java_text=f"Airflow. End client: {client_name()}.")
        found = client.get("/api/v1/jobs/search", params={"q": f"Java Developer {marker}"})
        pdf = pdf_with_lines(*noisy)
        resume = client.post("/api/v1/resumes", files={"file": ("r.pdf", pdf, "application/pdf")})
        s = Setup(found.json()["items"][0]["id"], resume.json()["id"])
        version = await approved(client, pools, s)
        answer = client.get(f"/api/v1/documents/{version['id']}/docx")
    assert answer.status_code == 200, answer.text
    texts = [p.text for p in docx.Document(io.BytesIO(answer.content)).paragraphs]
    assert texts[:2] == [RESUME[0], f"{RESUME[1]} [0m"]


def test_co_tlr_09_word_file_drops_control_characters_already_stored() -> None:
    content = versions.as_docx(
        ["Ravi Kumar\x07", "Built \x1b[0mpipelines\x7f", "tab\tkept", "Data\ufffe Engineer\uffff"]
    )
    texts = [p.text for p in docx.Document(io.BytesIO(content)).paragraphs]
    assert texts == ["Ravi Kumar", "Built [0mpipelines", "tab\tkept", "Data Engineer"]


async def test_co_tlr_14_a_later_status_keeps_the_approval_date(
    pools: Pools, world: World, admin_db: str
) -> None:
    with signed_in_client("ravi@example.com", **KEY) as client:
        version = await approved(client, pools, await job(client, pools, client_name()))
    query = "SELECT status, approved_at FROM documents WHERE id = %s"
    # As the owner: the app role may not mark a document sent yet (nothing sends one).
    async with await psycopg.AsyncConnection.connect(admin_db) as conn:
        before = await (await conn.execute(query, (version["id"],))).fetchone()
        await repo.set_document(conn, version["id"], "sent")
        after = await (await conn.execute(query, (version["id"],))).fetchone()
        await conn.rollback()
    assert before is not None
    assert before[1] is not None
    assert after == ("sent", before[1])


async def test_co_res_h11_the_newest_upload_is_compared_with_approved_versions(
    pools: Pools, world: World
) -> None:
    newer = pdf_with_lines(*RESUME[:3], "Data Engineer, Example Bank, 2020 - 2024", *RESUME[4:])
    with signed_in_client(f"ravi.{uuid7().hex[-8:]}@example.com", **KEY) as client:
        await approved(client, pools, await job(client, pools, client_name()))
        same = client.get(WARNINGS).json()
        client.post("/api/v1/resumes", files={"file": ("ravi-new.pdf", newer, "application/pdf")})
        differ = client.get(WARNINGS).json()
    with signed_in_client(f"meera.{uuid7().hex[-8:]}@example.com", **KEY) as meera:
        meera.post("/api/v1/resumes", files={"file": ("m.pdf", newer, "application/pdf")})
        theirs = meera.get(WARNINGS).json()
    assert same == theirs == []  # nobody else's versions are ever compared
    assert [w["kind"] for w in differ] == ["dates_differ"]
    assert differ[0]["message"].startswith(
        "Data Engineer, Example Bank: 2020 - 2024 in 'ravi-new.pdf',"
        " 2021 - 2024 in the version for Java Developer"
    )


def test_co_tlr_09_consultant_word_file_drops_control_characters_too() -> None:
    lines = ["Ravi Kumar\x07", "Experience", "Data Engineer\x07, Example Bank, 2021 - 2024"]
    written, content = versions.consultant_docx(
        [*lines, "Ran Kafka\x1b jobs"], ["Kafka"], "Green card\x07"
    )
    texts = [p.text for p in docx.Document(io.BytesIO(content)).paragraphs]
    assert written == texts  # the parser view compares against exactly what was written
    assert texts == [
        "Ravi Kumar",
        "Work authorization: Green card",
        "Experience",
        "Example Bank | Data Engineer | 2021 - 2024",
        "Ran Kafka jobs",
        "Environment: Kafka",
    ]


async def test_co_parse_02_a_confirmed_client_settles_the_consultant_heading(
    pools: Pools, world: World
) -> None:
    role = "Bank Systems Analyst, Example Bank, 2021 - 2024"  # a company word in the title
    lines = (*RESUME[:3], role, *RESUME[4:])
    with signed_in_client("ravi@example.com", **KEY) as client:
        s = await setup(client, pools[0], f"Airflow and SQL. End client: {client_name()}.", lines)
        version = await approved(client, pools, s)
        url = f"/api/v1/documents/{version['id']}/docx"
        before = client.get(url, params={"layout": "consultant"})
        confirmed = client.put(
            f"/api/v1/resumes/{s.resume_id}/engagements/4", json={"client": "Example Bank"}
        )
        after = client.get(url, params={"layout": "consultant"})
    assert confirmed.status_code == 200, confirmed.text
    texts = [
        [p.text for p in docx.Document(io.BytesIO(a.content)).paragraphs] for a in (before, after)
    ]
    assert role in texts[0]
    assert "Example Bank | Bank Systems Analyst | 2021 - 2024" in texts[1]
    assert role not in texts[1]
