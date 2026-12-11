import { ApiError, type JobDetail as Job, useGetJob } from "@careeros/api-client";
import { Fragment, type RefObject, useState } from "react";
import { Link } from "react-router";

import { ComparePay, payToCompare } from "../../lib/compare-pay";
import { Term } from "../../components/term";
import type { GlossaryWord } from "../../lib/glossary";
import { SafeLink, safeHref } from "../../lib/safe-link";
import { EMPLOYMENT_LABELS, TAX_TERM_LABELS, type TaxTerm } from "../../lib/job-labels";
import { NoAccess, isForbidden } from "../../lib/no-access";
import { earliestCopy, formatPay, repostsText, seenText, shownFit } from "./format";
import {
  CompanyKindProof,
  CompanyLine,
  FactItem,
  EligibilityRule,
  PreferencesHint,
  StatusPills,
  WhyThisJob,
  placeLine,
} from "./job-facts";
import { ApplyAtSource } from "./apply-at-source";
import { JobRubric } from "./job-rubric";
import { WarningList } from "./job-warnings";
import { SkillCoverage } from "./skill-coverage";
import { KnowYourRights } from "./know-your-rights";
import { LikelyFirstCopy } from "./likely-first-copy";
import { HowWeEstimate, RateEstimate } from "./rate-estimate";
import { PassButton } from "./pass-button";
import { PostingNotices } from "./posting-notices";
import { SameOpening } from "./same-opening";
import { SaveButton } from "./save-button";
import { Skeleton } from "./skeleton";
import { TailorSection } from "./tailor-section";
import { Glance, Honesty, StillUnknown } from "./job-glance";
import { TrustScore } from "./trust-score";
import { SponsorHistory } from "./sponsor-history";
import { WorkAuthorization } from "./work-authorization";

const TAX_TERM_WORDS: Record<TaxTerm, GlossaryWord> = {
  c2c: "C2C",
  w2: "W2",
  "1099": "1099",
  w2_only: "W2",
  no_c2c: "C2C",
  corp_to_corp_ok: "C2C",
};

export function ContractFacts({ job }: { job: Job }) {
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
          value={
            tax?.length
              ? tax.map((t, i) => (
                  <Fragment key={t}>
                    {i > 0 && ", "}
                    <Term word={TAX_TERM_WORDS[t]}>{TAX_TERM_LABELS[t]}</Term>
                  </Fragment>
                ))
              : null
          }
          quote={job.tax_terms.quote}
        />
        <FactItem label="Pay" value={pay} quote={job.pay?.quote} />
        <FactItem
          label={<Term word="end client">End client</Term>}
          value={job.end_client.value ? <bdi>{job.end_client.value}</bdi> : null}
          quote={job.end_client.quote}
        />
      </dl>
      {!pay && <KnowYourRights />}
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
  const fit = shownFit(job);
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
          {earliestCopy(job) && <> · {earliestCopy(job)}</>}
          {/* copies counts every open posting of the same opening, this one included. */}
          {job.requisition && job.requisition.copies > 1 && (
            <> · {job.requisition.copies} copies open</>
          )}
          {/* "Reposted 3 times" lives here with the other dated facts, once; never "Not reposted". */}
          {repostsText(job) && <> · {repostsText(job)}</>}
          <StatusPills job={job} />
        </p>
      </header>
      <div className="flex flex-wrap items-center gap-3">
        {job.closed ? (
          <span className="font-medium">This job is closed.</span>
        ) : apply ? (
          <SafeLink href={apply}>Apply on the employer's site</SafeLink>
        ) : (
          <span className="text-muted">No apply link we can open safely.</span>
        )}
        {job.my_application && job.my_application.stage !== "saved" ? (
          <span>
            You already have an application for this job.{" "}
            <Link to="/applications" className="font-medium text-primary underline">
              Open in Applications
            </Link>
          </span>
        ) : (
          <>
            <SaveButton job={job} />
            <PassButton job={job} />
          </>
        )}
      </div>
      <Glance job={job} />
      <Honesty job={job} now={now} />
      <ApplyAtSource source={job.apply_at_source} />
      <PostingNotices notices={job.posting_notices} />
      {!job.closed && <TailorSection key={job.id} jobId={job.id} />}
      <WarningList flags={job.quality_flags} />
      <TrustScore jobId={job.id} />
      {fit ? (
        <WhyThisJob fit={fit} />
      ) : (
        job.open_to_you?.state === "not_open" && <PreferencesHint job={job} />
      )}
      <EligibilityRule job={job} />
      <SkillCoverage job={job} />
      <JobRubric key={job.id} jobId={job.id} />
      <ContractFacts job={job} />
      <SameOpening job={job} now={now} />
      {(job.same_opening?.length || (job.from_mail?.vendors ?? 0) >= 2) && (
        <LikelyFirstCopy jobId={job.id} />
      )}
      <WorkAuthorization facts={job.work_authorization} />
      <StillUnknown job={job} />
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
      </p>
    </article>
  );
}
