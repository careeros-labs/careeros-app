import type { JobDetail } from "@careeros/api-client";
import { Link } from "react-router";

import { Term } from "../../components/term";
import { TruthTag } from "../../components/truth-tag";
import { TAX_TERM_LABELS } from "../../lib/job-labels";
import { FIT_LABELS, earliestCopy, formatPay, shownFit } from "./format";

/** "checked 3h ago": when a read last saw the posting open. */
export function checkedAgo(iso: string, now: Date): string {
  const hours = Math.floor((now.getTime() - Date.parse(iso)) / 3_600_000);
  if (hours < 1) return "checked just now";
  if (hours < 24) return `checked ${hours}h ago`;
  const days = Math.floor(hours / 24);
  return `checked ${days} ${days === 1 ? "day" : "days"} ago`;
}

function Item({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <dt className="text-small text-muted">{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

/** Tax terms, rate with where it came from, and the match as an estimate (F3.1). */
export function Glance({ job }: { job: JobDetail }) {
  const terms = job.tax_terms.value;
  const paid = job.pay?.min || job.pay?.max;
  const fit = shownFit(job);
  return (
    <section aria-label="At a glance" className="rounded-card border border-line p-4">
      <dl className="grid gap-3 sm:grid-cols-3">
        <Item label="Tax terms">
          {terms?.length ? terms.map((t) => TAX_TERM_LABELS[t]).join(", ") : "Not stated"}
        </Item>
        <Item label="Rate">
          {paid ? (
            <>
              {formatPay(job.pay)}{" "}
              <TruthTag kind="fact" source={job.pay?.quote ? undefined : "from the job board"} />
            </>
          ) : (
            <>
              Rate not stated <TruthTag kind="unknown" />
            </>
          )}
        </Item>
        <Item label="Match">
          {fit ? (
            <>
              {`${fit.score} · ${FIT_LABELS[fit.label]}`}
              <span className="block text-small text-muted">
                estimate · <Term word="fit score">how it is worked out</Term>
              </span>
            </>
          ) : job.open_to_you?.state === "not_open" ? (
            // The posting's words are in the line below the title; here only the short answer.
            "Not open to you"
          ) : (
            // A match needs saved job preferences; skills alone never produce one. Said once, as the link.
            <Link to="/me" className="font-medium text-primary underline">
              Set your preferences to see how well jobs fit
            </Link>
          )}
        </Item>
      </dl>
    </section>
  );
}

// Shown with the posting's own words in "Before you apply", so not repeated here.
const WARNING_PARTS = new Set(["always_open", "scam_signs", "check_signs"]);

/** "Open 41 days · Reposted 3 times · No pay given · open, checked 3h ago": the job's plain
 * dated facts, good and bad (CO-ING-08); the quality number is for ranking, never shown. */
export function Honesty({ job, now }: { job: JobDetail; now: Date }) {
  // "Open N days" counts from the earliest copy: said here only when that is older than the
  // "Posted N days ago" line above, and never for a closed job (one freshness truth).
  const hidden =
    job.closed || earliestCopy(job) === null
      ? new Set([...WARNING_PARTS, "days_open"])
      : WARNING_PARTS;
  const parts = [
    job.closed && "Closed",
    ...(job.quality?.parts ?? []).filter((p) => !hidden.has(p.code)).map((p) => p.reason),
    job.last_checked_at && `open, ${checkedAgo(job.last_checked_at, now)}`,
  ].filter(Boolean);
  if (parts.length === 0) return null;
  return (
    <section aria-label="Job honesty" className="text-small text-muted">
      {parts.join(" · ")}
    </section>
  );
}

/** What the posting does not say, so the person knows what to ask. */
export function StillUnknown({ job }: { job: JobDetail }) {
  const missing = [
    !(job.pay?.min || job.pay?.max) && "Pay",
    !job.tax_terms.value?.length && "Tax terms",
    !job.employment_type.value?.length && "Job type",
    !job.workplace && "Workplace",
    !job.level.value && "Level",
    !job.end_client.value && "End client",
  ].filter((m): m is string => Boolean(m));
  if (missing.length === 0) return null;
  return (
    <section aria-labelledby="still-unknown" className="flex flex-col gap-1">
      <h3 id="still-unknown" className="font-semibold">
        Still unknown
      </h3>
      <ul aria-label="Still unknown" className="list-disc pl-5">
        {missing.map((m) => (
          <li key={m}>{m}</li>
        ))}
      </ul>
    </section>
  );
}
