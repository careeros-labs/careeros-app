import type { JobCard } from "@careeros/api-client";
import { useState } from "react";
import { Link } from "react-router";

import { rememberJob } from "../../lib/recent-jobs";

import { fitText, honestyLine, payLine, seenText, shownFit } from "./format";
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

export function JobRow({ job, href, selected, onPick, isNew }: JobRowProps) {
  const [now] = useState(() => new Date());
  const fit = shownFit(job);
  return (
    <Link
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
        {fit && <span className="shrink-0 text-small font-medium">{fitText(fit)}</span>}
        {job.open_to_you?.state === "not_open" && (
          <span className="shrink-0 text-small font-medium">Not open to you</span>
        )}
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
