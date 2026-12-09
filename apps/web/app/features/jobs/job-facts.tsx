import type { FitOut, JobCard } from "@careeros/api-client";
import { Check, CircleHelp, X } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";

import { STAGE_LABELS } from "../../lib/stages";
import { TAX_TERM_LABELS, WORKPLACE_LABELS } from "../../lib/job-labels";
import { fitText, kindLabel } from "./format";

const pill = "inline-block rounded-full px-2.5 py-0.5 text-caption font-medium";

/** C2C / W2 / 1099 tags; nothing when the tax terms are unknown. */
export function TaxTags({ terms }: { terms: JobCard["tax_terms"] }) {
  if (!terms.value?.length) return null;
  return (
    <ul aria-label="Tax terms" className="inline-flex flex-wrap gap-1">
      {terms.value.map((term) => (
        <li key={term} className={`${pill} bg-primary text-primary-ink`}>
          {TAX_TERM_LABELS[term]}
        </li>
      ))}
    </ul>
  );
}

/** Grey pills for a closed job and for the job's stage in Applications. Grey, never red. */
export function StatusPills({ job }: { job: Pick<JobCard, "closed" | "my_application"> }) {
  return (
    <>
      {job.closed && <span className={`${pill} bg-soft text-muted`}>Closed</span>}
      {job.my_application && (
        <span className={`${pill} bg-ok-bg text-ok`}>{STAGE_LABELS[job.my_application.stage]}</span>
      )}
    </>
  );
}

/** "Acme Analytics · Direct employer"; the kind is left out when unknown. Outside text sits in <bdi>. */
export function CompanyLine({ company }: { company: JobCard["company"] }) {
  if (!company) return <span>Company not stated</span>;
  const kind = kindLabel(company.kind);
  return (
    <span>
      <bdi>{company.name}</bdi>
      {kind && ` · ${kind}`}
    </span>
  );
}

export function placeLine(job: Pick<JobCard, "locations" | "workplace">): string {
  const workplace = job.workplace ? [WORKPLACE_LABELS[job.workplace]] : [];
  return [...job.locations, ...workplace].join(" · ");
}

/** One fact: its value or "Not stated" (never guessed), then the posting's own words as proof. */
export function FactItem({
  label,
  value,
  quote,
}: {
  label: string;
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

/** Shown where the match would be when there is no fit yet (no profile preferences). */
export function PreferencesHint() {
  return (
    <Link to="/me" className="text-small text-primary underline">
      Set your preferences to see how well jobs fit
    </Link>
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
        Why this job: {fitText(fit)}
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
