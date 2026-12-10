import {
  type ApplicationOut,
  useGetApplication,
  useGetApplicationTimeline,
  useGetJob,
  useGetMe,
  useListFollowUps,
  useListVendors,
} from "@careeros/api-client";
import { type KeyboardEvent as ReactKeyboardEvent, useEffect, useId, useState } from "react";
import { Link, useNavigate } from "react-router";

import { SecondaryButton } from "../../components/button";
import { letterKeysOn } from "../../lib/letter-keys";
import { SafeLink, safeHref } from "../../lib/safe-link";
import { STAGE_LABELS } from "../../lib/stages";
import { isTyping } from "../../shell/shortcuts";
import { isProfileGap, kindLabel, payLine, shownFit } from "../jobs/format";
import { placeLine } from "../jobs/job-facts";
import { AddEventForm } from "./add-event-form";
import { nextStep } from "./application-list";
import { RoundsPanel } from "./rounds-panel";
import { StageSelect } from "./stage-select";
import { TimelinePanel } from "./timeline-panel";

type OnMoved = (updated: ApplicationOut, from: ApplicationOut["stage"]) => void;

// The owner's one detail pattern (design v6): the list slides narrow, the item fills the right.
// It slides in with transform and opacity only; reduced motion shows it at once.
export const SLIDE_IN =
  "transition-[translate,opacity] duration-250 ease-out starting:opacity-0 motion-reduce:transition-none";

const shortDay = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric" });

/** A fixed follow-up email; anything unknown stays a [blank] for the person to fill in. */
export function followUpDraft(application: ApplicationOut, myName: string | null | undefined) {
  const { title, company_name: company } = application.job;
  const applied = application.applied_at
    ? ` on ${shortDay.format(new Date(application.applied_at))}`
    : "";
  return (
    `Subject: Following up — ${title}\n\n` +
    "Hi [Name],\n\n" +
    `I applied for the ${title} role at ${company ?? "[Company]"}${applied}. ` +
    "I'm still interested. Is there any news, or anything else you need from me?\n\n" +
    `Best,\n${myName || "[Your name]"}`
  );
}

/** The narrow list beside an open application: every loaded item, the open one marked. */
export function NarrowList({
  items,
  openId,
  hrefFor,
}: {
  items: ApplicationOut[];
  openId: string;
  hrefFor: (id: string | null) => string;
}) {
  return (
    <ul
      aria-label="Applications"
      className={`flex flex-col gap-1 rounded-card bg-surface p-2 shadow-sm ${SLIDE_IN} starting:-translate-x-6`}
    >
      {items.map((application) => (
        <li key={application.id}>
          <Link
            to={hrefFor(application.id)}
            aria-current={application.id === openId ? "true" : undefined}
            className="flex min-h-11 flex-col justify-center rounded-xl px-3 py-2 hover:bg-soft aria-[current]:bg-primary-soft"
          >
            <bdi className="font-medium">{application.job.title}</bdi>
            <span className="text-small text-muted">
              <bdi>{application.job.company_name ?? "Company not stated"}</bdi> ·{" "}
              {STAGE_LABELS[application.stage]}
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

type Props = {
  id: string;
  items: ApplicationOut[];
  hrefFor: (id: string | null) => string;
  wide: boolean;
  onMoved: OnMoved;
};

/** One application: header with its actions, a three-line verdict, then Timeline | Job | Vendor | Notes. */
export function ApplicationDetail({ id, items, hrefFor, wide, onMoved }: Props) {
  const navigate = useNavigate();
  const at = items.findIndex((item) => item.id === id);
  const loaded = items[at];
  // An address with an id that is not on the loaded page (a later page, or a reload) asks for it.
  const fetched = useGetApplication(id, { query: { enabled: !loaded } });
  const application = loaded ?? fetched.data;
  const [drafting, setDrafting] = useState(false);

  const go = (to: string | null) => void navigate(hrefFor(to));
  const step = (by: number) => {
    const next = items[at + by];
    if (at >= 0 && next) go(next.id);
  };
  // J / K move the open item, Esc slides back; never while typing or with a dialog open.
  useEffect(() => {
    const keys = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (isTyping(event.target) || document.querySelector("dialog[open]")) return;
      if (event.key === "Escape") return void navigate(hrefFor(null));
      if (!letterKeysOn()) return;
      const key = event.key.toLowerCase();
      if (key === "j" || key === "k") {
        const next = items[at + (key === "j" ? 1 : -1)];
        if (at >= 0 && next) void navigate(hrefFor(next.id));
      }
    };
    window.addEventListener("keydown", keys);
    return () => window.removeEventListener("keydown", keys);
  }, [items, at, hrefFor, navigate]);

  return (
    <section
      aria-label="Application details"
      className={`flex min-w-0 flex-col gap-4 rounded-card bg-surface p-4 shadow-sm md:p-6 ${SLIDE_IN} starting:translate-x-6`}
    >
      <div className="flex flex-wrap items-center gap-2 text-small">
        <Link
          to={hrefFor(null)}
          aria-label={wide ? "Close the details" : undefined}
          className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-full font-medium text-primary underline"
        >
          {wide ? (
            <span aria-hidden="true" className="text-h2 leading-none">
              ×
            </span>
          ) : (
            "Back to applications"
          )}
        </Link>
        {at >= 0 && (
          <>
            <span className="ml-auto text-muted">
              {at + 1} of {items.length}
            </span>
            <SecondaryButton onClick={() => step(-1)}>
              Prev<span className="sr-only"> application</span>
            </SecondaryButton>
            <SecondaryButton onClick={() => step(1)}>
              Next<span className="sr-only"> application</span>
            </SecondaryButton>
          </>
        )}
      </div>
      {application ? (
        <Body
          application={application}
          onMoved={onMoved}
          drafting={drafting}
          onDraft={() => setDrafting((was) => !was)}
        />
      ) : fetched.isError ? (
        <p role="alert">This application could not be loaded.</p>
      ) : (
        <p className="text-muted">Loading…</p>
      )}
    </section>
  );
}

function Body({
  application,
  onMoved,
  drafting,
  onDraft,
}: {
  application: ApplicationOut;
  onMoved: OnMoved;
  drafting: boolean;
  onDraft: () => void;
}) {
  const { job } = application;
  const draftButton = (
    <SecondaryButton aria-expanded={drafting} onClick={onDraft}>
      Draft follow-up
    </SecondaryButton>
  );
  return (
    <>
      <header className="flex flex-col gap-2">
        <h2 className="text-h2 font-semibold">
          <bdi>{job.title}</bdi>
        </h2>
        <p className="text-muted">
          <bdi>{job.company_name ?? "Company not stated"}</bdi>
        </p>
        {/* The actions stay at the top, whatever tab is open. */}
        <div className="flex flex-wrap items-center gap-2">
          <StageSelect application={application} onMoved={onMoved} />
          {draftButton}
        </div>
      </header>
      <Verdict application={application} draftButton={draftButton} />
      {drafting && <FollowUpDraft application={application} />}
      <Tabs application={application} />
    </>
  );
}

/** ✓ a strength, ! a risk or the wait, → the next step: each line only when the API knows it. */
function Verdict({
  application,
  draftButton,
}: {
  application: ApplicationOut;
  draftButton: React.ReactNode;
}) {
  const [now] = useState(() => new Date());
  const followUps = useListFollowUps();
  const job = useGetJob(application.job.id);
  const followUp = followUps.data?.items.find((f) => f.application_id === application.id);
  const next = nextStep(application, followUp, now);
  // A "fill in your profile" prompt is not a fact about this job.
  const reasons = (job.data ? shownFit(job.data)?.reasons : undefined)?.filter(
    (r) => !isProfileGap(r),
  );
  const strength = reasons?.find((r) => r.status === "match")?.text;
  const miss = reasons?.find((r) => r.status === "miss")?.text;
  const check = reasons?.find((r) => r.status === "check")?.text;
  // Bad news never drops out: a due follow-up and a real miss both get a line.
  const risks = followUp ? [next.reason, miss] : [miss ?? check];
  const apply = application.stage === "saved" && job.data && safeHref(job.data.apply_url);
  return (
    <ul aria-label="Verdict" className="flex flex-col gap-1 rounded-xl bg-soft p-3">
      {strength && (
        <li className="flex gap-2">
          <span aria-hidden="true">✓</span>
          <span className="sr-only">Strength: </span>
          <span>{strength}</span>
        </li>
      )}
      {risks.filter(Boolean).map((risk) => (
        <li key={risk} className="flex gap-2">
          <span aria-hidden="true">!</span>
          <span className="sr-only">Watch: </span>
          <span>{risk}</span>
        </li>
      ))}
      <li className="flex flex-wrap items-center gap-2">
        <span aria-hidden="true">→</span>
        <span className="sr-only">Next: </span>
        <span className="font-medium">{next.step}</span>
        {next.step.startsWith("Follow up") && draftButton}
        {apply && job.data && (
          <SafeLink href={job.data.apply_url}>
            Apply<span className="sr-only"> to {application.job.title}</span>
          </SafeLink>
        )}
      </li>
    </ul>
  );
}

function FollowUpDraft({ application }: { application: ApplicationOut }) {
  const me = useGetMe();
  const id = useId();
  const [said, setSaid] = useState("");
  const draft = followUpDraft(application, me.data?.name);
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-small font-medium">
        Follow-up draft
      </label>
      <p className="text-small text-muted">
        A draft only: copy it into your own email. CareerOS never sends it.
      </p>
      <textarea
        id={id}
        readOnly
        rows={8}
        value={draft}
        className="rounded-xl border border-line-strong bg-surface px-3 py-2"
      />
      <div className="flex flex-wrap items-center gap-2">
        <SecondaryButton
          onClick={() =>
            navigator.clipboard.writeText(draft).then(
              () => setSaid("Copied. CareerOS never sends it."),
              () => setSaid("Could not copy. Select the text and copy it."),
            )
          }
        >
          Copy draft
        </SecondaryButton>
        <output className="text-small">{said}</output>
      </div>
    </div>
  );
}

const TABS = ["Timeline", "Job", "Vendor", "Notes"] as const;
type TabName = (typeof TABS)[number];

/** Tabs as the ARIA pattern: one tab stop, arrow keys, Home and End move between them. */
function Tabs({ application }: { application: ApplicationOut }) {
  const base = useId();
  const [shown, setShown] = useState<TabName>("Timeline");
  const tabId = (name: TabName) => `${base}-${name}-tab`;
  function onKey(event: ReactKeyboardEvent) {
    const at = TABS.indexOf(shown);
    const to = {
      ArrowRight: (at + 1) % TABS.length,
      ArrowLeft: (at - 1 + TABS.length) % TABS.length,
      Home: 0,
      End: TABS.length - 1,
    }[event.key];
    if (to === undefined) return;
    event.preventDefault();
    const name = TABS[to] ?? "Timeline";
    setShown(name);
    document.getElementById(tabId(name))?.focus();
  }
  return (
    <div className="flex flex-col gap-3">
      <div
        role="tablist"
        aria-label="Application sections"
        className="flex gap-1 border-b border-line"
      >
        {TABS.map((name) => (
          <button
            key={name}
            id={tabId(name)}
            type="button"
            role="tab"
            aria-selected={shown === name}
            aria-controls={`${base}-${name}-panel`}
            tabIndex={shown === name ? 0 : -1}
            onClick={() => setShown(name)}
            onKeyDown={onKey}
            className="-mb-px min-h-11 border-b-2 border-transparent px-3 font-medium text-muted aria-selected:border-primary aria-selected:text-ink"
          >
            {name}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`${base}-${shown}-panel`} aria-labelledby={tabId(shown)}>
        {shown === "Timeline" && (
          <div className="flex flex-col gap-4">
            <RoundsPanel application={application} />
            <TimelinePanel application={application} />
          </div>
        )}
        {shown === "Job" && <JobTab jobId={application.job.id} />}
        {shown === "Vendor" && <VendorTab jobId={application.job.id} />}
        {shown === "Notes" && <NotesTab applicationId={application.id} />}
      </div>
    </div>
  );
}

function JobTab({ jobId }: { jobId: string }) {
  const job = useGetJob(jobId);
  if (job.isPending) return <p className="text-muted">Loading the job…</p>;
  if (job.isError) return <p role="alert">The job could not be loaded.</p>;
  const { pay, tax_terms: terms, end_client: client } = job.data;
  return (
    <div className="flex flex-col gap-2">
      <p className="font-medium">{payLine(pay)}</p>
      <p className="text-small">{placeLine(job.data) || "Place not stated"}</p>
      <p className="text-small">
        Tax terms: {(terms.value ?? []).join(", ").toUpperCase() || "Not stated"}
      </p>
      {client.value && (
        <p className="text-small">
          Client: <bdi>{client.value}</bdi>
        </p>
      )}
      <Link to={`/jobs/${jobId}`} className="font-medium text-primary underline">
        Open the full job
      </Link>
    </div>
  );
}

function VendorTab({ jobId }: { jobId: string }) {
  const job = useGetJob(jobId);
  const company = job.data?.company;
  const vendor = company && company.kind !== "employer" && company.kind !== "unknown";
  const vendors = useListVendors(undefined, { query: { enabled: Boolean(vendor) } });
  if (job.isPending) return <p className="text-muted">Loading…</p>;
  if (!company) return <p className="text-muted">The posting does not name the company.</p>;
  if (company.kind === "employer") {
    return <p>Direct employer: no vendor in between.</p>;
  }
  if (!vendor) return <p className="text-muted">We do not know if a vendor is in between.</p>;
  const mine = vendors.data?.items.find((v) => v.name.toLowerCase() === company.name.toLowerCase());
  const card = mine?.scorecard;
  return (
    <div className="flex flex-col gap-1">
      <p>
        <bdi className="font-medium">{company.name}</bdi> · {kindLabel(company.kind)}
      </p>
      {card ? (
        <p className="text-small">
          {`${card.rtrs} RTR${card.rtrs === 1 ? "" : "s"} · ${card.replies} of ${card.submissions} submission${card.submissions === 1 ? "" : "s"} answered`}
        </p>
      ) : (
        vendors.data && <p className="text-small text-muted">No history with them yet.</p>
      )}
    </div>
  );
}

function NotesTab({ applicationId }: { applicationId: string }) {
  const timeline = useGetApplicationTimeline(applicationId);
  const notes = (timeline.data?.items ?? []).filter((event) => event.type === "note" && event.note);
  return (
    <div className="flex flex-col gap-3">
      {timeline.isPending ? (
        <p className="text-muted">Loading the notes…</p>
      ) : notes.length === 0 ? (
        <p className="text-muted">No notes yet.</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {notes.map((event) => (
            <li key={event.id} className="rounded-xl bg-soft p-3">
              <bdi className="whitespace-pre-line">{event.note}</bdi>
              <span className="block text-small text-muted">
                {shortDay.format(new Date(event.at))}
              </span>
            </li>
          ))}
        </ul>
      )}
      <AddEventForm applicationId={applicationId} />
    </div>
  );
}
