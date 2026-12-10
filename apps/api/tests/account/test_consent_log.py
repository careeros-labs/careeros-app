"""CO-FND-04: the person can see their own consent log (book security.md §5.3 "See who got my
data"): what they agreed to, the notice version and when, newest first; where a consent can be
withdrawn today, a link to that page. Nobody else's rows ever show. Fictional people."""

from datetime import UTC, datetime, timedelta

import psycopg

from tests.account.test_account import me
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.today.test_today import fresh_email

URL = "/api/v1/me/consents"
SHARES = "/api/v1/me/bench-card/shares"
SHARE = {"grantee": "Apex Staffing", "how": "copy", "fields": ["name", "title"]}


def test_co_fnd_04_the_log_lists_the_persons_consents_newest_first(
    admin_db: str, world: World
) -> None:
    with signed_in_client(fresh_email()) as client:
        user_id, workspace_id = me(client)
        open_share = client.post(SHARES, json=SHARE).json()
        gone = client.post(SHARES, json={**SHARE, "grantee": "Example Bank"}).json()
        client.post(f"{SHARES}/{gone['id']}/withdraw")
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(  # a kind this screen has no words for yet must still show
                "INSERT INTO consents (workspace_id, user_id, grantee, data_kind, purpose,"
                " notice_version, channel, granted_at) VALUES (%s, %s, 'careeros', 'mail',"
                " 'read_job_mail', 'v3', 'web', %s)",
                (workspace_id, user_id, datetime.now(UTC) + timedelta(minutes=1)),
            )
        listed = client.get(URL)
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert [i["kind"] for i in items] == [
        "read_job_mail",
        "vendor_submission_withdrawn",
        "vendor_submission",
        "vendor_submission",
        "privacy",
        "terms",
        "age_18_or_older",
    ]
    assert [i["given_at"] for i in items] == sorted((i["given_at"] for i in items), reverse=True)
    unknown, withdrawal, withdrawn, still_open, privacy, terms, adult = items
    assert (unknown["label"], unknown["version"], unknown["withdraw_path"]) == (
        "read_job_mail",
        "v3",
        None,
    )
    assert terms["label"] == "You accepted the terms of use"
    assert privacy["label"] == "You accepted the privacy notice"
    assert adult["label"] == "You confirmed you are 18 or older"
    assert terms["version"]
    assert privacy["version"]
    assert terms["grantee"] == "careeros"
    # Only a share still open can be withdrawn, on the submit card page where that already works.
    assert (still_open["id"], still_open["grantee"]) == (open_share["id"], "Apex Staffing")
    assert still_open["withdraw_path"] == "/money?tab=card"
    assert (withdrawn["id"], withdrawn["withdraw_path"]) == (gone["id"], None)
    assert (withdrawal["grantee"], withdrawal["withdraw_path"]) == ("Example Bank", None)
    # Accepting the terms has no withdraw page today (only deleting the account).
    assert {terms["withdraw_path"], privacy["withdraw_path"], adult["withdraw_path"]} == {None}


def test_co_fnd_04_a_share_made_in_another_workspace_has_no_withdraw_link(
    admin_db: str, world: World
) -> None:
    """The card page lists and withdraws only this workspace's shares, so the log links none
    from elsewhere."""
    with psycopg.connect(admin_db, autocommit=True) as conn:
        row = conn.execute(  # Ravi's share, made in Meera's workspace
            "INSERT INTO consents (workspace_id, user_id, grantee, data_kind, purpose, scope,"
            " channel) VALUES (%s, %s, 'Elsewhere Vendor', 'submit_card', 'vendor_submission',"
            " 'copy:name', 'web') RETURNING id",
            (world.meera.workspace_id, world.ravi.user_id),
        ).fetchone()
    assert row is not None
    try:
        with signed_in_client("ravi@example.com") as ravi:
            items = ravi.get(URL).json()["items"]
            shares = ravi.get(SHARES).json()["items"]
    finally:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("DELETE FROM consents WHERE id = %s", (row[0],))
    [elsewhere] = [i for i in items if i["id"] == str(row[0])]
    assert (elsewhere["kind"], elsewhere["withdraw_path"]) == ("vendor_submission", None)
    assert str(row[0]) not in [s["id"] for s in shares]  # the card page does not offer it either


def test_co_fnd_04_a_teammate_and_another_person_never_see_the_log(
    admin_db: str, world: World
) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        row = conn.execute(  # Meera's consent inside Ravi's workspace
            "INSERT INTO consents (workspace_id, user_id, grantee, data_kind, purpose, channel)"
            " VALUES (%s, %s, 'Teammate Vendor', 'submit_card', 'vendor_submission', 'web')"
            " RETURNING id",
            (world.ravi.workspace_id, world.meera.user_id),
        ).fetchone()
    assert row is not None
    try:
        with signed_in_client("ravi@example.com") as ravi:
            ravis = ravi.get(URL).json()["items"]
        with signed_in_client(fresh_email()) as stranger:
            strangers = stranger.get(URL).json()["items"]
    finally:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("DELETE FROM consents WHERE id = %s", (row[0],))
    assert str(row[0]) not in [i["id"] for i in ravis]
    assert ravis  # Ravi's own sign-up consents are there
    assert {i["grantee"] for i in ravis} >= {"careeros"}
    # A new person sees only their own three sign-up rows.
    assert sorted(i["kind"] for i in strangers) == ["age_18_or_older", "privacy", "terms"]


def test_co_fnd_04_the_log_needs_sign_in(admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        client.cookies.clear()
        assert client.get(URL).status_code == 401
