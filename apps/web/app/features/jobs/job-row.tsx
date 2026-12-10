import { type JobCard, getGetJobQueryOptions } from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";

import { rememberJob } from "../../lib/recent-jobs";

import { fitText, honestyLine, payLine, seenText } from "./format";
import { FromMailLine } from "./from-mail";
import { RateEstimate } from "./rate-estimate";
import { CompanyLine, StatusPills, TaxTags, WatchingChip, placeLine } from "./job-facts";
import { WarningChips } from "./job-warnings";

type JobRowProps = {
  job: JobCard;
  href: string;
  selected: boolean;
  onPick: () => void;
  isNew?: boolean;
};

// Research/09 A5: rest 80 ms, focus or touch loads the job ahead, so opening it feels instant.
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
  return {
    onPointerEnter: () => {
      clearTimeout(timer.current);
      timer.current = setTimeout(load, REST_MS);
    },
    onPointerLeave: () => clearTimeout(timer.current),
    onFocus: load,
    onTouchStart: load,
  };
}

/** The score column: an application's state, the match as an estimate, or what is missing. */
function Score({ job }: { job: JobCard }) {
  const stage = job.my_application?.stage;
  if (stage && stage !== "saved") {
    const word =
      stage === "rejected" ? "Not selected" : stage === "withdrawn" ? "Withdrawn" : "Applied";
    return <span className="shrink-0 text-small font-medium">— {word}</span>;
  }
  if (job.fit) {
    return (
      <span className="shrink-0 text-right text-small font-medium">
        {fitText(job.fit)}
        <span className="block font-normal text-muted">match, estimate</span>
      </span>
    );
  }
  return <span className="shrink-0 text-small text-muted">Add skills to see your match</span>;
}

export function JobRow({ job, href, selected, onPick, isNew }: JobRowProps) {
  const [now] = useState(() => new Date());
  const prefetch = usePrefetchJob(job.id);
  return (
    <Link
      {...prefetch}
      to={href}
      onClick={() => {
        rememberJob(job);
        onPick();
      }}
      aria-current={selected ? "true" : undefined}
      className={`flex flex-col gap-1 rounded-2xl border p-4 ${
        selected ? "border-primary bg-primary-soft" : "border-line bg-surface hover:bg-soft"
      }`}
    >
      <span className="flex items-start justify-between gap-3">
        <bdi className="font-semibold">{job.title}</bdi>
        <Score job={job} />
      </span>
      <span className="flex flex-wrap items-center gap-2 text-small text-muted">
        <CompanyLine job={job} />
        <TaxTags terms={job.tax_terms} />
      </span>
      <span className="text-small">
        {[payLine(job.pay), placeLine(job)].filter(Boolean).join(" · ")}
        <RateEstimate job={job} />
      </span>
      <span className="flex flex-wrap items-center gap-2 text-small text-muted">
        {seenText(job, now)}
        <StatusPills job={job} isNew={isNew} />
        <WatchingChip names={job.watching} />
      </span>
      {honestyLine(job) && <span className="text-small text-muted">{honestyLine(job)}</span>}
      <FromMailLine fromMail={job.from_mail} />
      <WarningChips flags={job.quality_flags} />
    </Link>
  );
}
