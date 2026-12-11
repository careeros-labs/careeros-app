"""No personal table can be forgotten by "Download everything": every table that holds a
person's or a workspace's rows is either in the export or listed here with the reason it is not."""

import json
from datetime import UTC, datetime
from uuid import uuid7

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.account.service import EXPORTED, build_export
from careeros_api.identity import Principal
from careeros_api.platform import crypto
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World
from tests.profile.test_contact import new_profile
from tests.support.client import signed_in_client

KEK = crypto.load_kek(Settings(data_key=DATA_KEY))

# Kept out of the export on purpose. Each needs a reason a reader agrees with.
NOT_EXPORTED = {
    "sessions": "sign-in sessions: secrets for this browser, not the person's data",
    "user_keys": "the person's data key, wrapped: exporting it would leak the lock",
    "key_shreds": "only that a key was shredded and when; it exists after the account is gone",
    "memberships": "which workspace the person is in; the export is of that workspace",
    "account_exports": "the export files themselves",
    "account_deletions": "the pending delete request; shown in Settings",
    "auth_identities": "which Google account signs you in; your email is in the account part",
    "oauth_codes": "one-minute sign-in codes for the browser extension: secrets",
    "oauth_grants": "connected apps' token fingerprints: secrets; listed in Settings",
    "tasks": "the server's own background jobs, not the person's data",
    "unsubscribe_tokens": "hashed one-click unsubscribe links: secrets",
    "live_events": "notices to open pages (ids only, kept 7 days); what changed is exported",
}


def test_co_adm_01_every_personal_table_is_exported_or_explained(admin_db: str) -> None:
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT DISTINCT table_name FROM information_schema.columns"
            " WHERE table_schema = 'public'"
            " AND column_name IN ('user_id', 'workspace_id', 'owner_workspace_id')"
        ).fetchall()
    personal = {r[0] for r in rows} - {"users", "workspaces"}
    assert not (set(EXPORTED) & set(NOT_EXPORTED)), "a table is both exported and not"
    missing = sorted(personal - set(EXPORTED) - set(NOT_EXPORTED))
    assert missing == [], f"add these to EXPORTED or NOT_EXPORTED (with a reason): {missing}"
    stale = sorted((set(EXPORTED) | set(NOT_EXPORTED)) - personal)
    assert stale == [], f"these tables no longer hold personal rows: {stale}"


@pytest.mark.anyio
async def test_co_adm_01_export_holds_money_and_mail_rows_opened(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    secret = f"RTR text {uuid7().hex[-8:]}"
    with signed_in_client("ravi@example.com") as client:
        client.post(
            "/api/v1/rtr",
            json={"vendor": "Apex Staffing", "title": "SRE", "rtr_text": secret},
            headers={"Idempotency-Key": str(uuid7())},
        )
        offer = client.post(
            "/api/v1/offers", json={"tax_term": "c2c", "rate_amount": "85", "notes": secret}
        ).json()
        contract = client.post(
            f"/api/v1/offers/{offer['id']}/accept",
            json={"start_date": "2026-01-05"},
            headers={"Idempotency-Key": str(uuid7())},
        ).json()
        client.post(
            "/api/v1/timesheets",
            json={"contract_id": contract["id"], "week_start": "2026-01-05", "hours": "40"},
        )
        client.post(
            "/api/v1/invoices",
            json={
                "contract_id": contract["id"],
                "number": f"INV-{uuid7().hex[-6:]}",
                "period_start": "2026-01-05",
                "period_end": "2026-01-11",
                "amount": "3400.00",
            },
        )
        number = f"PL-{uuid7().hex[-8:]}"
        client.post(
            "/api/v1/insurance/policies",
            json={
                "kind": "professional_liability",
                "insurer": "Example Mutual",
                "policy_number": number,
                "limit_amount": "1000000",
                "expires_on": "2027-06-30",
            },
        )
        client.post(
            f"/api/v1/contracts/{contract['id']}/insurance",
            json={"kind": "professional_liability", "minimum_amount": "2000000"},
        )
    who = Principal(world.ravi.user_id, world.ravi.workspace_id, b"")
    data = json.loads(await build_export(app_pool, KEK, who, datetime.now(UTC)))
    money = data["money"]
    # The person's own download: the policy number whole, not masked as on screen.
    assert number in [p["policy_number"] for p in money["insurance"]]
    assert secret in [r["rtr_text"] for r in money["rtrs"]]
    assert "Apex Staffing" in [v["name"] for v in money["vendors"]]
    assert secret in [o["notes"] for o in money["offers"]]
    ours = next(c for c in money["contracts"] if c["id"] == contract["id"])
    assert len(ours["terms"]["items"]) == 11
    assert [t["week_start"] for t in ours["timesheets"]] == ["2026-01-05"]
    assert [(r["kind"], r["minimum_amount"]) for r in ours["insurance"]] == [
        ("professional_liability", "2000000.00")
    ]
    assert contract["id"] in [i["contract_id"] for i in money["invoices"]]
    assert set(data["mail"]) == {"mailbox", "messages", "job_sources", "suggestions"}


def test_co_adm_01_one_unreadable_mail_field_does_not_stop_the_export() -> None:
    from careeros_api.mail.export import open_field
    from careeros_api.mail.repo import Scope

    who = Scope(uuid7(), uuid7())
    row: dict[str, object] = {"id": uuid7(), "body_enc": b"not a sealed value at all"}
    assert open_field(b"k" * 32, row, who, "mail_messages", "body_enc") is None
    assert row["unreadable"] == ["body"]
    assert "body_enc" not in row


@pytest.mark.anyio
async def test_l1_export_holds_the_permit_dates_opened(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    with signed_in_client("ravi@example.com") as client:
        saved = client.put(
            "/api/v1/me/status/ead_end", json={"ends_on": "2027-06-30", "consent": True}
        )
        assert saved.status_code == 200, saved.text
    who = Principal(world.ravi.user_id, world.ravi.workspace_id, b"")
    data = json.loads(await build_export(app_pool, KEK, who, datetime.now(UTC)))
    clocks = {c["kind"]: c["ends_on"] for c in data["work_permits"]["clocks"]}
    assert clocks["ead_end"] == "2027-06-30"


@pytest.mark.anyio
async def test_co_usr_06_export_names_tn_e3_next_to_the_shared_grace_date_keys(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    with signed_in_client("ravi@example.com") as client:
        pid = new_profile(client)
        body = {
            "work_status": "other",
            "work_status_consent": True,
            "work_status_detail": "e3",
            "h1b_last_work_day": "2026-12-01",
        }
        assert client.put(f"/api/v1/profiles/{pid}/preferences", json=body).status_code == 200
    who = Principal(world.ravi.user_id, world.ravi.workspace_id, b"")
    data = json.loads(await build_export(app_pool, KEK, who, datetime.now(UTC)))
    profile = next(p for p in data["profiles"] if p["id"] == pid)
    assert profile["preferences"]["work_status_detail"] == "e3"
    assert profile["preferences"]["h1b_last_work_day"] == "2026-12-01"
    assert profile["grace_dates_note"].startswith("For a TN or E-3 status")


@pytest.mark.anyio
async def test_l1_export_holds_the_opt_counter_opened(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    with signed_in_client("ravi@example.com") as client:
        saved = client.put(
            "/api/v1/me/status/unemployment",
            json={
                "opt_start": "2026-06-01",
                "sevis_days": 12,
                "sevis_as_of": "2026-07-01",
                "consent": True,
            },
        )
        assert saved.status_code == 200, saved.text
    who = Principal(world.ravi.user_id, world.ravi.workspace_id, b"")
    data = json.loads(await build_export(app_pool, KEK, who, datetime.now(UTC)))
    counter = data["work_permits"]["unemployment"]
    assert (counter["opt_start"], counter["sevis_days"]) == ("2026-06-01", 12)


@pytest.mark.anyio
async def test_d7_export_holds_the_receipts_opened(
    app_pool: AsyncConnectionPool, ingest_pool: AsyncConnectionPool, world: World
) -> None:
    import base64

    from tests.support.jobs import seed

    marker = await seed(ingest_pool)
    words = f"Confirmation {uuid7().hex[-8:]}"
    png = b"\x89PNG\r\n\x1a\n" + b"\x01" * 32
    with signed_in_client("ravi@example.com") as client:
        job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]["id"]
        app = client.post("/api/v1/applications", json={"job_id": job}).json()
        base = f"/api/v1/applications/{app['id']}/receipts"
        client.post(f"{base}/posting")
        client.post(f"{base}/text", json={"text": words})
        client.post(f"{base}/files", files={"file": ("done.png", png, "image/png")})
    who = Principal(world.ravi.user_id, world.ravi.workspace_id, b"")
    data = json.loads(await build_export(app_pool, KEK, who, datetime.now(UTC)))
    ours = [r for r in data["receipts"] if r["application_id"] == app["id"]]
    by_kind = {r["kind"]: r for r in ours}
    assert marker in by_kind["posting"]["body"]["title"]
    assert by_kind["confirmation_text"]["body"] == words
    assert base64.b64decode(by_kind["file"]["body_base64"]) == png


@pytest.mark.anyio
async def test_j4b_export_holds_every_approved_split(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    split = {
        "direct_employer": 30,
        "staffing_vendor": 40,
        "vendor_mail": 20,
        "referral": 5,
        "other": 5,
    }
    with signed_in_client("ravi@example.com") as client:
        made = client.post("/api/v1/insights/channels/plan", json={"shares": split})
        assert made.status_code == 201, made.text
    who = Principal(world.ravi.user_id, world.ravi.workspace_id, b"")
    data = json.loads(await build_export(app_pool, KEK, who, datetime.now(UTC)))
    assert split in [plan["shares"] for plan in data["channel_plans"]]


@pytest.mark.anyio
async def test_h12_export_holds_the_evidence_opened(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    action = f"Rewrote the nightly joins {uuid7().hex[-8:]}"
    with signed_in_client("ravi@example.com") as client:
        made = client.post("/api/v1/evidence", json={"action": action, "skills": ["Spark"]})
        assert made.status_code == 201, made.text
    who = Principal(world.ravi.user_id, world.ravi.workspace_id, b"")
    data = json.loads(await build_export(app_pool, KEK, who, datetime.now(UTC)))
    assert action in [item["action"] for item in data["evidence"]]


@pytest.mark.anyio
async def test_h12_export_holds_the_case_studies_opened(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    title = f"Faster loads {uuid7().hex[-8:]}"
    with signed_in_client("ravi@example.com") as client:
        story = client.post("/api/v1/evidence", json={"action": "Rewrote the joins."}).json()
        made = client.post(
            "/api/v1/case-studies", json={"title": title, "evidence_ids": [story["id"]]}
        )
        assert made.status_code == 201, made.text
    who = Principal(world.ravi.user_id, world.ravi.workspace_id, b"")
    data = json.loads(await build_export(app_pool, KEK, who, datetime.now(UTC)))
    assert title in [study["title"] for study in data["case_studies"]]
