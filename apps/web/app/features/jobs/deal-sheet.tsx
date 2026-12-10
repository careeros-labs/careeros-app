import { type JobCard, useGetJobRubric, useListVendors } from "@careeros/api-client";
import { Link } from "react-router";

import { SafeLink } from "../../lib/safe-link";
import { type Floor, rateText } from "./filters";
import { FIT_LABELS, formatPay, shownFit } from "./format";
import { SaveButton } from "./save-button";

// Jobs v3 deal sheet (design-v3/jobs.html): the deal behind one job, from real data only.
// Never a vendor cut, a market band or "your mail offers": the API has no honest number for them.

const STAFFING = new Set([
  "staffing_agency",
  "prime_vendor",
  "implementation_partner",
  "consulting",
]);
const DAY = 86_400_000;

type Props = { job: JobCard; floor: Floor | undefined; now: Date; onClose: () => void };

export function DealSheet({ job, floor, now, onClose }: Props) {
  const fit = shownFit(job);
  const days = Math.max(
    0,
    Math.floor((now.getTime() - Date.parse(job.posted_at ?? job.first_seen_at)) / DAY),
  );
  const client = job.end_client.value;
  return (
    <aside
      aria-label="Deal sheet"
      className="flex flex-col gap-4 rounded-card border border-line bg-surface p-4"
    >
      <div className="flex items-start justify-between gap-2">
        <div>
          <p className="text-small font-semibold">
            {fit ? `${fit.score} · ${FIT_LABELS[fit.label]} (estimate)` : "No match estimate"}
          </p>
          <h2 className="text-h3 font-semibold">
            <bdi>{job.title}</bdi>
          </h2>
          <p className="text-small text-muted">
            {[client, job.locations[0], `${days}d old`].filter(Boolean).join(" · ")}
          </p>
          {job.open_to_you && job.open_to_you.state !== "open" && (
            <p className="text-small font-medium">
              {job.open_to_you.state === "not_open" ? "Not open to you" : "Check"}:{" "}
              {job.open_to_you.quote ? `“${job.open_to_you.quote}”` : job.open_to_you.reason}
            </p>
          )}
        </div>
        <button
          type="button"
          aria-label="Close the deal sheet"
          onClick={onClose}
          className="inline-flex min-h-11 min-w-11 items-center justify-center"
        >
          <span aria-hidden="true">×</span>
        </button>
      </div>
      <WhoPays job={job} />
      <RateVsFloor job={job} floor={floor} />
      <Requirements jobId={job.id} />
      <VendorRecord job={job} />
      <p className="text-small text-muted">Nothing is sent without your click.</p>
      <div className="flex flex-wrap items-center gap-3">
        <SafeLink href={job.apply_url}>Apply on the employer's site</SafeLink>
        <Link
          to={`/jobs/${job.id}#tailor-heading`}
          className="inline-flex min-h-11 items-center font-medium text-primary underline"
        >
          Tailor resume
        </Link>
        <SaveButton job={job} />
      </div>
    </aside>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section aria-label={title} className="flex flex-col gap-1 border-t border-line pt-3">
      <h3 className="text-small font-semibold uppercase text-muted">{title}</h3>
      {children}
    </section>
  );
}

function WhoPays({ job }: { job: JobCard }) {
  const kind = job.company?.kind;
  const company = job.company?.name ?? job.company_as_given.value;
  const staffing = kind ? STAFFING.has(kind) : false;
  const client = job.end_client.value ?? (staffing ? "Client not named" : company);
  const vendor = staffing ? company : null;
  const term = (job.tax_terms.value ?? [])[0]?.toUpperCase();
  const chain = [client, vendor, term ? `You (${term})` : "You"].filter(Boolean);
  return (
    <Section title="Who pays whom">
      <p className="flex flex-wrap items-center gap-1">
        {chain.map((node, i) => (
          <span key={`${node}-${i}`} className="inline-flex items-center gap-1">
            {i > 0 && <span className="text-muted">pays →</span>}
            <bdi className="rounded-md bg-soft px-2 py-0.5">{node}</bdi>
          </span>
        ))}
      </p>
      <p className="text-small text-muted">From the posting.</p>
    </Section>
  );
}

function RateVsFloor({ job, floor }: { job: JobCard; floor: Floor | undefined }) {
  const pay = job.pay;
  const lo = Number(pay?.min?.amount ?? pay?.max?.amount);
  const hi = Number(pay?.max?.amount ?? pay?.min?.amount);
  const samePeriod = floor && pay?.min?.period === floor.period;
  let verdict: string | null = null;
  if (pay && floor && samePeriod) {
    const f = Number(floor.amount);
    const line = rateText(floor.amount, floor.period === "year" ? "year" : undefined);
    if (lo >= f) verdict = `$${lo - f}–$${hi - f} over your ${line} floor`;
    else if (hi < f) verdict = `$${f - hi}–$${f - lo} below your ${line} floor`;
    else verdict = `Low end is $${f - lo} below your ${line} floor`;
  }
  return (
    <Section title="Rate vs your floor">
      {pay ? (
        <>
          <p className="font-semibold">{formatPay(pay)}</p>
          <p className="text-small text-muted">
            {pay.quote ? "from the posting" : "from the job board"}
          </p>
          {verdict && <p className="text-small">{verdict}</p>}
          {!floor && (
            <p className="text-small text-muted">Save your lowest pay in Profile to compare.</p>
          )}
        </>
      ) : (
        <p className="text-muted">Pay not stated.</p>
      )}
    </Section>
  );
}

function Requirements({ jobId }: { jobId: string }) {
  const rubric = useGetJobRubric(jobId);
  const items = (rubric.data?.priorities ?? []).filter((p) => p.proof !== null);
  const count = (proof: string) => items.filter((p) => p.proof === proof).length;
  return (
    <Section title="Requirements">
      {rubric.data && (
        <p className="text-small">
          {`${count("proven")} proven · ${count("none")} missing · ${count("mentioned")} mentioned only`}
        </p>
      )}
      {rubric.isError && <p className="text-small text-muted">Requirements could not be loaded.</p>}
    </Section>
  );
}

function VendorRecord({ job }: { job: JobCard }) {
  const kind = job.company?.kind;
  const name = job.company?.name ?? "";
  const vendors = useListVendors(undefined, {
    query: { enabled: kind ? STAFFING.has(kind) : false },
  });
  if (!kind || !STAFFING.has(kind)) return null;
  const mine = vendors.data?.items.find((v) => v.name.toLowerCase() === name.toLowerCase());
  const card = mine?.scorecard;
  return (
    <Section title={`Your history with ${name}`}>
      {card ? (
        <p className="text-small">
          {`${card.rtrs} RTR${card.rtrs === 1 ? "" : "s"} · ${card.replies} of ${card.submissions} submission${card.submissions === 1 ? "" : "s"} answered`}
        </p>
      ) : (
        vendors.data && <p className="text-small text-muted">No history with them yet.</p>
      )}
    </Section>
  );
}
