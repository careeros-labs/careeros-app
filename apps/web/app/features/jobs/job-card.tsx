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

export function matchLabel(score: number): string {
  if (score >= 85) return "Excellent";
  if (score >= 70) return "Good";
  if (score >= 55) return "Fair";
  return "Low";
}

// Pay is never hidden: an unknown rate says so, and a known one says where it came from.
function payLine({ pay, workType }: PreviewJob): string {
  if (!pay) return "Pay not stated";
  const terms = workType ? ` ${workType}` : "";
  return `${dollars.format(pay.perHour)}/hr${terms} · from ${pay.source}`;
}

function MatchRing({ percent }: { percent: number }) {
  const label = matchLabel(percent);
  return (
    <div className="flex shrink-0 flex-col items-center gap-0.5">
      <span className="sr-only">
        Match {percent} · {label}
      </span>
      <div aria-hidden="true" className="relative size-12">
        <svg viewBox="0 0 36 36" className="size-full -rotate-90">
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
        <span className="absolute inset-0 grid place-items-center text-caption font-semibold">
          {percent}
        </span>
      </div>
      <span aria-hidden="true" className="text-caption font-medium">
        {label}
      </span>
    </div>
  );
}

// The buttons are disabled until the jobs API exists; the page says it is a preview.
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
        <p className="font-medium">{payLine(job)}</p>
        <div className="mt-auto flex gap-2">
          <SecondaryButton disabled aria-label={`Save ${job.title}`}>
            Save
          </SecondaryButton>
          <SecondaryButton disabled aria-label={`Details for ${job.title}`}>
            Details
          </SecondaryButton>
        </div>
      </div>
      <CardFooter>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p>
            <span className="block font-medium">{job.company}</span>
            <span className="text-caption text-muted">{job.companyType}</span>
          </p>
          <div className="flex gap-2">
            <SecondaryButton disabled aria-label={`Pass on ${job.title}`}>
              Pass
            </SecondaryButton>
            <PrimaryButton disabled aria-label={`Apply to ${job.title}`}>
              Apply
            </PrimaryButton>
          </div>
        </div>
      </CardFooter>
    </Card>
  );
}
