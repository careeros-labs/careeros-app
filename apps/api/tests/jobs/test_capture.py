"""Capture a job from any page as a private job of the workspace (S11, the browser extension).

Ravi sends a job from a page; it becomes his workspace's private job. Meera never sees it.
"""

import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid7

import httpx2
import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import by_link
from careeros_api.jobs.capture import canonical_url
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import PageNotReadableError, UrlNotAllowedError
from tests.conftest import World
from tests.identity.test_extension_sign_in import as_extension, code_for, exchange, ravi
from tests.support.client import signed_in_client
from tests.support.jobs import seed

CAPTURE = "/api/v1/jobs/capture"


def new_marker() -> str:
    return f"zq{uuid7().hex[-10:]}"


def posting(marker: str, **changes: Any) -> dict[str, Any]:
    base = {
        "title": f"Python Developer {marker}",
        "company": "Example Bank",
        "location": "Remote - United States",
        "employment_type": "CONTRACTOR",
        "pay_text": "Rate: $70/hr C2C",
        "date_posted": "2026-12-01",
        "apply_url": f"https://careers.example.com/{marker}/apply",
        "description": "<p>Build APIs in Python.</p><p>Corp to corp is fine.</p>",
    }
    return {**base, **changes}


def stored(admin_db: str, job_id: str) -> tuple[Any, ...]:
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT owner_workspace_id, source, url, apply_url, title, raw_text, raw_json::text,"
            " posted_at, company_id FROM jobs WHERE id = %s",
            (job_id,),
        ).fetchone()
    assert row is not None
    return row


@pytest.mark.parametrize(
    ("given", "canonical"),
    [
        (
            "HTTPS://Careers.Example.COM:443/Jobs/42?utm_source=li&id=7&gclid=x&fbclid=y#apply",
            "https://careers.example.com/Jobs/42?id=7",
        ),
        ("https://careers.example.com/jobs/42?utm_medium=a", "https://careers.example.com/jobs/42"),
        (
            "https://careers.example.com/j?b=2&a=1&utm=keep",
            "https://careers.example.com/j?b=2&a=1&utm=keep",
        ),
    ],
)
def test_co_src_06_canonical_url_drops_tracking_keeps_the_rest(given: str, canonical: str) -> None:
    assert canonical_url(given) == canonical


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "ftp://careers.example.com/job",
        "file:///etc/passwd",
        "http://127.0.0.1/job",
        "http://10.1.2.3/job",
        "http://[::1]/job",
        "http://0177.0.0.1/job",
        "http://0x7f.1/job",
        "http://127.1/job",
        "http://localhost/job",
        "http://intranet/job",
        "https://ravi:secret@careers.example.com/job",
        "https://careers.example.com:8443/job",
    ],
)
def test_co_src_06_links_we_would_never_open_are_refused(url: str) -> None:
    with pytest.raises(UrlNotAllowedError):
        canonical_url(url)


def test_co_src_06_cookie_capture_is_private_with_facts_then_same_link_returns_it(
    world: World, admin_db: str
) -> None:
    marker = new_marker()
    url = f"https://careers.example.com/{marker}?utm_source=linkedin&id=9#top"
    with signed_in_client("ravi@example.com") as client:
        first = client.post(CAPTURE, json={"url": url, "posting": posting(marker)})
        assert first.status_code == 201, first.text
        card = first.json()
        again = client.post(
            CAPTURE,
            json={
                "url": f"https://Careers.Example.com/{marker}?id=9&utm_campaign=x&gclid=1",
                "posting": posting(marker, title="Something else"),
            },
        )
        assert again.status_code == 200, again.text
        assert again.json()["id"] == card["id"]
        assert again.json()["title"] == f"Python Developer {marker}"  # the first capture is kept
        found = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
        assert [item["id"] for item in found] == [card["id"]]
        detail = client.get(f"/api/v1/jobs/{card['id']}").json()
    assert card["title"] == f"Python Developer {marker}"
    assert card["company"] is None  # never a shared company made from a page's words
    assert card["company_as_given"]["value"] == "Example Bank"
    assert card["pay"]["min"] == {"amount": "70", "currency": "USD", "period": "hour"}
    assert "c2c" in card["tax_terms"]["value"]
    assert card["employment_type"]["value"] == ["contract"]
    assert card["workplace"] == "remote"
    assert card["apply_url"] == f"https://careers.example.com/{marker}/apply"
    assert datetime.fromisoformat(card["posted_at"]) == datetime(2026, 12, 1, tzinfo=UTC)
    assert detail["source"]["url"] == f"https://careers.example.com/{marker}?id=9"
    assert "Build APIs in Python." in detail["description"]
    assert "<p>" not in detail["description"]
    owner, source, *_ = stored(admin_db, card["id"])
    assert (owner, source) == (world.ravi.workspace_id, "capture")


@pytest.mark.anyio
async def test_co_src_06_bearer_capture_then_save_with_the_same_token(
    world: World, admin_db: str
) -> None:
    marker = new_marker()
    with ravi() as client:
        code = code_for(client, scope="jobs:save")
        as_extension(client)
        access = exchange(client, code).json()["access_token"]
        bearer = {"Authorization": f"Bearer {access}"}
        captured = client.post(
            CAPTURE,
            json={"url": f"https://careers.example.com/{marker}", "posting": posting(marker)},
            headers=bearer,
        )
        assert captured.status_code == 201, captured.text
        saved = client.post(
            "/api/v1/applications", json={"job_id": captured.json()["id"]}, headers=bearer
        )
    assert saved.status_code == 201, saved.text
    assert saved.json()["job"]["company_name"] == "Example Bank"
    assert stored(admin_db, captured.json()["id"])[0] == world.ravi.workspace_id


def test_co_src_06_bearer_without_jobs_save_is_refused(world: World) -> None:
    with ravi() as client:
        code = code_for(client, scope="fill:read")
        as_extension(client)
        access = exchange(client, code).json()["access_token"]
        response = client.post(
            CAPTURE,
            json={"url": "https://careers.example.com/x", "posting": posting(new_marker())},
            headers={"Authorization": f"Bearer {access}"},
        )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "insufficient_scope"


def test_co_src_06_cookie_without_csrf_or_sign_in_is_refused(world: World) -> None:
    body = {"url": "https://careers.example.com/x", "posting": posting(new_marker())}
    with signed_in_client("ravi@example.com") as client:
        client.headers.pop("X-CSRF-Token")
        assert client.post(CAPTURE, json=body).status_code == 403
        client.cookies.clear()
        assert client.post(CAPTURE, json=body).status_code == 401


@pytest.mark.anyio
async def test_co_src_06_a_public_job_with_that_link_is_returned_no_copy(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        public_id = client.get("/api/v1/jobs/search", params={"q": f"Java Developer {marker}"})
        expected = public_id.json()["items"][0]["id"]
        by_url = client.post(
            CAPTURE,
            json={
                "url": f"https://jobs.example.com/{marker}/1?utm_source=x",
                "posting": posting(marker),
            },
        )
        by_apply_url = client.post(
            CAPTURE, json={"url": f"https://jobs.example.com/{marker}/1/apply"}
        )
    assert (by_url.status_code, by_url.json()["id"]) == (200, expected)
    assert (by_apply_url.status_code, by_apply_url.json()["id"]) == (200, expected)
    with psycopg.connect(admin_db) as conn:
        copies = conn.execute(
            "SELECT count(*) FROM jobs WHERE source = 'capture' AND url LIKE %s",
            (f"%{marker}%",),
        ).fetchone()
    assert copies == (0,)


@pytest.mark.anyio
async def test_h7_meera_never_sees_ravis_captured_job(
    world: World, app_pool: AsyncConnectionPool
) -> None:
    marker = new_marker()
    url = f"https://careers.example.com/{marker}"
    with signed_in_client("ravi@example.com") as client:
        job_id = client.post(CAPTURE, json={"url": url, "posting": posting(marker)}).json()["id"]
    with signed_in_client("meera@example.com") as client:
        assert client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"] == []
        assert client.get(f"/api/v1/jobs/{job_id}").status_code == 404
        saved = client.post("/api/v1/applications", json={"job_id": job_id})
        assert saved.status_code == 404
        # Meera capturing the same link gets her own private copy, not Ravi's.
        hers = client.post(CAPTURE, json={"url": url, "posting": posting(marker)})
        assert hers.status_code == 201
        assert hers.json()["id"] != job_id
        mine = client.get("/api/v1/applications", params={"limit": 100}).json()["items"]
        assert job_id not in [item["job"]["id"] for item in mine]
    async with scoped_tx(
        app_pool, user_id=world.meera.user_id, workspace_id=world.meera.workspace_id
    ) as conn:
        cur = await conn.execute("SELECT count(*) FROM job_facts WHERE job_id = %s", (job_id,))
        assert await cur.fetchone() == (0,)


def test_co_src_06_hostile_fields_are_cleaned_or_dropped(world: World, admin_db: str) -> None:
    marker = new_marker()
    hostile = posting(
        marker,
        title=f"<b>Data\x00 Engineer</b> {marker}",
        company="Example\x00 <script>alert(1)</script>Corp",
        apply_url="javascript:alert(document.cookie)",
        date_posted="next tuesday",
        description="<script>steal()</script><p>Real\x00 work.</p>" + "x" * 1_000_000,
    )
    with signed_in_client("ravi@example.com") as client:
        response = client.post(
            CAPTURE, json={"url": f"https://careers.example.com/{marker}", "posting": hostile}
        )
        # Sent by hand: a lone surrogate (\ud800) is valid JSON, not valid text: refused, no crash.
        broken = client.post(
            CAPTURE,
            content=json.dumps({"url": "https://careers.example.com/x", "text": "a\ud800"}),
            headers={"Content-Type": "application/json"},
        )
        assert broken.status_code == 422
        assert response.status_code == 201, response.text
        future = client.post(
            CAPTURE,
            json={
                "url": f"https://careers.example.com/{marker}/2",
                "posting": posting(
                    marker, date_posted="9999-12-31", apply_url="http://127.0.0.1/apply"
                ),
            },
        )
        assert future.status_code == 201, future.text
    card = response.json()
    assert card["title"] == f"Data Engineer {marker}"
    assert card["apply_url"] is None
    assert card["posted_at"] is None
    assert "<" not in card["company_as_given"]["value"]
    assert future.json()["posted_at"] is None  # a date in the future is never shown
    assert future.json()["apply_url"] is None  # a private address is never kept
    _, _, _, apply_url, title, raw_text, raw_json, posted_at, company_id = stored(
        admin_db, card["id"]
    )
    assert (apply_url, posted_at, company_id) == (None, None, None)
    assert "\x00" not in title + raw_text + raw_json
    assert "<script" not in raw_text + raw_json
    assert "Real work." in raw_text
    assert len(raw_text) <= 200_000


def test_co_src_06_pasted_text_only_uses_its_first_line_as_title(world: World) -> None:
    marker = new_marker()
    text = f"\n  Senior QA Analyst {marker}\nW2 only. Pay: $55/hr.\n"
    with signed_in_client("ravi@example.com") as client:
        response = client.post(
            CAPTURE, json={"url": f"https://careers.example.com/{marker}", "text": text}
        )
    assert response.status_code == 201, response.text
    card = response.json()
    assert card["title"] == f"Senior QA Analyst {marker}"
    assert card["company_as_given"]["value"] is None
    assert card["tax_terms"]["value"] == ["w2_only"]
    assert card["pay"]["min"]["amount"] == "55"


PUBLIC_IP = "93.184.216.34"
JOB_TEXT = (
    "Responsibilities: build and run Python APIs for a bank. Requirements: five years of"
    " experience, SQL, Docker. Apply with your resume. Corp to corp is fine. Rate: $70/hr. "
) * 3


async def public_only(host: str, port: int) -> list[str]:
    return [PUBLIC_IP]


class Web:
    """A fake internet: answers by URL, remembers what was asked."""

    def __init__(self, answers: dict[str, httpx2.Response]) -> None:
        self.answers = answers
        self.asked: list[str] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        url = f"https://{request.headers['host']}{request.url.raw_path.decode()}"
        self.asked.append(url)
        return self.answers.get(url, httpx2.Response(404))

    def client(self) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=httpx2.MockTransport(self.handle))


def page(body: str) -> httpx2.Response:
    return httpx2.Response(200, text=body, headers={"content-type": "text/html"})


def link_only(web: Web, url: str, **kw: Any) -> Any:
    with signed_in_client(
        "ravi@example.com", page_http=web.client(), page_resolver=public_only
    ) as client:
        first = client.post(CAPTURE, json={"url": url})
        again = client.post(CAPTURE, json={"url": url}) if kw.get("twice") else None
        return first, again


def test_co_src_06_greenhouse_link_alone_is_read_from_its_board(world: World) -> None:
    api = "https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true"
    rows = {
        "jobs": [
            {
                "id": 4242,
                "title": "Platform Engineer",
                "content": JOB_TEXT,
                "absolute_url": "https://boards.greenhouse.io/acme/jobs/4242",
                "location": {"name": "Remote"},
            },
            {
                "id": 1,
                "title": "Other",
                "content": "x",
                "absolute_url": "https://boards.greenhouse.io/acme/jobs/1",
            },
        ]
    }
    web = Web({api: httpx2.Response(200, json=rows, headers={"content-type": "application/json"})})
    first, _ = link_only(web, "https://boards.greenhouse.io/acme/jobs/4242?utm_source=x")
    assert first.status_code == 201, first.text
    assert first.json()["title"] == "Platform Engineer"
    assert web.asked == [api]


def test_co_src_06_lever_link_alone_is_read_from_its_board(world: World) -> None:
    api = "https://api.lever.co/v0/postings/acme?mode=json"
    rows = [
        {
            "id": "ab12-cd34",
            "text": "Site Reliability Engineer",
            "descriptionPlain": JOB_TEXT,
            "hostedUrl": "https://jobs.lever.co/acme/ab12-cd34",
        }
    ]
    web = Web({api: httpx2.Response(200, json=rows, headers={"content-type": "application/json"})})
    first, _ = link_only(web, "https://jobs.lever.co/acme/ab12-cd34")
    assert first.status_code == 201, first.text
    assert first.json()["title"] == "Site Reliability Engineer"
    assert web.asked == [api]


@pytest.mark.anyio
async def test_co_src_06_a_host_that_stays_busy_gives_422_without_a_fetch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    waits: list[float] = []

    async def no_sleep(seconds: float) -> None:
        waits.append(seconds)

    async def busy(host: str) -> int | None:
        return 5

    monkeypatch.setattr("anyio.sleep", no_sleep)
    web = Web({})
    with pytest.raises(PageNotReadableError):
        await by_link.read_link(web.client(), public_only, busy, "k", "https://busy.example.com/j")
    assert waits == [5, 5, 5]
    assert web.asked == []


def test_co_src_06_unknown_site_with_job_data_makes_a_job(world: World) -> None:
    host = f"{new_marker()}.example.com"
    ld = json.dumps(
        {
            "@type": "JobPosting",
            "title": "Data Engineer",
            "description": JOB_TEXT,
            "hiringOrganization": {"name": "Example Bank"},
        }
    )
    body = f'<html><script type="application/ld+json">{ld}</script></html>'
    web = Web({f"https://{host}/careers/7": page(body)})
    first, _ = link_only(web, f"https://{host}/careers/7")
    assert first.status_code == 201, first.text
    assert first.json()["title"] == "Data Engineer"


def test_co_src_06_same_link_twice_is_one_job(world: World) -> None:
    host = f"{new_marker()}.example.com"
    body = f"<html><title>Backend Developer</title><body>{JOB_TEXT}</body></html>"
    web = Web({f"https://{host}/j": page(body)})
    first, again = link_only(web, f"https://{host}/j", twice=True)
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["id"] == again.json()["id"]
    assert first.json()["title"] == "Backend Developer"
    assert len(web.asked) == 1  # the second click reads nothing


@pytest.mark.parametrize(
    "answer",
    [
        page("<html><title>News</title><body>The mayor opened a park today. " * 30 + "</body>"),
        page("<html><body>Short.</body></html>"),
        httpx2.Response(403),
        httpx2.Response(404),
        httpx2.Response(500),
    ],
)
def test_co_src_06_a_page_that_is_not_a_job_is_422(world: World, answer: httpx2.Response) -> None:
    host = f"{new_marker()}.example.com"
    first, _ = link_only(Web({f"https://{host}/p": answer}), f"https://{host}/p")
    assert first.status_code == 422, first.text
    assert first.json()["error"]["code"] == "page_not_readable"


@pytest.mark.parametrize(
    "url",
    ["file:///etc/passwd", "http://localhost/job", "http://127.0.0.1/job", "http://10.0.0.5/j"],
)
def test_co_src_06_private_and_non_web_links_are_never_read(world: World, url: str) -> None:
    web = Web({})
    first, _ = link_only(web, url)
    assert first.status_code == 422
    assert first.json()["error"]["code"] == "url_not_allowed"
    assert web.asked == []


def test_co_src_06_a_name_that_resolves_to_a_private_address_is_never_read(world: World) -> None:
    async def inside(host: str, port: int) -> list[str]:
        return ["10.0.0.9"]

    web = Web({})
    with signed_in_client("ravi@example.com", page_http=web.client(), page_resolver=inside) as c:
        response = c.post(CAPTURE, json={"url": f"https://{new_marker()}.example.com/j"})
    assert response.status_code == 422
    assert web.asked == []


@pytest.mark.parametrize(
    "body",
    [
        {"posting": {"company": "Example Bank"}},
        {"posting": {"title": "  <b></b> "}},
        {"text": "   "},
        {"posting": {"title": "Dev", "salary": "1"}},  # unknown fields are refused
        {"text": "x" * 200_001},
    ],
)
def test_co_src_06_no_title_and_no_text_is_refused(world: World, body: dict[str, Any]) -> None:
    with signed_in_client("ravi@example.com") as client:
        response = client.post(CAPTURE, json={"url": "https://careers.example.com/x", **body})
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_failed"


@pytest.mark.parametrize(
    "url", ["javascript:alert(1)", "http://192.168.1.1/job", "http://localhost:80/job"]
)
def test_co_src_06_link_not_allowed_is_422(world: World, url: str) -> None:
    with signed_in_client("ravi@example.com") as client:
        response = client.post(CAPTURE, json={"url": url, "posting": posting(new_marker())})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "url_not_allowed"


@pytest.mark.anyio
async def test_h7_app_role_may_add_only_its_own_private_jobs(
    world: World, app_pool: AsyncConnectionPool, ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with psycopg.connect(admin_db) as admin:
        public = admin.execute(
            "SELECT id FROM jobs WHERE source_job_id = %s", (f"{marker}-1",)
        ).fetchone()
    assert public is not None
    insert = (
        "INSERT INTO jobs (source, source_job_id, url, title, raw_text, raw_json, content_hash,"
        " first_seen_at, last_seen_at, owner_workspace_id)"
        " VALUES ('capture', %s, 'https://x.example', 't', 't', '{}', '\\x00', now(), now(), %s)"
    )
    for owner in (None, world.meera.workspace_id):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            async with scoped_tx(
                app_pool, user_id=world.ravi.user_id, workspace_id=world.ravi.workspace_id
            ) as conn:
                await conn.execute(insert, (new_marker(), owner))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        async with scoped_tx(
            app_pool, user_id=world.ravi.user_id, workspace_id=world.ravi.workspace_id
        ) as conn:
            await conn.execute("UPDATE jobs SET title = 'changed' WHERE false")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        async with scoped_tx(
            app_pool, user_id=world.ravi.user_id, workspace_id=world.ravi.workspace_id
        ) as conn:
            await conn.execute(
                "INSERT INTO job_facts (job_id, schema_version, rules_version, facts, enriched_at)"
                " VALUES (%s, 1, 'x', '{}', now())",
                (public[0],),
            )
