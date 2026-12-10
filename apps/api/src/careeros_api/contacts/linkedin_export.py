"""Reads Connections.csv from the user's own LinkedIn data export. Nothing is fetched from LinkedIn.

LinkedIn writes a few note lines above the header; exports made from 20 Dec 2026 lack the email,
company and position columns. Cells are only ever kept as text, so "=HYPERLINK(...)" stays text.
Ported from careeros network/desk.py (linkedin_suggestions): the header search and the columns.
"""

import csv
import io
from dataclasses import dataclass

from pydantic import ValidationError

from careeros_api.contacts.schemas import PersonIn
from careeros_api.platform.errors import UrlNotAllowedError
from careeros_api.platform.net import site_link

MAX_BYTES = 2_000_000
MAX_ROWS = 5000
HEADER = "First Name,"
CONTACT_COLUMNS = ("Email Address", "Company", "Position")
WORDS = {
    "name": "No name in this row.",
    "email": "The email address is not valid.",
    "company": "The company is longer than 160 characters.",
    "title": "The position is longer than 120 characters.",
}


@dataclass(frozen=True)
class Row:
    line: int
    name: str
    company: str | None
    title: str | None
    email: str | None
    linkedin_url: str | None
    person: PersonIn | None
    reason: str | None


class NotConnectionsError(ValueError):
    """Not the Connections.csv of a LinkedIn export, or more rows than we read."""


def read_connections(raw: bytes) -> tuple[list[Row], bool]:
    """(rows in file order, whether the file has the email / company / position columns)."""
    lines = raw.decode("utf-8-sig", errors="replace").splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith(HEADER)), None)
    if start is None:
        raise NotConnectionsError(
            "This is not a LinkedIn Connections.csv file. In LinkedIn: Settings → Data privacy →"
            " Get a copy of your data → Connections."
        )
    reader = csv.DictReader(io.StringIO("\n".join(lines[start:])))
    has_contact_columns = all(c in (reader.fieldnames or ()) for c in CONTACT_COLUMNS)
    rows = []
    for at, cells in enumerate(reader):
        if at >= MAX_ROWS:
            raise NotConnectionsError(f"The file has more than {MAX_ROWS} connections.")
        rows.append(_row(start + at + 2, cells))
    return rows, has_contact_columns


def _row(line: int, cells: dict[str, str | None]) -> Row:
    def cell(name: str) -> str | None:
        return (cells.get(name) or "").strip() or None

    name = " ".join(filter(None, (cell("First Name"), cell("Last Name"))))
    found = {
        "company": cell("Company"),
        "title": cell("Position"),
        "email": cell("Email Address"),
        "linkedin_url": cell("URL"),
    }
    person, reason = None, None
    try:
        if found["linkedin_url"]:
            found["linkedin_url"] = site_link(found["linkedin_url"], "linkedin_url", "linkedin.com")
        person = PersonIn.model_validate({"name": name, "role": "other", **found})
    except UrlNotAllowedError:
        reason = "The LinkedIn link is not a linkedin.com page."
    except ValidationError as exc:
        field = str(exc.errors()[0]["loc"][0])
        reason = WORDS.get(field, f"The {field} is not valid.")
    return Row(line=line, name=name, **found, person=person, reason=reason)


def match_key(link: str) -> str:
    """The same LinkedIn page however it is written: no www., no trailing slash, any case."""
    host, _, path = link.split("://", 1)[-1].partition("/")
    return f"{host.lower().removeprefix('www.')}/{path.rstrip('/').lower()}"
