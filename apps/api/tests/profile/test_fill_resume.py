"""The resume file the browser extension attaches to a job form (CO-APP-02 upload). It is the
person's own newest upload, byte for byte, never stored by the extension. Fictional people."""

from uuid import uuid7

from tests.conftest import World
from tests.profile.test_contact import bearer, person
from tests.support.files import pdf_with_lines

FILL_RESUME = "/api/v1/profiles/default/fill-resume"


def upload(client: object, name: str = "ravi-kumar.pdf") -> bytes:
    pdf = pdf_with_lines("Ravi Kumar", "Data Engineer", f"Ref {uuid7().hex[-8:]}")
    made = client.post("/api/v1/resumes", files={"file": (name, pdf, "application/pdf")})  # type: ignore[attr-defined]
    assert made.status_code in (200, 201), made.text
    return pdf


def test_co_app_02_the_newest_resume_comes_back_byte_for_byte(world: World) -> None:
    with person("ravi.fillresume1@example.com") as client:
        upload(client, "old.pdf")
        pdf = upload(client)
        answer = client.get(FILL_RESUME)
    assert answer.status_code == 200, answer.text
    assert answer.content == pdf
    assert answer.headers["content-type"] == "application/pdf"
    assert answer.headers["content-disposition"] == 'attachment; filename="ravi-kumar.pdf"'
    assert answer.headers["cache-control"] == "no-store"


def test_co_app_02_the_extension_token_reads_it(world: World) -> None:
    with person("ravi.fillresume2@example.com") as client:
        pdf = upload(client)
        token = bearer(client, "fill:read")
        answer = client.get(FILL_RESUME, headers=token)
    assert answer.status_code == 200, answer.text
    assert answer.content == pdf


def test_co_app_02_no_resume_yet_is_not_found(world: World) -> None:
    with person("ravi.fillresume3@example.com") as client:
        assert client.get(FILL_RESUME).status_code == 404


def test_co_app_02_never_someone_elses_resume(world: World) -> None:
    with person("ravi.fillresume4@example.com") as ravi:
        upload(ravi)
    with person("meera.fillresume4@example.com") as meera:
        assert meera.get(FILL_RESUME).status_code == 404


def test_co_app_02_the_file_name_is_safe_in_a_header() -> None:
    from careeros_api.profile.router import _header_name

    assert _header_name('ravi "cv".pdf') == "ravi _cv_.pdf"
    assert _header_name("ravi\r\nX-Evil: 1.pdf") == "ravi__X-Evil: 1.pdf"
    assert _header_name("rávi.pdf") == "r_vi.pdf"
    assert _header_name("\n") == "resume"
