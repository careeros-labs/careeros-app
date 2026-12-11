import type { JobCard as Job } from "@careeros/api-client";
import { useId, useState } from "react";
import { Link } from "react-router";

import { LogoTile } from "../../components/logo-tile";
import { rememberJob } from "../../lib/recent-jobs";
import { SafeLink, safeHref } from "../../lib/safe-link";
import { type RateFloor, floorLines } from "./deal-sheet";
import { honestyLine, isProfileGap, payLine, seenText, shownFit } from "./format";
import { FitMark } from "./fit-mark";
import { FromMailLine } from "./from-mail";
import {
  CompanyLine,
  ContractToHireChip,
  PreferencesHint,
  StatusPills,
  TaxTags,
  WatchingChip,
  placeLine,
} from "./job-facts";
import { WarningChips, WarningWhy } from "./job-warnings";
import { FactMarks } from "./jobs-table";
import { RateEstimate } from "./rate-estimate";
import { PassButton } from "./pass-button";
import { SaveButton } from "./save-button";

const BAD_NEWS_FIRST = { miss: 0, check: 1, match: 2 } as const;

// The marks already show every fact; the words stay short on a phone card, but a miss is
// never the part hidden in "and N more".
function whyLine(reasons: { status: keyof typeof BAD_NEWS_FIRST; text: string }[]): string {
  const texts = [...reasons]
    .sort((a, b) => BAD_NEWS_FIRST[a.status] - BAD_NEWS_FIRST[b.status])
    .map((r) => r.text);
  const rest = texts.length - 2;
  return [...texts.slice(0, 2), ...(rest > 0 ? [`and ${rest} more`] : [])].join(" · ");
}

type JobCardProps = {
  job: Job;
  detailsHref: string;
  isNew?: boolean;
  /** The user's rate floors, to say how the pay compares (design v3). */
  floors?: RateFloor[];
  /** The design's Compact: no why line. */
  compact?: boolean;
};

export function JobCard({ job, detailsHref, isNew, floors = [], compact = false }: JobCardProps) {
  const titleId = useId();
  const [now] = useState(() => new Date());
  const fit = shownFit(job);
  const client = job.end_client.value;
  const company = job.company?.name ?? job.company_as_given.value;
  return (
    <article
      aria-labelledby={titleId}
      className="flex flex-col overflow-hidden rounded-card border border-line bg-surface"
    >
      <div className="flex flex-1 flex-col gap-3 p-5 md:gap-2 md:p-4">
        {/* The rate comes first: it is what a contractor looks for. */}
        <p className="flex flex-wrap items-center gap-2 pr-10 font-semibold md:pr-8">
          <span>
            {payLine(job.pay)}
            <RateEstimate job={job} />
          </span>
          <ContractToHireChip type={job.employment_type} />
        </p>
        {floorLines(job, floors).map((line) => (
          <p key={line.name} className="-mt-2 text-small text-muted">
            {line.text}
          </p>
        ))}
        <div className="flex flex-wrap items-center gap-2 text-small text-muted">
          <span>{placeLine(job)}</span>
          <span>{seenText(job, now)}</span>
          <StatusPills job={job} isNew={isNew} />
          <WatchingChip names={job.watching} />
        </div>
        <div className="flex items-start justify-between gap-3">
          <h2 id={titleId} className="flex items-center gap-2 text-h2 font-semibold">
            {company && <LogoTile name={company} />}
            <bdi>{job.title}</bdi>
          </h2>
          {/* "Set your preferences" is said once above the cards (ProfileBanner), not on each one. */}
          {fit ? (
            <FitMark fit={fit} />
          ) : (
            job.open_to_you?.state === "not_open" && <PreferencesHint job={job} />
          )}
        </div>
        <p className="text-small text-muted">
          <CompanyLine job={job} />
        </p>
        {client && (
          <p className="text-small text-muted">
            Client: <bdi>{client}</bdi>
          </p>
        )}
        <FromMailLine fromMail={job.from_mail} />
        <TaxTags terms={job.tax_terms} />
        <WarningChips flags={job.quality_flags} />
        <WarningWhy flags={job.quality_flags} />
        {honestyLine(job) && <p className="text-small text-muted">{honestyLine(job)}</p>}
        {fit && fit.reasons.length > 0 && (
          <p className="flex items-center gap-2 text-small">
            <FactMarks reasons={fit.reasons} />
            {!compact && (
              <span className="text-muted">
                {whyLine(fit.reasons.filter((r) => !isProfileGap(r)))}
              </span>
            )}
          </p>
        )}
        <div className="mt-auto flex flex-wrap items-center gap-2">
          <SaveButton job={job} />
          <Link
            to={detailsHref}
            onClick={() => rememberJob(job)}
            aria-label={`Details for ${job.title}`}
            className="inline-flex min-h-11 items-center rounded-full border border-line-strong px-4 font-medium hover:bg-soft md:min-h-9"
          >
            Details
          </Link>
          {safeHref(job.apply_url) && (
            <SafeLink href={job.apply_url}>
              Apply<span className="sr-only"> to {job.title}</span>
            </SafeLink>
          )}
          <PassButton job={job} />
        </div>
      </div>
    </article>
  );
}
