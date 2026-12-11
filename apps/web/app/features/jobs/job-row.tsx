import { type JobCard, getGetJobQueryOptions } from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Link } from "react-router";

import { rememberJob } from "../../lib/recent-jobs";
import { STAGE_LABELS } from "../../lib/stages";

import { fitText, honestyLine, payLine, seenText, shownFit } from "./format";
import { FromMailLine } from "./from-mail";
import { RateEstimate } from "./rate-estimate";
import {
  CompanyLine,
  ContractToHireChip,
  StatusPills,
  TaxTags,
  WatchingChip,
  placeLine,
} from "./job-facts";
import { WarningChips } from "./job-warnings";

type JobRowProps = {
  job: JobCard;
  href: string;
  selected: boolean;
  onPick: () => void;
  isNew?: boolean;
  /** Buttons such as Pass and Compare; they sit inside the card, below the link. */
  actions?: ReactNode;
};

// Research/09 A5: resting 80 ms on a row (pointer, focus or touch) loads the job ahead.
const REST_MS = 80;
const FRESH_MS = 30_000;

function usePrefetchJob(jobId: string) {
  const queryClient = useQueryClient();
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  const load = () => {
    // A person who asked the browser to save data gets no extra downloads.
    if ((navigator as { connection?: { saveData?: boolean } }).connection?.saveData) return;
    void queryClient.prefetchQuery({ ...getGetJobQueryOptions(jobId), staleTime: FRESH_MS });
  };
  function rest() {
    clearTimeout(timer.current);
    timer.current = setTimeout(load, REST_MS);
  }
  return {
    onPointerEnter: rest,
    onPointerLeave: () => clearTimeout(timer.current),
    // Focus and touch wait too: holding J/K or starting a scroll passes over many rows.
    onFocus: rest,
    onBlur: () => clearTimeout(timer.current),
    onTouchStart: rest,
  };
}

/** The score column: an application's state, the match as an estimate, or what is missing. */
function Score({ job }: { job: JobCard }) {
  const stage = job.my_application?.stage;
  if (stage && stage !== "saved") {
    return <span className="shrink-0 text-small font-medium">— {STAGE_LABELS[stage]}</span>;
  }
  // One rule for every fit display: no score for a job that is not open to you.
  const fit = shownFit(job);
  if (fit) {
    return (
      <span className="shrink-0 text-right text-small font-medium">
        {fitText(fit)}
        <span className="block font-normal text-muted">match, estimate</span>
      </span>
    );
  }
  if (job.open_to_you?.state === "not_open") {
    // Plain words: the row is a link, so the hint's own link cannot sit in it.
    return <span className="shrink-0 text-small font-medium">Not open to you</span>;
  }
  // No match yet: the page says "Set your preferences" once above the list, not on every row.
  return null;
}

export function JobRow({ job, href, selected, onPick, isNew, actions }: JobRowProps) {
  const [now] = useState(() => new Date());
  const prefetch = usePrefetchJob(job.id);
  return (
    <div
      data-job-card
      className={`rounded-2xl border md:rounded-xl ${
        selected ? "border-primary bg-primary-soft" : "border-line bg-surface hover:bg-soft"
      }`}
    >
      <Link
        {...prefetch}
        to={href}
        onClick={() => {
          rememberJob(job);
          onPick();
        }}
        aria-current={selected ? "true" : undefined}
        // The score has its own column, so a long title never wraps around it.
        className="grid grid-cols-[1fr_auto] gap-x-3 rounded-2xl p-4 md:rounded-xl md:px-3 md:py-2"
      >
        <span className="flex min-w-0 flex-col gap-1 md:gap-0.5">
          <span className="flex flex-wrap items-center gap-2 text-small font-semibold">
            <span>
              {payLine(job.pay)}
              <RateEstimate job={job} />
            </span>
            <ContractToHireChip type={job.employment_type} />
          </span>
          <bdi className="font-semibold">{job.title}</bdi>
          <span className="flex flex-wrap items-center gap-2 text-small text-muted">
            <CompanyLine job={job} />
            <TaxTags terms={job.tax_terms} />
          </span>
          <span className="text-small">{placeLine(job)}</span>
          <span className="flex flex-wrap items-center gap-2 text-small text-muted">
            {seenText(job, now)}
            <StatusPills job={job} isNew={isNew} />
            <WatchingChip names={job.watching} />
          </span>
          {honestyLine(job) && <span className="text-small text-muted">{honestyLine(job)}</span>}
          <FromMailLine fromMail={job.from_mail} />
          <WarningChips flags={job.quality_flags} />
        </span>
        <span className="max-w-32">
          <Score job={job} />
        </span>
      </Link>
      {actions && (
        <div className="flex flex-wrap items-center gap-2 px-4 pb-3 md:px-3 md:pb-2">{actions}</div>
      )}
    </div>
  );
}
