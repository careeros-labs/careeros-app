import type { JobCard as Job } from "@careeros/api-client";
import { useId, useState } from "react";
import { Link } from "react-router";

import { Card, CardFooter, type Tone } from "../../components/card";
import { rememberJob } from "../../lib/recent-jobs";
import { SafeLink, safeHref } from "../../lib/safe-link";
import { type RateFloor, floorLines } from "./deal-sheet";
import { FIT_LABELS, honestyLine, payLine, seenText, shownFit } from "./format";
import { FromMailLine } from "./from-mail";
import {
  CompanyLine,
  PreferencesHint,
  StatusPills,
  TaxTags,
  WatchingChip,
  placeLine,
} from "./job-facts";
import { WarningChips } from "./job-warnings";
import { FactMarks } from "./jobs-table";
import { RateEstimate } from "./rate-estimate";
import { PassButton } from "./pass-button";
import { SaveButton } from "./save-button";

const TONES: Tone[] = ["mint", "rose", "butter", "peach", "lavender", "sky"];

// Decoration only: the same company always gets the same tone.
function toneOf(job: Job): Tone {
  const key = job.company?.id ?? job.id;
  let sum = 0;
  for (const char of key) sum += char.charCodeAt(0);
  return TONES[sum % TONES.length] ?? "mint";
}

function MatchRing({ score, label }: { score: number; label: string }) {
  return (
    <div className="flex shrink-0 flex-col items-center gap-0.5">
      <span className="sr-only">
        Match {score} · {label}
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
            strokeDasharray={`${score} 100`}
            strokeLinecap="round"
            className="stroke-primary"
          />
        </svg>
        <span className="absolute inset-0 grid place-items-center text-caption font-semibold">
          {score}
        </span>
      </div>
      <span aria-hidden="true" className="text-caption font-medium">
        {label}
      </span>
    </div>
  );
}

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
  return (
    <Card tone={toneOf(job)} labelledBy={titleId}>
      <div className="flex flex-1 flex-col gap-3 p-5">
        <div className="flex items-start justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2 text-small text-muted">
            <span>{placeLine(job)}</span>
            <span>{seenText(job, now)}</span>
            <StatusPills job={job} isNew={isNew} />
            <WatchingChip names={job.watching} />
          </div>
          {fit ? (
            <MatchRing score={fit.score} label={FIT_LABELS[fit.label]} />
          ) : (
            <PreferencesHint job={job} />
          )}
        </div>
        <h2 id={titleId} className="text-h2 font-semibold">
          <bdi>{job.title}</bdi>
        </h2>
        {client && (
          <p className="text-small text-muted">
            Client: <bdi>{client}</bdi>
          </p>
        )}
        <FromMailLine fromMail={job.from_mail} />
        <TaxTags terms={job.tax_terms} />
        <WarningChips flags={job.quality_flags} />
        {honestyLine(job) && <p className="text-small text-muted">{honestyLine(job)}</p>}
        <p className="font-medium">
          {payLine(job.pay)}
          <RateEstimate job={job} />
        </p>
        {floorLines(job, floors).map((line) => (
          <p key={line.name} className="-mt-2 text-small text-muted">
            {line.text}
          </p>
        ))}
        {fit && fit.reasons.length > 0 && (
          <p className="flex items-center gap-2 text-small">
            <FactMarks reasons={fit.reasons} />
            {!compact && <span className="text-muted">{whyLine(fit.reasons)}</span>}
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
      <CardFooter>
        <CompanyLine job={job} />
      </CardFooter>
    </Card>
  );
}
