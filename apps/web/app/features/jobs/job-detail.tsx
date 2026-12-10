import { ApiError, type JobDetail as Job, useGetJob } from "@careeros/api-client";
import { type RefObject, useState } from "react";
import { Link } from "react-router";

import { ComparePay, payToCompare } from "../../lib/compare-pay";
import { SafeLink, safeHref } from "../../lib/safe-link";
import { EMPLOYMENT_LABELS, TAX_TERM_LABELS } from "../../lib/job-labels";
import { NoAccess, isForbidden } from "../../lib/no-access";
import { formatPay, seenText } from "./format";
import {
  CompanyKindProof,
  CompanyLine,
  FactItem,
  PreferencesHint,
  StatusPills,
  WhyThisJob,
  placeLine,
} from "./job-facts";
import { JobRubric } from "./job-rubric";
import { WarningList } from "./job-warnings";
import { HowWeEstimate, RateEstimate } from "./rate-estimate";
import { PassButton } from "./pass-button";
import { SameOpening } from "./same-opening";
import { SaveButton } from "./save-button";
import { Skeleton } from "./skeleton";
import { TailorSection } from "./tailor-section";
import { SponsorHistory } from "./sponsor-history";
import { WorkAuthorization } from "./work-authorization";

// Shown with the posting's own words in "Before you apply", so not repeated in the facts line.
const WARNING_PARTS = new Set(["always_open", "scam_signs", "check_signs"]);

/** Plain dated facts, good and bad (CO-ING-08); the quality number is for ranking, never shown. */
function JobFacts({ job }: { job: Job }) {
  const facts = job.quality?.parts.filter((p) => !WARNING_PARTS.has(p.code));
  if (!facts?.length) return null;
  return (
    <p aria-label="Job facts" className="text-small text-muted">
      {facts.map((p) => p.reason).join(" · ")}
    </p>
  );
}

function ContractFacts({ job }: { job: Job }) {
  const employment = job.employment_type.value;
  const tax = job.tax_terms.value;
  const pay = job.pay?.min || job.pay?.max ? formatPay(job.pay) : null;
  return (
    <section aria-labelledby="contract-facts" className="rounded-card border border-line p-4">
      <h3 id="contract-facts" className="font-semibold">
        Contract facts
      </h3>
      <dl>
        <FactItem
          label="Employment type"
          value={employment?.length ? employment.map((e) => EMPLOYMENT_LABELS[e]).join(", ") : null}
          quote={job.employment_type.quote}
        />
        <FactItem
          label="Tax terms"
          value={tax?.length ? tax.map((t) => TAX_TERM_LABELS[t]).join(", ") : null}
          quote={job.tax_terms.quote}
        />
        <FactItem label="Pay" value={pay} quote={job.pay?.quote} />
        <FactItem
          label="End client"
          value={job.end_client.value ? <bdi>{job.end_client.value}</bdi> : null}
          quote={job.end_client.quote}
        />
      </dl>
      <div className="flex flex-col gap-1 pt-2">
        <RateEstimate job={job} />
        <HowWeEstimate />
        {pay && (
          <div className="pt-1">
            <ComparePay initial={payToCompare(job.pay, job.tax_terms)} />
          </div>
        )}
      </div>
    </section>
  );
}

type JobDetailProps = {
  jobId: string;
  listHref: string;
  // Set by the list when the user picks a job, so focus moves here; a fresh page load keeps focus where it is.
  focusRef?: RefObject<boolean>;
};

export function JobDetail({ jobId, listHref, focusRef }: JobDetailProps) {
  const { data: job, error, isPending, refetch } = useGetJob(jobId);
  const [now] = useState(() => new Date());

  if (isPending) return <Skeleton />;
  if (error instanceof ApiError && error.status === 404) {
    return (
      <div className="flex flex-col items-start gap-2 py-6">
        <p className="font-medium">This job was removed.</p>
        <Link to={listHref} className="text-primary underline">
          Back to jobs
        </Link>
      </div>
    );
  }
  if (isForbidden(error)) return <NoAccess />;
  if (!job) {
    return (
      <p role="alert" className="py-6">
        This job could not be loaded.{" "}
        <button type="button" onClick={() => void refetch()} className="font-medium underline">
          Try again
        </button>
      </p>
    );
  }

  const apply = safeHref(job.apply_url);
  return (
    <article aria-labelledby="job-title" className="flex flex-col gap-4">
      <header className="flex flex-col gap-1">
        <h2
          id="job-title"
          tabIndex={-1}
          ref={(heading) => {
            if (heading && focusRef?.current) {
              heading.focus();
              focusRef.current = false;
            }
          }}
          className="text-h1 font-semibold"
        >
          <bdi>{job.title}</bdi>
        </h2>
        <p>
          <CompanyLine job={job} />
        </p>
        <CompanyKindProof company={job.company} />
        <p className="flex flex-wrap items-center gap-2 text-small text-muted">
          {placeLine(job)} · {seenText(job, now)}
          {/* copies counts every open posting of the same opening, this one included. */}
          {job.requisition && job.requisition.copies > 1 && (
            <> · Posted {job.requisition.copies} times</>
          )}
          <StatusPills job={job} />
        </p>
      </header>
      <div className="flex flex-wrap items-center gap-3">
        {apply ? (
          <SafeLink href={apply}>Apply on the employer's site</SafeLink>
        ) : (
          <span className="text-muted">No apply link we can open safely.</span>
        )}
        <SaveButton job={job} />
        <PassButton job={job} />
      </div>
      <TailorSection key={job.id} jobId={job.id} />
      <WarningList flags={job.quality_flags} />
      <JobFacts job={job} />
      {job.fit ? <WhyThisJob fit={job.fit} /> : <PreferencesHint />}
      <JobRubric key={job.id} jobId={job.id} />
      <ContractFacts job={job} />
      <SameOpening job={job} now={now} />
      <WorkAuthorization facts={job.work_authorization} />
      <SponsorHistory history={job.sponsor_history} />
      <section aria-labelledby="job-description">
        <h3 id="job-description" className="mb-2 font-semibold">
          Description
        </h3>
        {/* Plain text only: React escapes it, so a posting can never add HTML or scripts. */}
        <p className="whitespace-pre-line">{job.description}</p>
      </section>
      <p className="text-small text-muted">
        Source: <SafeLink href={job.source.url}>{job.source.name}</SafeLink>
        {!job.quality && <> · Open {job.activity.days_open} days</>}
      </p>
    </article>
  );
}
