import { type JobCard, useGetJobRubric, useListVendors } from "@careeros/api-client";
import { Link } from "react-router";

import { SafeLink } from "../../lib/safe-link";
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

/** A saved floor: the lowest pay per tax term and period (preferences.rate_floors). */
export type RateFloor = { amount: string; period: string; tax_term: string };

type Props = { job: JobCard; floors: RateFloor[]; now: Date; onClose: () => void };

export function DealSheet({ job, floors, now, onClose }: Props) {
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
      <RateVsFloor job={job} floors={floors} />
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

// The job's tax terms as the floors name them; "No C2C" names none.
const FLOOR_TERM: Record<string, string> = {
  c2c: "c2c",
  corp_to_corp_ok: "c2c",
  w2: "w2",
  w2_only: "w2",
  "1099": "1099",
};
const money = (n: number) => `$${n.toLocaleString("en-US", { maximumFractionDigits: 2 })}`;
const range = (a: number, b: number) => (a === b ? money(a) : `${money(a)}–${money(b)}`);

/** The job's tax terms as floor terms ("c2c", "w2", "1099"), each once. */
function taxTerms(job: JobCard): string[] {
  const mapped = (job.tax_terms.value ?? []).map((t) => FLOOR_TERM[t]);
  return [...new Set(mapped.filter((t): t is string => Boolean(t)))];
}

/** One line per tax term the job offers that has a floor for the same period; never a floor
 * of another term (C2C and W2 pay are not the same thing). */
export function floorLines(job: JobCard, floors: RateFloor[]): { name: string; text: string }[] {
  const pay = job.pay;
  const period = pay?.min?.period ?? pay?.max?.period;
  if (!pay || !period) return [];
  const lo = Number(pay.min?.amount ?? pay.max?.amount);
  const hi = Number(pay.max?.amount ?? pay.min?.amount);
  // A salaried full-time job has no tax term; it is compared with the full-time floor.
  const fullTime = (job.employment_type.value ?? []).includes("full_time") ? ["full_time"] : [];
  return [...fullTime, ...taxTerms(job)].flatMap((term) => {
    const floor = floors.find((f) => f.tax_term === term && f.period === period);
    if (!floor) return [];
    const f = Number(floor.amount);
    const name = term === "full_time" ? "full-time" : term.toUpperCase();
    const mine = `your ${name} floor of ${money(f)}/${period === "year" ? "yr" : "hr"}`;
    if (lo >= f) return [{ name, text: `${range(lo - f, hi - f)} above ${mine}` }];
    if (hi < f) return [{ name, text: `${range(f - hi, f - lo)} below ${mine}` }];
    return [{ name, text: `Low end is ${money(f - lo)} below ${mine}` }];
  });
}

function RateVsFloor({ job, floors }: { job: JobCard; floors: RateFloor[] }) {
  const pay = job.pay;
  const lines = floorLines(job, floors);
  return (
    <Section title="Rate vs your floor">
      {pay ? (
        <>
          <p className="font-semibold">{formatPay(pay)}</p>
          <p className="text-small text-muted">
            {pay.quote ? "from the posting" : "from the job board"}
          </p>
          {lines.map((line) => (
            <p key={line.name} className="text-small">
              {line.text}
            </p>
          ))}
          {lines.length > 1 && (
            <p className="text-small text-muted">
              {`(the posting gives one range for ${lines.map((l) => l.name).join(" and ")})`}
            </p>
          )}
          {floors.length === 0 && (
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
