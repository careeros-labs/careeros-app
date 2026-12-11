import type { FitOut, JobCard } from "@careeros/api-client";
import { Check, CircleHelp, X } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";

import { Term } from "../../components/term";
import { SafeLink } from "../../lib/safe-link";
import { STAGE_LABELS } from "../../lib/stages";
import { TAX_TERM_LABELS, WORKPLACE_LABELS } from "../../lib/job-labels";
import { fitText, kindLabel } from "./format";

const pill = "inline-block rounded-full px-2.5 py-0.5 text-small font-medium";

/** C2C / W2 / 1099 tags; nothing when the tax terms are unknown. */
export function TaxTags({ terms }: { terms: JobCard["tax_terms"] }) {
  if (!terms.value?.length) return null;
  return (
    <ul aria-label="Tax terms" className="inline-flex flex-wrap gap-1">
      {terms.value.map((term) => (
        <li key={term} className={`${pill} bg-primary-soft text-primary`}>
          {TAX_TERM_LABELS[term]}
        </li>
      ))}
    </ul>
  );
}

/** "C2H" when the API says the job is contract-to-hire; nothing otherwise. */
export function ContractToHireChip({ type }: { type: JobCard["employment_type"] }) {
  if (!type.value?.includes("contract_to_hire")) return null;
  return <span className={`${pill} bg-primary-soft text-primary`}>C2H</span>;
}

/** "Watching: Example Bank": the watched names this job matches. */
export function WatchingChip({ names }: { names: JobCard["watching"] }) {
  if (!names?.length) return null;
  return (
    <span className={`${pill} bg-primary-soft text-ink`}>
      Watching: <bdi>{names.join(", ")}</bdi>
    </span>
  );
}

/** Grey pills for a closed job and for the job's stage in Applications. Grey, never red. */
type StatusPillsProps = { job: Pick<JobCard, "closed" | "my_application">; isNew?: boolean };

export function StatusPills({ job, isNew = false }: StatusPillsProps) {
  return (
    <>
      {isNew && <span className={`${pill} bg-primary-soft text-ink`}>New</span>}
      {job.closed && <span className={`${pill} bg-soft text-muted`}>Closed</span>}
      {job.my_application && (
        <span className={`${pill} bg-ok-bg text-ok`}>{STAGE_LABELS[job.my_application.stage]}</span>
      )}
    </>
  );
}

/** "Acme Analytics · Employer"; the kind is left out when unknown. Outside text sits in <bdi>. */
export function CompanyLine({ job }: { job: Pick<JobCard, "company" | "company_as_given"> }) {
  const { company, company_as_given: asGiven } = job;
  if (!company && asGiven.value) {
    return (
      <span>
        <bdi>{asGiven.value}</bdi> · Company (as the page says)
      </span>
    );
  }
  if (!company) return <span>Company not stated</span>;
  const kind = kindLabel(company.kind);
  return (
    <span>
      <bdi>{company.name}</bdi>
      {kind && ` · ${kind}`}
    </span>
  );
}

/** Why the company has its kind: the posting's own words, or our list of staffing firms. */
export function CompanyKindProof({ company }: { company: JobCard["company"] }) {
  const proof = "text-small text-muted";
  if (company?.kind_quote) {
    return (
      <p className={proof}>
        From the posting: “<bdi>{company.kind_quote}</bdi>”
      </p>
    );
  }
  if (company?.kind === "staffing_agency")
    return <p className={proof}>Listed as a staffing firm</p>;
  return null;
}

/** "Austin, TX · Remote", or the posting's own workplace words when it gave them. */
export function placeLine(
  job: Pick<JobCard, "locations" | "workplace" | "workplace_quote">,
): string {
  const workplace = job.workplace_quote
    ? `${job.workplace_quote} · from the posting`
    : job.workplace && WORKPLACE_LABELS[job.workplace];
  return [...job.locations, workplace].filter(Boolean).join(" · ");
}

/** One fact: its value or "Not stated" (never guessed), then the posting's own words as proof. */
export function FactItem({
  label,
  value,
  quote,
}: {
  label: ReactNode;
  value: ReactNode;
  quote: string | null | undefined;
}) {
  return (
    <div className="py-2">
      <dt className="text-small text-muted">{label}</dt>
      <dd>
        <p className="font-medium">{value ?? "Not stated"}</p>
        {value != null && quote && (
          <p className="text-small text-muted">
            From the posting: “<bdi>{quote}</bdi>”
          </p>
        )}
      </dd>
    </div>
  );
}

/** Shown where the match would be when there is no fit: not open to you, or no preferences yet. */
export function PreferencesHint({ job }: { job: Pick<JobCard, "open_to_you"> }) {
  const open = job.open_to_you;
  if (open?.state === "not_open") {
    return (
      <span className="text-small font-medium text-ink">
        Not open to you:{" "}
        {open.quote ? (
          <>
            “<bdi>{open.quote}</bdi>”
          </>
        ) : (
          open.reason
        )}
      </span>
    );
  }
  return (
    <Link to="/me" className="text-small text-primary underline">
      Set your preferences to see how well jobs fit
    </Link>
  );
}

const ruleDay = new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeZone: "UTC" });

/** CO-LEGAL-03: the rule an "open to you" answer rests on, its official page, the date the rules
 * were written from it (not a re-check of the page), and that it is not legal advice. */
export function EligibilityRule({ job }: { job: Pick<JobCard, "open_to_you"> }) {
  const open = job.open_to_you;
  if (!open) return null;
  return (
    <p className="text-small text-muted">
      Rule: <SafeLink href={open.rule_link}>{open.rule}</SafeLink> (rules written{" "}
      {ruleDay.format(new Date(open.as_of))}). {open.note}
    </p>
  );
}

// Each reason says its status in words for screen readers; the icon is never the only sign.
const REASON = {
  match: { Icon: Check, word: "Matches", tone: "text-ok" },
  miss: { Icon: X, word: "Does not match", tone: "text-ink" },
  check: { Icon: CircleHelp, word: "Check this", tone: "text-muted" },
} as const;

/** The backend's match label first, then one line per reason. */
export function WhyThisJob({ fit }: { fit: FitOut }) {
  return (
    <section aria-labelledby="why-this-job" className="rounded-card border border-line p-4">
      <h3 id="why-this-job" className="font-semibold">
        Why this job: <Term word="fit score">{fitText(fit)}</Term>
      </h3>
      <ul className="mt-2 flex flex-col gap-1.5">
        {fit.reasons.map((reason) => {
          const { Icon, word, tone } = REASON[reason.status];
          return (
            <li key={reason.fact + reason.text} className="flex items-start gap-2">
              <Icon size={16} aria-hidden="true" className={`mt-0.5 shrink-0 ${tone}`} />
              <span>
                <span className="sr-only">{word}: </span>
                {reason.text}
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
