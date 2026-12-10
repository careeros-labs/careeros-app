"""Contract files: the person's own contract, work order or RTR file kept on a contract, sealed with
their own data key, never read for text, and only ever given back to them (CO-CTR-03)."""

from typing import Any
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient

from careeros_api.offers.contract_files import safe_name
from careeros_api.profile.resume_text import DOCX, PDF
from tests.conftest import World
from tests.offers.test_contract_life import contract
from tests.profile.test_resume_limits import many_paragraphs_docx
from tests.support.client import signed_in_client
from tests.support.files import docx_with, flate_bomb_pdf, pdf_with_lines, zip_bomb


def files_url(made: Any) -> str:
    return f"/api/v1/contracts/{made['id']}/files"


def attach(
    client: TestClient, made: Any, name: str, body: bytes, kind: str = "contract", **form: str
) -> Any:
    return client.post(
        files_url(made), files={"file": (name, body, "x")}, data={"kind": kind, **form}
    )


def test_co_ctr_03_pdf_and_docx_are_listed_and_come_back_byte_for_byte(world: World) -> None:
    pdf = pdf_with_lines("Statement of work", "Rate 85 per hour")
    word = docx_with(["Work order 7"], [["End client", "Example Bank"]])
    with signed_in_client("ravi@example.com") as client:
        made = contract(client)
        first = attach(client, made, "msa.pdf", pdf, label="Signed MSA")
        second = attach(client, made, "wo.docx", word, kind="work_order")
        listed = client.get(files_url(made))
        got_pdf = client.get(f"{files_url(made)}/{first.json()['id']}")
        got_word = client.get(f"{files_url(made)}/{second.json()['id']}")
    assert (first.status_code, second.status_code) == (201, 201), first.text
    assert first.json() | {"id": None, "created_at": None} == {
        "id": None,
        "contract_id": made["id"],
        "kind": "contract",
        "label": "Signed MSA",
        "name": "msa.pdf",
        "size_bytes": len(pdf),
        "content_type": PDF,
        "created_at": None,
    }
    assert [(f["name"], f["kind"]) for f in listed.json()["items"]] == [
        ("wo.docx", "work_order"),
        ("msa.pdf", "contract"),
    ]
    assert (got_pdf.content, got_word.content) == (pdf, word)
    assert got_pdf.headers["content-type"] == PDF
    assert got_word.headers["content-type"] == DOCX
    assert got_pdf.headers["content-disposition"] == 'attachment; filename="msa.pdf"'
    assert got_pdf.headers["cache-control"] == "no-store"


def test_co_ctr_03_the_stored_row_holds_no_plain_name_or_bytes(world: World, admin_db: str) -> None:
    secret = f"Example Bank rate {uuid7().hex[-8:]}"
    pdf = pdf_with_lines(secret)
    with signed_in_client("ravi@example.com") as client:
        made = contract(client)
        file = attach(client, made, f"{secret}.pdf", pdf).json()
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT name_enc, data_enc, row_to_json(f)::text FROM contract_files f WHERE id = %s",
            (file["id"],),
        ).fetchone()
    assert row is not None
    name_enc, data_enc, whole = row
    assert secret.encode() not in bytes(name_enc) + bytes(data_enc)
    assert pdf not in bytes(data_enc)
    assert secret not in whole


@pytest.mark.parametrize(
    ("name", "body", "status", "reason"),
    [
        ("notes.txt", b"just text", 415, None),
        ("fake.pdf", b"<html>not a pdf</html>", 415, None),
        ("huge.pdf", b"%PDF-" + b"0" * 10_000_001, 413, None),
        ("bomb.docx", zip_bomb(), 413, None),
        ("bomb.pdf", flate_bomb_pdf(), 415, None),
        ("busy.docx", many_paragraphs_docx(300_000), 415, "too complex to read"),
    ],
)
def test_co_ctr_03_the_resume_upload_limits_apply(
    world: World, name: str, body: bytes, status: int, reason: str | None
) -> None:
    with signed_in_client("ravi@example.com") as client:
        made = contract(client)
        refused = attach(client, made, name, body)
        listed = client.get(files_url(made)).json()["items"]
    assert refused.status_code == status, refused.text
    if reason:
        assert refused.json()["error"]["details"]["reason"] == reason
    assert listed == []


KINDS = [
    "msa",
    "work_order",
    "extension",
    "coi",
    "invoice",
    "timesheet",
    "rtr",
    "contract",
    "other",
]


def test_co_ctr_03_every_kind_is_kept(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        made = contract(client)
        answers = [attach(client, made, f"{k}.pdf", pdf_with_lines(k), kind=k) for k in KINDS]
        listed = client.get(files_url(made)).json()["items"]
    assert [a.status_code for a in answers] == [201] * len(KINDS)
    assert sorted(f["kind"] for f in listed) == sorted(KINDS)


@pytest.mark.parametrize("kind", ["passport", "unknown", "invoice_pdf", ""])
def test_co_ctr_03_a_kind_outside_the_list_is_refused(world: World, kind: str) -> None:
    with signed_in_client("ravi@example.com") as client:
        made = contract(client)
        refused = attach(client, made, "a.pdf", pdf_with_lines("x"), kind=kind)
    assert refused.status_code == 422


def test_co_ctr_03_the_owner_deletes_one_file(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        made = contract(client)
        keep = attach(client, made, "keep.pdf", pdf_with_lines("keep")).json()
        drop = attach(client, made, "drop.pdf", pdf_with_lines("drop")).json()
        gone = client.delete(f"{files_url(made)}/{drop['id']}")
        again = client.delete(f"{files_url(made)}/{drop['id']}")
        fetched = client.get(f"{files_url(made)}/{drop['id']}")
        left = client.get(files_url(made)).json()["items"]
    assert (gone.status_code, again.status_code, fetched.status_code) == (204, 404, 404)
    assert [f["id"] for f in left] == [keep["id"]]


def test_h7_another_person_gets_404_everywhere(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        made = contract(ravi)
        file = attach(ravi, made, "msa.pdf", pdf_with_lines("Ravi's MSA")).json()
    one = f"{files_url(made)}/{file['id']}"
    with signed_in_client("meera@example.com") as meera:
        mine = contract(meera)
        answers = [
            meera.get(files_url(made)),
            meera.get(one),
            meera.delete(one),
            attach(meera, made, "x.pdf", pdf_with_lines("x")),
            # Her own contract in the path does not open Ravi's file either.
            meera.get(f"{files_url(mine)}/{file['id']}"),
            meera.delete(f"{files_url(mine)}/{file['id']}"),
        ]
    assert [a.status_code for a in answers] == [404] * 6
    with signed_in_client("ravi@example.com") as ravi:
        assert ravi.get(one).status_code == 200


def test_co_ctr_03_writes_need_the_csrf_token_and_reads_a_sign_in(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        made = contract(client)
        file = attach(client, made, "msa.pdf", pdf_with_lines("x")).json()
        del client.headers["X-CSRF-Token"]
        no_csrf = attach(client, made, "b.pdf", pdf_with_lines("y"))
        no_csrf_delete = client.delete(f"{files_url(made)}/{file['id']}")
        client.cookies.clear()
        signed_out = [client.get(files_url(made)), client.get(f"{files_url(made)}/{file['id']}")]
    assert no_csrf.json()["error"]["code"] == "csrf_failed"
    assert no_csrf_delete.json()["error"]["code"] == "csrf_failed"
    assert [a.status_code for a in signed_out] == [401, 401]


def test_co_ctr_03_undoing_the_accept_removes_the_contracts_files(
    world: World, admin_db: str
) -> None:
    with signed_in_client("ravi@example.com") as client:
        made = contract(client)
        file = attach(client, made, "msa.pdf", pdf_with_lines("x")).json()
        undone = client.post(f"/api/v1/offers/{made['offer_id']}/accept/undo")
    assert undone.status_code == 204, undone.text
    with psycopg.connect(admin_db) as conn:
        left = conn.execute("SELECT count(*) FROM contract_files WHERE id = %s", (file["id"],))
        assert left.fetchone() == (0,)


def test_co_ctr_03_a_hostile_file_name_never_reaches_a_header(world: World) -> None:
    hostile = "../../x\r\nSet-Cookie: a=b.pdf"
    with signed_in_client("ravi@example.com") as client:
        made = contract(client)
        file = attach(client, made, hostile, pdf_with_lines("x")).json()
        got = client.get(f"{files_url(made)}/{file['id']}")
    assert got.status_code == 200
    assert "a" not in got.cookies
    disposition = got.headers["content-disposition"]
    assert disposition.startswith('attachment; filename="')
    assert disposition.endswith('.pdf"')
    assert not set(disposition[22:-1]) & set('/\\\r\n";:')


@pytest.mark.parametrize(
    ("name", "kind", "want"),
    [
        ("../../x\r\nSet-Cookie: a=b.pdf", PDF, "x__Set-Cookie_ a_b.pdf"),
        ('"quoted";.docx', DOCX, "_quoted__.docx"),
        ("Résumé contrat.pdf", PDF, "R_sum_ contrat.pdf"),
        ("..", PDF, "contract-file.pdf"),
        ("work order", DOCX, "work order.docx"),
        ("scan.docx", PDF, "scan.docx.pdf"),
    ],
)
def test_co_ctr_03_safe_download_names(name: str, kind: str, want: str) -> None:
    assert safe_name(name, kind) == want
