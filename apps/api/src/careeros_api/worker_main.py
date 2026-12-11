"""Background processes.

python -m careeros_api.worker_main worker      # boards, mail, digests, account data, tailoring
python -m careeros_api.worker_main scheduler   # queue all of that when due; one leader at a time
python -m careeros_api.worker_main relay       # number new live events, wake the API; one leader
python -m careeros_api.worker_main add-board https://jobs.lever.co/example --company "Example"
python -m careeros_api.worker_main add-board https://careers.example.com --company X --careers-site
python -m careeros_api.worker_main add-board https://careers.example.com --company X --page-text
python -m careeros_api.worker_main add-board https://careers.example.com/feed --company X --feed
python -m careeros_api.worker_main add-board https://jobs.example.com --company X --bullhorn
python -m careeros_api.worker_main add-boards infra/seed/boards.json   # a list of {company, url}
python -m careeros_api.worker_main export-boards boards.json   # with reader, tier and status
python -m careeros_api.worker_main find-boards companies.json --out pack.json   # VC portfolio
python -m careeros_api.worker_main read-now    # every board due now (after fact rules change)
python -m careeros_api.worker_main re-enrich   # stored jobs get the current fact rules
python -m careeros_api.worker_main fetch-model   # the job-vector model files (once per machine)
python -m careeros_api.worker_main encrypt-existing   # seal resumes/work status stored before
python -m careeros_api.worker_main shred-key <user-id> --yes   # that person's sealed data: gone
python -m careeros_api.worker_main legal-log-export --since 2027-02-01 --until 2027-02-02 [--json]
python -m careeros_api.worker_main support-tickets   # questions waiting, no text
python -m careeros_api.worker_main support-ticket <ticket-id>   # one question and its replies
python -m careeros_api.worker_main support-reply <ticket-id> answer.txt [--solved]   # by email too
python -m careeros_api.worker_main rules-review status_clocks.json --reviewer "N" --state reviewed
python -m careeros_api.worker_main load-lca --fiscal-year 2025 LCA_..._FY2025_Q1.xlsx ... _Q4.xlsx
"""

import argparse
import asyncio
import csv
import json
import logging
import re
import sys
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import monotonic
from typing import Any, get_args
from uuid import UUID

import httpx2
import psycopg

from careeros_api.account import tasks as account_tasks
from careeros_api.jobs import job_vectors, re_enrich
from careeros_api.jobs.saved import alerts
from careeros_api.live import repo as live_events
from careeros_api.mail import outbox
from careeros_api.mail import pages as alert_pages
from careeros_api.mail import sync as mail_sync
from careeros_api.notify.messages import render
from careeros_api.platform import ai_budget, clock, crypto, embed, legal_log, rules_release
from careeros_api.platform.db import make_pool, scoped_tx
from careeros_api.platform.mail import Email, Mailer, mailer_for
from careeros_api.platform.rules_release import ReviewState
from careeros_api.platform.worker import queue
from careeros_api.platform.worker.runner import new_worker_id, work
from careeros_api.profile.service import encrypt_existing
from careeros_api.settings import get_settings
from careeros_api.signals import reading as award_reading
from careeros_api.sources import portfolio, service
from careeros_api.sponsors.load import load_file as load_lca
from careeros_api.support_tickets import team as support
from careeros_api.tailor import service as tailoring
from careeros_api.tailor.ai import AnthropicModel, Model
from careeros_api.tailor.local_ai import LocalModel
from careeros_api.today import digest as today_digest

SCHEDULER_EVERY = timedelta(seconds=10)
LEADER_LEASE = timedelta(seconds=30)
# New jobs get a vector within about this long; a run that finds nothing costs one query.
EMBED_EVERY = timedelta(minutes=5)
# Live events reach open pages within about this long after their transaction commits.
RELAY_EVERY = timedelta(milliseconds=250)
FORGET_EVERY = timedelta(hours=1)
# A person's text printed to a founder's terminal: escape codes, carriage returns and C1 controls
# could rewrite what the screen shows. Only tab and line feed stay.
_TERMINAL_UNSAFE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")

logger = logging.getLogger(__name__)


async def run_worker() -> None:
    settings = get_settings()
    clock.check_time_zone_data()
    async with (
        make_pool(settings.queue_database_url) as queue_pool,
        make_pool(settings.ingest_database_url) as ingest_pool,
        make_pool(settings.database_url) as app_pool,
    ):
        send_digest = alerts.make_send_digest(
            app_pool, mailer_for(settings), settings.public_url, settings.api_url
        )
        google_http = httpx2.AsyncClient(timeout=httpx2.Timeout(20.0), follow_redirects=False)
        sync_mail = mail_sync.make_sync_mail(
            app_pool, crypto.load_kek(settings), settings, google_http
        )
        handlers = {
            service.TASK_KIND: service.make_read_board(ingest_pool),
            alerts.TASK_KIND: send_digest,
            **account_tasks.handlers(app_pool, crypto.load_kek(settings), google_http),
            re_enrich.TASK_KIND: re_enrich.make_handler(ingest_pool, queue_pool),
            mail_sync.TASK_KIND: sync_mail,
            mail_sync.CHECK_KIND: mail_sync.make_check_mail(
                app_pool, queue_pool, crypto.load_kek(settings), settings, google_http
            ),
            alert_pages.TASK_KIND: alert_pages.make_read_alert_pages(app_pool),
            outbox.TASK_KIND: outbox.make_send_replies(
                app_pool, queue_pool, crypto.load_kek(settings), settings, google_http
            ),
            award_reading.TASK_KIND: award_reading.make_read_awards(ingest_pool),
            **today_digest.handlers(app_pool, crypto.load_kek(settings)),
        }
        model: Model | None = None
        if settings.ai_provider == "local":
            model = LocalModel(settings.local_ai_url, settings.local_ai_model)
        elif settings.anthropic_api_key is not None:
            model = AnthropicModel(settings.anthropic_api_key.get_secret_value())
        if model is not None:
            kek = crypto.load_kek(settings)
            secret = settings.secret_key or settings.data_key
            if secret is None:
                raise RuntimeError("CAREEROS_DATA_KEY must be set.")
            budgeted = ai_budget.BudgetedModel(
                model,
                app_pool,
                secret.get_secret_value().encode(),
                ai_budget.load_rules(),
                settings.ai_provider,
            )
            handlers[tailoring.TASK_KIND] = ai_budget.with_user(
                tailoring.make_run_tailoring(app_pool, kek, budgeted, settings)
            )
        if embed.ready(settings.embed_model_dir):
            handlers[job_vectors.TASK_KIND] = job_vectors.make_handler(
                ingest_pool, queue_pool, embed.load(settings.embed_model_dir)
            )
        try:
            await work(queue_pool, handlers)
        finally:
            await google_http.aclose()


async def run_scheduler() -> None:
    """Every 10 s: whoever holds the leader lease queues due boards and digests, and sweeps dead
    leases. Once at start it queues a re-enrich, so a deploy with new fact rules heals itself."""
    settings = get_settings()
    clock.check_time_zone_data()
    me = new_worker_id()
    async with (
        make_pool(settings.queue_database_url) as queue_pool,
        make_pool(settings.ingest_database_url) as ingest_pool,
        make_pool(settings.database_url) as app_pool,
    ):
        re_enrich_queued = False
        embeds = embed.ready(settings.embed_model_dir)
        next_embed = monotonic()
        while True:
            try:
                if not re_enrich_queued:
                    await re_enrich.enqueue(queue_pool)
                    re_enrich_queued = True
                async with queue_pool.connection() as conn:
                    leading = await queue.lead(conn, "scheduler", me, LEADER_LEASE) is not None
                if leading:
                    await service.enqueue_due_boards(ingest_pool, queue_pool)
                    await award_reading.enqueue_due(ingest_pool, queue_pool)
                    await alerts.enqueue_due_digests(app_pool, queue_pool)
                    await account_tasks.enqueue_due(queue_pool)
                    await today_digest.enqueue_due(queue_pool)
                    await mail_sync.enqueue_due_syncs(queue_pool, settings.mail_sync_minutes)
                    await mail_sync.enqueue_due_checks(
                        queue_pool, settings.mail_quick_check_seconds
                    )
                    # Kept job mail stays until the person deletes it (owner rule 9 Dec). This
                    # deletes only for a person who chose a keep time, and only their own mail.
                    await mail_sync.forget_old(queue_pool)
                    await alert_pages.enqueue_due(queue_pool)
                    await outbox.enqueue_due(queue_pool)
                    if embeds and monotonic() >= next_embed:
                        await job_vectors.enqueue(queue_pool)
                        next_embed = monotonic() + EMBED_EVERY.total_seconds()
                    async with queue_pool.connection() as conn:
                        await queue.sweep(conn)
                        await queue.beat(conn, "scheduler")
                    # Its own transaction, so a problem here never undoes the queue sweep.
                    async with queue_pool.connection() as conn:
                        await legal_log.sweep(conn)
            except (psycopg.Error, OSError) as exc:  # e.g. the database restarts; keep going
                logger.warning("scheduler.loop_error", extra={"error": type(exc).__name__})
            await asyncio.sleep(SCHEDULER_EVERY.total_seconds())


async def run_relay() -> None:
    """Whoever holds the relay lease numbers committed live events every 250 ms (one NOTIFY per
    batch wakes the API processes) and forgets week-old ones every hour."""
    settings = get_settings()
    me = new_worker_id()
    async with (
        make_pool(settings.queue_database_url, max_size=1) as queue_pool,
        make_pool(settings.relay_database_url, max_size=1) as relay_pool,
    ):
        leading, renew_at, forget_at = False, 0.0, 0.0
        while True:
            try:
                if monotonic() >= renew_at:
                    async with queue_pool.connection() as conn:
                        leading = await queue.lead(conn, "live_relay", me, LEADER_LEASE) is not None
                    renew_at = monotonic() + SCHEDULER_EVERY.total_seconds()
                if leading:
                    async with relay_pool.connection() as conn:
                        await live_events.number_new(conn)
                        if monotonic() >= forget_at:
                            await live_events.forget_old(conn)
                            forget_at = monotonic() + FORGET_EVERY.total_seconds()
            except (psycopg.Error, OSError) as exc:  # e.g. the database restarts; keep going
                leading, renew_at = False, 0.0
                logger.warning("relay.loop_error", extra={"error": type(exc).__name__})
            await asyncio.sleep(RELAY_EVERY.total_seconds())


async def run_add_board(url: str, company: str, tier: str, reader: str | None = None) -> None:
    async with make_pool(get_settings().ingest_database_url, max_size=1) as pool:
        board_id = await service.add_board(pool, url, company, tier, reader)
    sys.stdout.write(f"Board added: {board_id}\n")


async def run_export_boards(path: str | None) -> None:
    async with make_pool(get_settings().ingest_database_url, max_size=1) as pool:
        pack = await service.export_boards(pool)
    text = json.dumps(pack, indent=2) + "\n"
    if path:
        Path(path).write_text(text)
        sys.stdout.write(f"Boards written: {len(pack)}\n")
    else:
        sys.stdout.write(text)


async def run_load_lca(paths: list[str], fiscal_year: int, force_empty: bool) -> None:
    async with make_pool(get_settings().ingest_database_url, max_size=1) as pool:
        stored = await load_lca(pool, [Path(p) for p in paths], fiscal_year, force_empty)
    sys.stdout.write(f"FY{fiscal_year}: H-1B filing counts stored for {stored} employers.\n")


async def run_add_boards(path: str, tier: str) -> None:
    rows = json.loads(Path(path).read_text())
    async with make_pool(get_settings().ingest_database_url, max_size=1) as pool:
        added, skipped = await service.add_boards(pool, rows, tier)
    sys.stdout.write(
        f"New boards: {added} (known boards left as they are). Not readable yet: {len(skipped)}\n"
    )
    for url in skipped:
        sys.stdout.write(f"  skipped {url}\n")


async def run_find_boards(path: str, out: str | None) -> None:
    """A portfolio's companies -> a board pack of the boards named for them; never adds any."""
    names = portfolio.company_names(json.loads(Path(path).read_text()))
    async with make_pool(get_settings().ingest_database_url, max_size=1) as pool:
        found = await service.find_portfolio_boards(pool, names)
    pack, report = portfolio.pack_and_report(found)
    text = json.dumps(pack, indent=2) + "\n"
    if out:
        Path(out).write_text(text)
    else:
        sys.stdout.write(text)
    sys.stdout.write(
        f"Companies: {len(names)}. Boards named for them: {len(pack)} (add them with add-boards"
        f" after a look). To check by hand: {len(report)}\n"
    )
    for line in report:
        sys.stdout.write(f"  {line}\n")


async def run_read_now() -> None:
    async with make_pool(get_settings().ingest_database_url, max_size=1) as pool:
        count = await service.read_all_now(pool)
    sys.stdout.write(f"Boards due now: {count}\n")


async def run_re_enrich() -> None:
    async with make_pool(get_settings().queue_database_url, max_size=1) as pool:
        queued = await re_enrich.enqueue(pool)
    sys.stdout.write("Re-enrich queued.\n" if queued else "A re-enrich is already queued.\n")


async def run_fetch_model(path: Path | None) -> None:
    folder = path or get_settings().embed_model_dir
    await asyncio.to_thread(embed.fetch, folder)
    sys.stdout.write(f"Model ready in {folder}\n")


async def run_encrypt_existing() -> None:
    settings = get_settings()
    kek = crypto.load_kek(settings)
    async with make_pool(settings.database_url, max_size=1) as pool:
        await crypto.check_kek(pool, kek)
        resumes, facts = await encrypt_existing(pool, kek)
    sys.stdout.write(f"Sealed now: {resumes} resumes, {facts} work-status values.\n")


async def run_shred_key(user_id: UUID) -> None:
    """Crypto-shredding: the person's data key is forgotten, so their sealed data is noise."""
    async with (
        make_pool(get_settings().database_url, max_size=1) as pool,
        scoped_tx(pool, user_id=user_id, workspace_id=None) as conn,
    ):
        shredded = await crypto.shred(conn, user_id)
    sys.stdout.write("Key shredded.\n" if shredded else "No live key for that person.\n")


async def run_legal_log_export(since: datetime, until: datetime, as_json: bool) -> None:
    """For an investigation or a regulator: who did what, when, from where, as CSV or JSON. Logs
    in as the migrator and acts as the owner, the only role allowed to read the legal log."""
    key = legal_log.load_key(get_settings())
    async with _as_owner() as conn:
        rows = await legal_log.export(conn, key, since, until)
    if as_json:
        sys.stdout.write(json.dumps(rows, default=str, indent=1) + "\n")
        return
    writer = csv.DictWriter(sys.stdout, fieldnames=legal_log.EXPORT_COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


@asynccontextmanager
async def _as_owner() -> AsyncIterator[psycopg.AsyncConnection]:
    """The founders' commands: the migrator login, acting as the owner, in one transaction."""
    async with await psycopg.AsyncConnection.connect(
        get_settings().migrate_database_url, options="-c TimeZone=UTC"
    ) as conn:
        await conn.execute("SET ROLE careeros_owner")
        yield conn


async def run_support_tickets() -> None:
    async with _as_owner() as conn:
        rows = await support.waiting(conn)
    for row in rows:
        when = f"{row['updated_at']:%Y-%m-%d %H:%M}"
        line = f"{row['id']}  {row['state']:<15}  {when}  {row['page'] or ''}"
        sys.stdout.write(_TERMINAL_UNSAFE.sub("", line) + "\n")
    sys.stdout.write(f"{len(rows)} waiting.\n")


async def run_support_ticket(ticket_id: UUID) -> None:
    async with _as_owner() as conn:
        ticket = await support.show(conn, ticket_id)
    if ticket is None:
        sys.stdout.write("No such ticket.\n")
        return
    records = ", ".join(str(r) for r in ticket["record_ids"]) or "none"
    text = (
        f"{ticket['state']}, asked {ticket['created_at']:%Y-%m-%d %H:%M} on "
        f"{ticket['page'] or 'no page'}, records: {records}\n\n{ticket['question']}\n"
    )
    for reply in ticket["replies"]:
        who = "Team" if reply["from_team"] else "Person"
        text += f"\n{who}, {reply['created_at']:%Y-%m-%d %H:%M}:\n{reply['body']}\n"
    sys.stdout.write(_TERMINAL_UNSAFE.sub("", text))


async def run_support_reply(ticket_id: UUID, path: Path, solved: bool, mailer: Mailer) -> None:
    body = path.read_text().strip()
    async with _as_owner() as conn:
        to = await support.reply(conn, ticket_id, body, solved)
    if to is None:
        sys.stdout.write("No such ticket.\n")
        return
    link = f"{get_settings().public_url}/settings/support/{ticket_id}"
    text = render("SUPPORT_ANSWER", answer=body, link=link)
    mailer.send(Email(to=to, subject=text.subject, body=text.body))
    sys.stdout.write("Answer kept and sent.\n")


async def run_rules_review(name: str, reviewer: str, state: ReviewState, note: str | None) -> None:
    """A lawyer's review of a work-status rules file as released now; kept, never changed."""
    async with _as_owner() as conn:
        version = await rules_release.record_review(conn, name, reviewer, state, note)
    sys.stdout.write(f"Review of {name} {version} kept: {state}.\n")


def _moment(text: str) -> datetime:
    """An ISO date or time; without a zone it is UTC."""
    moment = datetime.fromisoformat(text)
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    parser = argparse.ArgumentParser(prog="careeros-worker")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("worker", help="read boards from the queue")
    commands.add_parser("scheduler", help="queue due boards")
    commands.add_parser("relay", help="send live events on to the API processes")
    add = commands.add_parser(
        "add-board",
        help="add a Greenhouse, Lever, Ashby, Gem, Workday, Workable, Recruitee, Breezy or"
        " SmartRecruiters link",
    )
    add.add_argument("url")
    add.add_argument("--company", required=True)
    add.add_argument("--tier", default="normal", choices=sorted(service.READ_EVERY))
    own = add.add_mutually_exclusive_group()
    own.add_argument(
        "--careers-site",
        dest="reader",
        action="store_const",
        const="careers_site",
        help="the company's own https site, by its sitemaps",
    )
    own.add_argument(
        "--page-text",
        dest="reader",
        action="store_const",
        const="careers_page_text",
        help="the company's own https site, where job pages without job data are read as text",
    )
    own.add_argument(
        "--feed",
        dest="reader",
        action="store_const",
        const="job_feed",
        help="the company's own RSS or Atom job feed",
    )
    own.add_argument(
        "--bullhorn",
        dest="reader",
        action="store_const",
        const="bullhorn",
        help="a staffing firm's Bullhorn career portal",
    )
    own.add_argument(
        "--jobicy",
        dest="reader",
        action="store_const",
        const="jobicy",
        help="Jobicy's remote jobs (https://jobicy.com/api/jobs?geo=usa), company Jobicy",
    )
    own.add_argument(
        "--himalayas",
        dest="reader",
        action="store_const",
        const="himalayas",
        help="one Himalayas remote-jobs search (.../jobs/api/search?country=US&q=python)",
    )
    own.add_argument(
        "--remoteok",
        dest="reader",
        action="store_const",
        const="remoteok",
        help="Remote OK's remote jobs (https://remoteok.com/api[?tag=python]); never sent to AI",
    )
    own.add_argument(
        "--dice",
        dest="reader",
        action="store_const",
        const="dice",
        help="one Dice search through its MCP (https://mcp.dice.com/mcp?q=python&types=CONTRACTS)",
    )
    many = commands.add_parser(
        "add-boards",
        help="add a JSON list of {company, url, reader?, tier?, status?} (a board pack)",
    )
    many.add_argument("path")
    many.add_argument("--tier", default="normal", choices=sorted(service.READ_EVERY))
    find = commands.add_parser(
        "find-boards",
        help="find the boards (Greenhouse, Lever, Workable, SmartRecruiters, Ashby, Breezy, Gem)"
        " of a JSON list of company names",
    )
    find.add_argument("path")
    find.add_argument("--out", help="write the board pack here instead of printing it")
    lca = commands.add_parser(
        "load-lca", help="store a fiscal year's H-1B counts per employer from DOL LCA files"
    )
    lca.add_argument(
        "paths",
        nargs="+",
        help="that year's quarter .xlsx files from dol.gov",
    )
    lca.add_argument("--fiscal-year", type=int, required=True)
    lca.add_argument(
        "--force-empty", action="store_true", help="clear the year when the files have no H-1B rows"
    )
    pack = commands.add_parser("export-boards", help="write every board as a JSON board pack")
    pack.add_argument("path", nargs="?", help="file to write; standard output when left out")
    commands.add_parser("read-now", help="make every active board due now")
    commands.add_parser("re-enrich", help="give stored jobs the current fact rules")
    fetch = commands.add_parser("fetch-model", help="download the pinned job-vector model files")
    fetch.add_argument(
        "path", nargs="?", type=Path, help="folder; CAREEROS_EMBED_MODEL_DIR if left out"
    )
    commands.add_parser("encrypt-existing", help="seal resumes and work status stored in plain")
    shred = commands.add_parser("shred-key", help="forget one person's data key (cannot be undone)")
    shred.add_argument("user_id", type=UUID)
    shred.add_argument("--yes", action="store_true", required=True, help="I know it is final")
    export = commands.add_parser("legal-log-export", help="print the legal log for a time window")
    export.add_argument("--since", type=_moment, required=True, help="from (ISO; UTC if no zone)")
    export.add_argument("--until", type=_moment, required=True, help="up to, not including")
    export.add_argument("--json", action="store_true", help="JSON instead of CSV")
    commands.add_parser("support-tickets", help="list questions waiting for the team (no text)")
    show = commands.add_parser("support-ticket", help="show one question and its replies")
    show.add_argument("ticket_id", type=UUID)
    answer = commands.add_parser("support-reply", help="answer a question; emails the person")
    answer.add_argument("ticket_id", type=UUID)
    answer.add_argument("path", type=Path, help="a text file with the answer")
    answer.add_argument("--solved", action="store_true", help="also mark the question solved")
    review = commands.add_parser(
        "rules-review", help="record a lawyer's review of a work-status rules file (kept forever)"
    )
    review.add_argument("name", choices=rules_release.WORK_STATUS_FILES)
    review.add_argument("--reviewer", required=True, help="the lawyer's name and firm")
    review.add_argument("--state", required=True, choices=get_args(ReviewState))
    review.add_argument("--note", help="what the review found, in a few words")
    args = parser.parse_args()
    run: dict[str, Callable[[], Coroutine[Any, Any, None]]] = {
        "worker": run_worker,
        "scheduler": run_scheduler,
        "relay": run_relay,
        "read-now": run_read_now,
        "re-enrich": run_re_enrich,
        "fetch-model": lambda: run_fetch_model(args.path),
        "encrypt-existing": run_encrypt_existing,
        "support-tickets": run_support_tickets,
        "add-boards": lambda: run_add_boards(args.path, args.tier),
        "find-boards": lambda: run_find_boards(args.path, args.out),
        "load-lca": lambda: run_load_lca(args.paths, args.fiscal_year, args.force_empty),
        "export-boards": lambda: run_export_boards(args.path),
        "shred-key": lambda: run_shred_key(args.user_id),
        "legal-log-export": lambda: run_legal_log_export(args.since, args.until, args.json),
        "support-ticket": lambda: run_support_ticket(args.ticket_id),
        "rules-review": lambda: run_rules_review(args.name, args.reviewer, args.state, args.note),
        "support-reply": lambda: run_support_reply(
            args.ticket_id, args.path, args.solved, mailer_for(get_settings())
        ),
        "add-board": lambda: run_add_board(args.url, args.company, args.tier, args.reader),
    }
    asyncio.run(run[args.command]())


if __name__ == "__main__":
    main()
