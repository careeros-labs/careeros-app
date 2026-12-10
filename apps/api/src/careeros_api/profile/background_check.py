"""The background-check sheet: each job on the person's newest resume, laid out the way a
background-check form asks for it, with who paid them (the employer of record, whose HR verifies
the job). Background checks verify the employer of record while a contractor's resume usually
names the client (book: research/notes/parts/resume.md, "two layers").

It only re-orders the person's own data, computed on each read: the contract fields read from the
lines (or what the person confirmed) and the date notes, which stay in listResumeDateChecks.
Nothing is guessed, stored or fetched from anyone.
"""

from datetime import date
from uuid import UUID

import anyio
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.jobs.requisitions import norm_company
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.profile import contract_lines, honesty, repo, service
from careeros_api.profile.contract_lines import Engagement
from careeros_api.profile.schemas import (
    BackgroundCheckPeriod,
    BackgroundCheckSheetOut,
    BackgroundCheckValue,
    BackgroundCheckWarning,
    DateCheckKind,
    EngagementConfirmedOut,
)

# sheet field -> contract field
_FIELDS = {
    "employer_of_record": "employer_of_record",
    "pay_type": "tax_type",
    "client": "client",
    "vendor": "vendor",
}


async def sheet(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> BackgroundCheckSheetOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        newest = await repo.newest_resume(conn, who.workspace_id, who.user_id)
        if newest is None:  # a read never makes a data key
            return BackgroundCheckSheetOut(resume_id=None, periods=[], warnings=[])
        lines = await service.open_resume_lines(conn, kek, who.workspace_id, newest["id"]) or []
        mine = await service._confirmed(conn, kek, who, newest["id"])
    return await anyio.to_thread.run_sync(build, newest["id"], lines, mine, honesty.today())


def build(
    resume_id: UUID | None,
    lines: list[str],
    confirmed: dict[int, EngagementConfirmedOut],
    today: date,
) -> BackgroundCheckSheetOut:
    """Blocking. A confirmed entry wins over what the rules read from its lines."""
    # shortcut: only the first lines, as the date checks do; a longer resume is rare.
    lines = lines[: honesty.MAX_DATE_LINES]
    drafts = {e.line: e for e in contract_lines.engagements(lines)}
    dated = {part: (name, span) for _, name, span, part, job in honesty._dated(lines) if job}
    notes: dict[int, list[DateCheckKind]] = {}
    for check in honesty.date_checks(lines, today):
        for n in check.lines:
            if check.kind not in (kinds := notes.setdefault(n, [])):
                kinds.append(check.kind)
    mine = {n: c for n, c in confirmed.items() if n <= len(lines)}
    starts = sorted(dated.keys() | drafts.keys() | mine.keys())
    periods, warnings = [], []
    for i, start in enumerate(starts):
        name, span = dated.get(start, (lines[start - 1].strip(), None))
        period = BackgroundCheckPeriod(
            line=start,
            role=_resume(name, start),
            dates=_resume(span, start) if span else None,
            **_fields(start, drafts.get(start), mine.get(start)),
            date_checks=notes.get(start, []),
        )
        periods.append(period)
        end = starts[i + 1] - 1 if i + 1 < len(starts) else len(lines)
        if message := _names_only_client(period, "\n".join(lines[start - 1 : end])):
            warnings.append(
                BackgroundCheckWarning(kind="names_only_client", line=start, message=message)
            )
    return BackgroundCheckSheetOut(resume_id=resume_id, periods=periods, warnings=warnings)


def _resume(text: str, line: int) -> BackgroundCheckValue:
    return BackgroundCheckValue(value=text, line=line, source="resume")


def _fields(
    start: int, draft: Engagement | None, mine: EngagementConfirmedOut | None
) -> dict[str, BackgroundCheckValue | None]:
    out: dict[str, BackgroundCheckValue | None] = {}
    for name, field in _FIELDS.items():
        if mine is not None:
            typed = getattr(mine, field)
            out[name] = (
                BackgroundCheckValue(value=typed, line=start, source="confirmed") if typed else None
            )
        else:
            cited = getattr(draft, field) if draft else None
            out[name] = _resume(cited.value, cited.line) if cited else None
    return out


def _names_only_client(period: BackgroundCheckPeriod, entry: str) -> str | None:
    """Only when the person's own data names a different payer that the entry never writes."""
    payer, client = period.employer_of_record, period.client
    if payer is None or client is None or payer.source == "resume":
        return None
    if norm_company(payer.value) == norm_company(client.value):
        return None
    if payer.value.casefold() in entry.casefold():
        return None
    return (
        f"This line names only the client, {client.value}. Background checks usually list the"
        f" company that paid you, and you confirmed {payer.value} paid you. Add {payer.value}"
        " as the employer of record on this line."
    )
