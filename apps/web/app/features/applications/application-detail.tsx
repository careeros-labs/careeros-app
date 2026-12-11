import {
  type ApplicationOut,
  useGetApplication,
  useGetApplicationTimeline,
  useGetJob,
  useGetMe,
  useListFollowUps,
  useListVendors,
} from "@careeros/api-client";
import { useId, useState } from "react";
import { Link, useSearchParams } from "react-router";

import { SecondaryButton } from "../../components/button";
import { DetailPane, SLIDE_IN, Tabs } from "../../components/detail-pane";
import { SafeLink, safeHref } from "../../lib/safe-link";
import { STAGE_LABELS } from "../../lib/stages";
import { isProfileGap, kindLabel, payLine, shownFit } from "../jobs/format";
import { placeLine } from "../jobs/job-facts";
import { AddEventForm } from "./add-event-form";
import { ApplyRunPanel } from "./apply-run-panel";
import { nextStep } from "./application-list";
import { ContractPanel, OfferPanel, hasOfferTab, useApplicationContracts } from "./money-tabs";
import { RoundsPanel } from "./rounds-panel";
import { ScreeningAnswers } from "./screening-answers";
import { StageSelect } from "./stage-select";
import { TimelinePanel } from "./timeline-panel";

type OnMoved = (updated: ApplicationOut, from: ApplicationOut["stage"]) => void;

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
  const loaded = items.find((item) => item.id === id);
  // An address with an id that is not on the loaded page (a later page, or a reload) asks for it.
  const fetched = useGetApplication(id, { query: { enabled: !loaded } });
  const application = loaded ?? fetched.data;
  const [drafting, setDrafting] = useState(false);
  return (
    <DetailPane
      label="Application details"
      id={id}
      ids={items.map((item) => item.id)}
      hrefFor={hrefFor}
      wide={wide}
      plural="applications"
      singular="application"
    >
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
    </DetailPane>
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
      <Sections application={application} />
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

function Sections({ application }: { application: ApplicationOut }) {
  const contracts = useApplicationContracts(application.id);
  const [url] = useSearchParams();
  return (
    <Tabs
      label="Application sections"
      initial={url.get("section") ?? undefined}
      tabs={[
        {
          name: "Timeline",
          panel: (
            <div className="flex flex-col gap-4">
              <ApplyRunPanel application={application} />
              <RoundsPanel application={application} />
              <TimelinePanel application={application} />
            </div>
          ),
        },
        { name: "Job", panel: <JobTab jobId={application.job.id} /> },
        { name: "Vendor", panel: <VendorTab jobId={application.job.id} /> },
        { name: "Notes", panel: <NotesTab applicationId={application.id} /> },
        ...(hasOfferTab(application.stage)
          ? [{ name: "Offer", panel: <OfferPanel applicationId={application.id} /> }]
          : []),
        ...(contracts.length
          ? [
              {
                name: "Contract",
                panel: <ContractPanel contractIds={contracts.map((c) => c.id)} />,
              },
            ]
          : []),
      ]}
    />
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
      <ScreeningAnswers applicationId={applicationId} />
    </div>
  );
}
