import { useId } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { Card, CardFooter } from "../../components/card";
import type { PreviewJob } from "./preview-jobs";

const daysAgo = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
const dollars = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});
const tagShape = "rounded-full px-2.5 py-0.5 text-caption font-medium";
const tag = `${tagShape} bg-surface text-ink`;

function MatchRing({ percent }: { percent: number }) {
  return (
    <div className="relative size-12 shrink-0">
      <svg viewBox="0 0 36 36" aria-hidden="true" className="size-full -rotate-90">
        <circle
          cx="18"
          cy="18"
          r="15"
          pathLength="100"
          fill="none"
          strokeWidth="3"
          className="stroke-surface"
        />
        <circle
          cx="18"
          cy="18"
          r="15"
          pathLength="100"
          fill="none"
          strokeWidth="3"
          strokeDasharray={`${percent} 100`}
          strokeLinecap="round"
          className="stroke-primary"
        />
      </svg>
      <span
        aria-hidden="true"
        className="absolute inset-0 grid place-items-center text-caption font-semibold"
      >
        {percent}%
      </span>
    </div>
  );
}

// shortcut: the buttons do nothing yet; they get actions when the jobs API exists.
export function JobCard({ job }: { job: PreviewJob }) {
  const titleId = useId();
  return (
    <Card tone={job.tone} labelledBy={titleId}>
      <div className="flex flex-1 flex-col gap-3 p-5">
        <div className="flex items-start justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2 text-small text-muted">
            <span>{job.city}</span>
            {job.remote && <span className={tag}>Remote</span>}
            <span>{daysAgo.format(-job.postedDaysAgo, "day")}</span>
          </div>
          <MatchRing percent={job.match} />
        </div>
        <h2 id={titleId} className="text-h2 font-semibold">
          {job.title}
        </h2>
        <ul aria-label="Skills and contract type" className="flex flex-wrap gap-1.5">
          {job.workType && (
            <li className={`${tagShape} bg-primary text-primary-ink`}>{job.workType}</li>
          )}
          {job.skills.map((skill) => (
            <li key={skill} className={tag}>
              {skill}
            </li>
          ))}
        </ul>
        {job.ratePerHour !== undefined && (
          <p className="font-medium">{dollars.format(job.ratePerHour)} /hr</p>
        )}
        <div className="mt-auto flex gap-2">
          <SecondaryButton aria-label={`Save ${job.title}`}>Save</SecondaryButton>
          <SecondaryButton aria-label={`Details for ${job.title}`}>Details</SecondaryButton>
        </div>
      </div>
      <CardFooter>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p>
            <span className="block font-medium">{job.company}</span>
            <span className="text-caption text-muted">{job.companyType}</span>
          </p>
          <div className="flex gap-2">
            <SecondaryButton aria-label={`Pass on ${job.title}`}>Pass</SecondaryButton>
            <PrimaryButton aria-label={`Apply to ${job.title}`}>Apply</PrimaryButton>
          </div>
        </div>
      </CardFooter>
    </Card>
  );
}
