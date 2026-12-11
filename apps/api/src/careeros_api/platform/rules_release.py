"""CO-USR-04: work-status rules are used only as released, and a lawyer's review is a record.

A release is an entry in rules/releases.json (a version and the file's sha256), changed in the same
reviewed commit as the file; a file that differs from its release is refused at load. A review is
a rules_release row a founder records; until one says "reviewed" for the file's current sha256,
the person is told the rules have not been reviewed by a lawyer."""

import hashlib
import json
from pathlib import Path
from typing import Literal

from psycopg import AsyncConnection

WORK_STATUS_FILES = ("status_clocks.json", "work_status_us.json")
NOT_REVIEWED = "These work-status rules have not been reviewed by a lawyer yet."
ReviewState = Literal["reviewed", "changes_needed"]


class RulesNotReleasedError(RuntimeError):
    """A broken deploy, not a request error: the app stops at start-up."""


def _release(path: Path) -> dict[str, str]:
    releases: dict[str, dict[str, str]] = json.loads((path.parent / "releases.json").read_text())
    if path.name not in releases:
        raise RulesNotReleasedError(f"{path.name} has no release in releases.json")
    return releases[path.name]


def released_text(path: Path) -> str:
    """The file's text, only when its sha256 is the one its release names."""
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != _release(path)["sha256"]:
        raise RulesNotReleasedError(f"{path.name} differs from its release: add a new release")
    return data.decode()


def _rules_path(name: str) -> Path:
    return Path(__file__).resolve().parents[3] / "rules" / name


async def reviewed(conn: AsyncConnection, name: str) -> bool:
    """The newest review of the file as released now says "reviewed"."""
    sha = _release(_rules_path(name))["sha256"]
    cur = await conn.execute(
        "SELECT legal_review_state FROM rules_release WHERE rules_file = %s AND file_sha256 = %s"
        " ORDER BY created_at DESC, id DESC LIMIT 1",
        (name, sha),
    )
    row = await cur.fetchone()
    return row is not None and row[0] == "reviewed"


async def record_review(
    conn: AsyncConnection, name: str, reviewer: str, state: ReviewState, note: str | None
) -> str:
    """A founder records a review of the file as released now; returns the version reviewed."""
    if name not in WORK_STATUS_FILES:
        raise RulesNotReleasedError(f"{name} is not a work-status rules file")
    release = _release(_rules_path(name))
    released_text(_rules_path(name))  # the file on disk is the one released
    await conn.execute(
        "INSERT INTO legal.legal_log (actor_kind, action, object_type, result)"
        " VALUES ('staff', 'rules.review', 'rules_release', 'ok')"
    )
    await conn.execute(
        "INSERT INTO rules_release (rules_file, rules_version, file_sha256, reviewer,"
        " legal_review_state, note) VALUES (%s, %s, %s, %s, %s, %s)",
        (name, release["version"], release["sha256"], reviewer, state, note),
    )
    return release["version"]
