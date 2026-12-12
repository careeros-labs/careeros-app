import {
  type InterviewOut,
  type MailMessageOut,
  useGetMailStatus,
  useListApplications,
  useListMailMessages,
} from "@careeros/api-client";
import { useState } from "react";
import { Link } from "react-router";

import { hueOf, initialsOf } from "../../components/logo-tile";
import { ScrollBox } from "../../components/scroll-box";
import { LoadError } from "../../lib/load-error";
import { CHECKLIST_LABELS } from "../applications/day-checklist";
import { RoundLinks } from "../applications/round-summary";
import { useTrackerToday } from "../applications/waiting-applications";
import { isFlagged } from "../inbox/triage-line";
import { chipsOf, shortWhen } from "../inbox/inbox-words";
import {
  type BriefAction,
  type Card,
  type Column,
  type Filter,
  buildBrief,
  buildColumns,
  matches,
  pipelineIsEmpty,
} from "./pipeline";

const HUE: Record<Column["hue"], { head: string; col: string; bar: string }> = {
  saved: { head: "text-stage-saved", col: "bg-stage-saved-bg", bar: "border-t-stage-saved" },
  applied: {
    head: "text-stage-applied",
    col: "bg-stage-applied-bg",
    bar: "border-t-stage-applied",
  },
  screen: { head: "text-stage-screen", col: "bg-stage-screen-bg", bar: "border-t-stage-screen" },
  interview: {
    head: "text-stage-interview",
    col: "bg-stage-interview-bg",
    bar: "border-t-stage-interview",
  },
  offer: { head: "text-stage-offer", col: "bg-stage-offer-bg", bar: "border-t-stage-offer" },
};

// One line per empty column, so an empty board still says what each stage is for.
const EMPTY_HINT: Record<string, string> = {
  saved: "Jobs you save wait here.",
  applied: "Jobs you applied to wait here.",
  screening: "Recruiter calls and tests show here.",
  interview: "Interviews you have booked show here.",
  offer: "Offers and talks about pay show here.",
};

const GLYPH: Record<string, string> = {
  legal: "✓",
  interview: "◷",
  replies: "✉",
  "follow-up": "↻",
};

const panel = "rounded-2xl border border-line bg-surface shadow-sm";
const actionLink =
  "inline-flex min-h-11 shrink-0 items-center md:min-h-9 rounded-full px-3 text-small font-semibold no-underline";
const filled = `${actionLink} btn-main`;
const outlined = `${actionLink} border border-secondary-border bg-secondary-bg text-secondary-fg`;

export function useTodayData() {
  const { off, today } = useTrackerToday();
  const apps = useListApplications({ limit: 100 }, { query: { enabled: !off } });
  const connected = useGetMailStatus().data?.connected === true;
  const mail = useListMailMessages({ limit: 50 }, { query: { enabled: connected } });
  return { off, today, apps, mail: mail.data?.items ?? [] };
}

/** One count for "needs you": the Your-move cards, the same list the "Waiting on you" chip counts. */
function briefHeading(shown: number, yours: number, anyData: boolean, quiet: boolean): string {
  if (shown > 0)
    return yours > shown
      ? `Start with ${shown === 1 ? "this one" : `these ${shown}`}. ${yours} ${yours === 1 ? "application waits" : "applications wait"} on you below.`
      : `${shown === 1 ? "One thing needs" : `${shown} things need`} you`;
  if (yours > 0) return `${yours} waiting on you`;
  if (!anyData) return "Nothing to do yet";
  return quiet ? "Nothing needs you right now" : "Nothing in your applications needs you";
}

function ActionRow({ a, n }: { a: BriefAction; n: number }) {
  const [lead, rest] =
    a.id === "replies"
      ? [a.title.split(", ")[0], a.title.split(", ").slice(1).join(", ")]
      : [a.title, ""];
  return (
    <div className="flex items-center gap-3">
      <span
        aria-hidden="true"
        className="grid size-8 shrink-0 place-items-center rounded-full bg-primary-soft text-primary"
      >
        {GLYPH[a.id] ?? "•"}
      </span>
      <div className="min-w-0 flex-1">
        <p className="font-semibold">
          {n}. <span>{lead}</span>
          {rest && <span>, {rest}</span>}
        </p>
        <p className="hidden text-small text-muted md:block">{a.detail}</p>
      </div>
      {a.to.startsWith("#") ? (
        <a href={a.to} className={filled}>
          {a.button}
        </a>
      ) : (
        <Link to={a.to} className={filled}>
          {a.button}
        </Link>
      )}
    </div>
  );
}

/** The newest recruiter mail as small cards; each opens that mail in the Inbox. */
function MailSubRows({ mail, tracked }: { mail: MailMessageOut[]; tracked: boolean }) {
  return (
    <section
      aria-label={
        tracked ? "Recruiter messages to check" : "Recruiter messages without an application"
      }
      className="mt-3 grid gap-2 md:ml-11 md:grid-cols-2"
    >
      {mail.slice(0, 4).map((m) => {
        const hue = hueOf(m.from_address);
        return (
          <Link
            key={m.id}
            to={`/inbox?mail=${m.id}`}
            className="flex min-w-0 flex-col gap-1 rounded-xl border border-line bg-surface p-3 text-ink no-underline"
          >
            <span className="flex items-center gap-2 text-small">
              <span
                aria-hidden="true"
                className="grid size-6 shrink-0 place-items-center rounded-md text-[11px] font-semibold"
                style={{ background: `var(--h-${hue}-bg)`, color: `var(--h-${hue})` }}
              >
                {initialsOf(m.from_address)}
              </span>
              <bdi className="min-w-0 truncate text-muted">{m.from_address}</bdi>
              <time dateTime={m.received_at} className="ml-auto shrink-0 text-muted">
                {shortWhen(m.received_at)}
              </time>
            </span>
            <span className="font-medium" dir="auto">
              {m.subject}
            </span>
            <span className="text-small text-muted">{chipsOf(m).join(" · ")}</span>
          </Link>
        );
      })}
    </section>
  );
}

function Brief({
  actions,
  yours,
  anyData,
  quiet,
  mail,
}: {
  actions: BriefAction[];
  yours: number;
  anyData: boolean;
  /** Setup, legal answers, debriefs, interviews and new jobs are all empty too. */
  quiet: boolean;
  /** Recruiter mail that waits for an answer, newest first. */
  mail: MailMessageOut[];
}) {
  return (
    <section
      aria-labelledby="brief-heading"
      className="rounded-2xl border border-line bg-primary-soft p-4"
    >
      <p className="text-small font-semibold tracking-wide text-primary uppercase">
        Needs you · This week
      </p>
      <h2 id="brief-heading" className="text-h2 font-semibold">
        {briefHeading(actions.length, yours, anyData, quiet)}
      </h2>
      <p className="text-small text-muted">Nothing is sent without your click.</p>
      {actions.length === 0 && yours > 0 && (
        <p className="mt-1 text-small">Start with the Your move cards below.</p>
      )}
      {actions.length > 0 && (
        <ol className="mt-3 flex flex-col gap-2">
          {actions.map((a, i) => (
            <li key={a.id} className="rounded-xl border border-line bg-surface p-3">
              <ActionRow
                a={
                  a.id === "replies" && !anyData
                    ? {
                        ...a,
                        detail:
                          "Turn the ones you are working on into tracked applications. Nothing is added unless you do it.",
                      }
                    : a
                }
                n={i + 1}
              />
              {a.id === "replies" && <MailSubRows mail={mail} tracked={anyData} />}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function CardView({ card }: { card: Card }) {
  return (
    <li
      className="rounded-xl border border-line border-t-4 bg-surface p-3 shadow-sm"
      data-who={card.who}
    >
      <div className="flex items-start justify-between gap-2">
        <Link
          to={`/jobs/${card.jobId}`}
          dir="auto"
          className="inline-flex min-h-11 items-center font-semibold text-ink no-underline md:min-h-0"
        >
          {card.title}
        </Link>
        <span
          className={`shrink-0 rounded-md px-1.5 text-small font-semibold ${card.stale ? "bg-warn-bg text-warn" : "bg-neutral-bg text-neutral"}`}
        >
          {card.stale ? "Stale " : ""}
          {card.days}d
        </span>
      </div>
      <bdi className="block text-small text-muted">{card.company}</bdi>
      <p className="mt-2 flex items-center gap-2">
        <span
          className={`rounded px-1.5 text-small font-semibold tracking-wide uppercase ${card.who === "you" ? "bg-primary text-surface" : "border border-line-strong text-ink"}`}
        >
          {card.who === "you" ? "Your move" : "Their move"}
        </span>
      </p>
      <p className="mt-1 text-small">{card.step}</p>
      <div className="mt-2 flex justify-end">
        <Link to={card.action.to} className={card.who === "you" ? filled : outlined}>
          {card.action.label}
        </Link>
      </div>
    </li>
  );
}

const FILTERS: { id: Filter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "you", label: "Waiting on you" },
  { id: "them", label: "Waiting on them" },
  { id: "stale", label: "Stale" },
];

function Board({ columns }: { columns: Column[] }) {
  const [filter, setFilter] = useState<Filter>("all");
  const all = columns.flatMap((c) => c.cards);
  const count = (f: Filter) => all.filter((c) => matches(c, f)).length;
  if (pipelineIsEmpty(columns))
    return (
      <section
        aria-labelledby="pipeline-heading"
        className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-2xl border border-line bg-surface p-3"
      >
        <h2
          id="pipeline-heading"
          className="text-small font-semibold tracking-wide text-muted uppercase"
        >
          Pipeline
        </h2>
        <p className="min-w-0 flex-1 text-small">
          No applications yet. Save a job or track one from a recruiter mail.
        </p>
        <Link to="/jobs" className={filled}>
          Find jobs
        </Link>
        <Link to="/inbox" className={outlined}>
          Open Inbox
        </Link>
      </section>
    );
  return (
    <section aria-labelledby="pipeline-heading" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2
          id="pipeline-heading"
          className="mr-2 text-small font-semibold tracking-wide text-muted uppercase"
        >
          Pipeline
        </h2>
        {FILTERS.map((f) => (
          <button
            key={f.id}
            type="button"
            aria-pressed={filter === f.id}
            onClick={() => setFilter(f.id)}
            className={`inline-flex min-h-11 items-center gap-1 rounded-full border md:min-h-9 px-3 text-small font-semibold ${filter === f.id ? "btn-main" : "border-secondary-border bg-surface text-secondary-fg"}`}
          >
            {f.label} <span className="font-normal">{count(f.id)}</span>
          </button>
        ))}
      </div>
      <ScrollBox label="Pipeline board" className="pb-2">
        <div className="grid min-w-[1000px] grid-cols-5 gap-3 lg:min-w-0">
          {columns.map((col) => {
            const shown = col.cards.filter((c) => matches(c, filter));
            return (
              <section
                key={col.id}
                aria-label={col.label}
                className={`rounded-2xl border border-line ${HUE[col.hue].col} p-2`}
              >
                <h3 className={`flex justify-between px-1 pb-2 font-semibold ${HUE[col.hue].head}`}>
                  {col.label}
                  <span className="rounded-full bg-surface px-2 text-small">{shown.length}</span>
                </h3>
                <ul className="flex flex-col gap-2">
                  {shown.map((c) => (
                    <CardView key={c.id} card={c} />
                  ))}
                </ul>
                {shown.length === 0 && (
                  <p className="px-1 text-small text-muted">
                    {EMPTY_HINT[col.id] ?? "Nothing here."}
                  </p>
                )}
              </section>
            );
          })}
        </div>
      </ScrollBox>
    </section>
  );
}

const when = new Intl.DateTimeFormat("en", {
  weekday: "short",
  hour: "numeric",
  minute: "2-digit",
});

const FORMAT: Record<string, string> = {
  phone: "Phone",
  video: "Video",
  onsite: "On-site",
};

/** "in 3 h 20 min", "in 2 days", or "" once it has started. */
function inHours(iso: string, now = Date.now()): string {
  const min = Math.round((Date.parse(iso) - now) / 60_000);
  if (min <= 0) return "";
  if (min < 60) return `in ${min} min`;
  if (min < 24 * 60) return `in ${Math.floor(min / 60)} h ${min % 60} min`;
  return `in ${Math.round(min / (24 * 60))} days`;
}

function minutes(round: InterviewOut): string {
  if (!round.ends_at) return "";
  return `${Math.round((Date.parse(round.ends_at) - Date.parse(round.starts_at)) / 60_000)} min`;
}

function NextInterviewCard({ round }: { round: InterviewOut }) {
  return (
    <section aria-labelledby="next-interview-heading" className={`${panel} p-4`}>
      <h2
        id="next-interview-heading"
        className="text-small font-semibold tracking-wide text-muted uppercase"
      >
        Next interview
      </h2>
      <p className="mt-1 text-h2 font-semibold">
        {when.format(new Date(round.starts_at))}{" "}
        <span className="text-small font-normal text-muted">{inHours(round.starts_at)}</span>
      </p>
      <p className="font-medium">
        <Link to={`/jobs/${round.job.id}`} dir="auto" className="underline">
          {round.job.title}
        </Link>{" "}
        · <bdi>{round.job.company_name}</bdi>
      </p>
      <p className="text-small text-muted">
        {[FORMAT[round.format ?? ""], round.with_whom && `with ${round.with_whom}`, minutes(round)]
          .filter(Boolean)
          .join(" · ")}
      </p>
      {round.checklist && (
        <p className="mt-2 text-small">
          Day checklist: {round.checklist.length} of {Object.keys(CHECKLIST_LABELS).length} done
          {round.checklist.length < Object.keys(CHECKLIST_LABELS).length && (
            <span className="text-muted">
              {" "}
              · next:{" "}
              {
                CHECKLIST_LABELS[
                  (Object.keys(CHECKLIST_LABELS) as (keyof typeof CHECKLIST_LABELS)[]).find(
                    (k) => !round.checklist!.includes(k),
                  )!
                ]
              }
            </span>
          )}
        </p>
      )}
      <RoundLinks round={round} />
      <Link to="/applications?tab=interviews" className={`${filled} mt-3`}>
        Open prep
      </Link>
    </section>
  );
}

/** The next interview, for the right-hand column. Same Today answer as the board, so no extra request.
 * Its one home: Coming up lists the rounds after it. */
export function NextInterview() {
  const { off, today } = useTrackerToday();
  const round = today.data?.interviews_soon[0];
  return off || !round ? null : <NextInterviewCard round={round} />;
}

export function TodayBoard({ quiet }: { quiet: boolean }) {
  const { off, today, apps, mail } = useTodayData();
  const [now] = useState(() => Date.now());
  if (off) return null;
  if (today.isError || apps.isError)
    return (
      <section aria-label="Your applications">
        <LoadError
          what="Your applications"
          error={today.error ?? apps.error}
          onRetry={() => {
            void today.refetch();
            void apps.refetch();
          }}
        />
      </section>
    );
  if (!today.data || !apps.data) return <p className="text-muted">Loading your applications…</p>;
  const items = apps.data.items;
  // A scam-risk mail never becomes a Today card until the person reports it as fine.
  const waitingMail = mail.filter(
    (m) => ["recruiter_outreach", "info_request"].includes(m.category) && !isFlagged(m),
  );
  const ghosted = today.data.counts.maybe_ghosted;
  const columns = buildColumns(items, today.data, now);
  const yours = columns.flatMap((c) => c.cards).filter((c) => matches(c, "you")).length;
  return (
    <div data-today-board className="contents">
      <Brief
        actions={buildBrief(today.data, mail)}
        yours={yours}
        anyData={items.length > 0}
        quiet={quiet}
        mail={waitingMail}
      />
      <Board columns={columns} />
      {apps.data.next_cursor && (
        <p className="text-small text-muted">
          Showing your latest {items.length} applications. All of them are in Applications.
        </p>
      )}
      {ghosted > 0 && (
        // Counted by the same follow-ups rule as the "Maybe ghosted" items on Applications.
        <Link to="/applications#follow-ups-heading" className="font-medium text-primary underline">
          {ghosted === 1
            ? "1 application looks ghosted — review"
            : `${ghosted} applications look ghosted — review`}
        </Link>
      )}
    </div>
  );
}
