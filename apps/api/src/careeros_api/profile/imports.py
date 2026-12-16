"""CO-PROF-06/08 import half: a LinkedIn data-export ZIP (Positions, Education, Skills,
Certifications) or a JSON Resume file (also Reactive Resume's export) goes through ONE mapping
into profile facts `import.work`, `import.education`, `import.skills`, `import.certifications`:
JSON lists, sealed with the person's key, every item `unverified` until the person confirms it
(CO-PROF-02). Only verified items may feed tailoring and export. Book: careeros-architecture
work/resume.md section 4 ("One mapping gives three imports").

Field names follow the JSON Resume schema (MIT), in snake case. The LinkedIn header → JSON Resume
mapping is adapted from JMPerez/linkedin-to-json-resume (MIT), trimmed to the fields we keep: a
certificate's licence number is never kept.
"""

import csv
import io
import json
import zipfile
import zlib
from typing import Annotated, Any, Literal
from uuid import UUID

from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from careeros_api.identity import Principal
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import (
    NotFoundError,
    PayloadTooLargeError,
    UnsupportedMediaTypeError,
)
from careeros_api.platform.sensitive import NoSensitive
from careeros_api.platform.zipguard import checked_members
from careeros_api.profile import repo
from careeros_api.profile.service import _open_facts, _values, _write_facts

PREFIX = "import."
MAX_ZIP = 50_000_000  # a full LinkedIn archive with messages; the four files we read are small
MAX_MEMBER = 2_000_000
MAX_ITEMS = 50  # per list; the rest is counted as skipped
Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500), NoSensitive
]
Kind = Literal["work", "education", "skills", "certifications"]
KINDS: tuple[Kind, ...] = ("work", "education", "skills", "certifications")
SEALED = frozenset(PREFIX + kind for kind in KINDS)


class Imported(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["unverified", "verified"] = "unverified"


class ImportedWork(Imported):
    name: Text
    position: Text | None = None
    summary: Text | None = None
    location: Text | None = None
    start_date: Text | None = None
    end_date: Text | None = None
    type: Text | None = (
        None  # JSON Resume work.type: "contract", "freelance"...; our employment type
    )


class ImportedEducation(Imported):
    institution: Text
    study_type: Text | None = None
    area: Text | None = None
    start_date: Text | None = None
    end_date: Text | None = None


class ImportedSkill(Imported):
    name: Text


class ImportedCertification(Imported):
    name: Text
    issuer: Text | None = None
    date: Text | None = None
    url: Text | None = None


class ProfileImportsOut(BaseModel):
    """What was imported, every item unverified until the person confirms it."""

    work: list[ImportedWork] = []
    education: list[ImportedEducation] = []
    skills: list[ImportedSkill] = []
    certifications: list[ImportedCertification] = []


class ProfileImportResultOut(ProfileImportsOut):
    skipped: int = Field(
        description="Items not stored: over the 50 per list, or holding a private number"
    )


MODELS: dict[Kind, type[Imported]] = {
    "work": ImportedWork,
    "education": ImportedEducation,
    "skills": ImportedSkill,
    "certifications": ImportedCertification,
}
# kind → (LinkedIn file, JSON Resume list, {our field: (LinkedIn header, JSON Resume key)})
MAPPING: dict[Kind, tuple[str, str, dict[str, tuple[str, str]]]] = {
    "work": (
        "positions.csv",
        "work",
        {
            "name": ("company name", "name"),
            "position": ("title", "position"),
            "summary": ("description", "summary"),
            "location": ("location", "location"),
            "start_date": ("started on", "startDate"),
            "end_date": ("finished on", "endDate"),
            "type": ("", "type"),
        },
    ),
    "education": (
        "education.csv",
        "education",
        {
            "institution": ("school name", "institution"),
            "study_type": ("degree name", "studyType"),
            "area": ("", "area"),
            "start_date": ("start date", "startDate"),
            "end_date": ("end date", "endDate"),
        },
    ),
    "skills": ("skills.csv", "skills", {"name": ("name", "name")}),
    "certifications": (
        "certifications.csv",
        "certificates",
        {
            "name": ("name", "name"),
            "issuer": ("authority", "issuer"),
            "date": ("started on", "date"),
            "url": ("url", "url"),
        },
    ),
}


def read_file(name: str, data: bytes) -> dict[Kind, list[dict[str, Any]]]:
    """kind → raw items (our field names, empty text dropped). 415 for other files."""
    ending = name.casefold().rsplit(".", 1)[-1]
    if ending == "zip":
        return _linkedin(data)
    if ending == "json":
        try:
            resume = json.loads(data)
        except (ValueError, RecursionError) as err:  # a deeply nested file is not a resume
            raise UnsupportedMediaTypeError from err
        if not isinstance(resume, dict):
            raise UnsupportedMediaTypeError
        return {
            kind: [
                {field: _text(item.get(key)) for field, (_, key) in fields.items()}
                for item in _list(resume.get(section))
                if isinstance(item, dict)
            ]
            for kind, (_, section, fields) in MAPPING.items()
        }
    raise UnsupportedMediaTypeError


def _linkedin(data: bytes) -> dict[Kind, list[dict[str, Any]]]:
    members = checked_members(data, MAX_ZIP, MAX_MEMBER)
    if members is None:
        raise UnsupportedMediaTypeError
    by_name = {m.filename.rsplit("/", 1)[-1].casefold(): m for m in members}
    found = {kind: by_name[f] for kind, (f, _, _) in MAPPING.items() if f in by_name}
    if not found:
        raise UnsupportedMediaTypeError(
            reason="no Positions, Education, Skills or Certifications file inside"
        )
    out: dict[Kind, list[dict[str, Any]]] = {}
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for kind, member in found.items():
                rows = csv.reader(io.StringIO(archive.read(member).decode("utf-8-sig"), newline=""))
                headers = [" ".join(h.casefold().split()) for h in next(rows, [])]
                fields = MAPPING[kind][2]
                where = {
                    field: headers.index(header)
                    for field, (header, _) in fields.items()
                    if header in headers
                }
                out[kind] = [
                    {f: _text(cells[i]) if i < len(cells) else None for f, i in where.items()}
                    for cells in rows
                ]
    except (
        csv.Error,
        UnicodeDecodeError,
        zipfile.BadZipFile,
        RuntimeError,
        NotImplementedError,
        zlib.error,
    ) as err:  # a damaged, encrypted or oddly packed archive is not readable
        raise UnsupportedMediaTypeError from err
    return out


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _text(value: Any) -> str | None:
    if value is None or isinstance(value, dict | list):
        return None
    return " ".join(str(value).split()) or None


def _parse(raw: dict[Kind, list[dict[str, Any]]]) -> tuple[dict[str, list[dict[str, Any]]], int]:
    """Items that pass the field rules, the first 50 per list; the rest is counted, not stored."""
    kept: dict[str, list[dict[str, Any]]] = {}
    skipped = 0
    for kind, items in raw.items():
        good = []
        for item in items:
            if not any(item.values()):
                continue
            try:
                good.append(MODELS[kind].model_validate(item).model_dump())
            except ValidationError:
                skipped += 1
        skipped += max(0, len(good) - MAX_ITEMS)
        if good:
            kept[kind] = good[:MAX_ITEMS]
    return kept, skipped


async def import_file(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, profile_id: UUID, name: str, data: bytes
) -> ProfileImportResultOut:
    if len(data) > MAX_ZIP:
        raise PayloadTooLargeError(limit=MAX_ZIP)
    kept, skipped = _parse(read_file(name, data))
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        owner = await repo.profile_owner(conn, who.workspace_id, profile_id)
        if owner is None:
            raise NotFoundError
        before = _values(
            await _open_facts(conn, kek, who.workspace_id, profile_id, owner, PREFIX), PREFIX
        )
        # An item the person already confirmed stays confirmed when the same file comes again.
        for kind, items in kept.items():
            verified = [
                {k: v for k, v in old.items() if k != "status"}
                for old in before.get(kind) or []
                if old.get("status") == "verified"
            ]
            for item in items:
                if {k: v for k, v in item.items() if k != "status"} in verified:
                    item["status"] = "verified"
        await _write_facts(conn, kek, who, (profile_id, owner), PREFIX, kept, SEALED)
        facts = await _open_facts(conn, kek, who.workspace_id, profile_id, owner, PREFIX)
    return ProfileImportResultOut.model_validate(_values(facts, PREFIX) | {"skipped": skipped})


async def list_imports(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, profile_id: UUID
) -> ProfileImportsOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        owner = await repo.profile_owner(conn, who.workspace_id, profile_id)
        if owner is None:
            raise NotFoundError
        facts = await _open_facts(conn, kek, who.workspace_id, profile_id, owner, PREFIX)
    return ProfileImportsOut.model_validate(_values(facts, PREFIX))


async def confirm_item(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, profile_id: UUID, kind: Kind, index: int
) -> ProfileImportsOut:
    """Marks one imported item verified: the person has checked it (CO-PROF-02)."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        owner = await repo.profile_owner(conn, who.workspace_id, profile_id)
        if owner is None:
            raise NotFoundError
        facts = await _open_facts(conn, kek, who.workspace_id, profile_id, owner, PREFIX)
        items = list(_values(facts, PREFIX).get(kind) or [])
        if not 0 <= index < len(items):
            raise NotFoundError
        items[index] = items[index] | {"status": "verified"}
        await _write_facts(conn, kek, who, (profile_id, owner), PREFIX, {kind: items}, SEALED)
        facts = await _open_facts(conn, kek, who.workspace_id, profile_id, owner, PREFIX)
    return ProfileImportsOut.model_validate(_values(facts, PREFIX))
