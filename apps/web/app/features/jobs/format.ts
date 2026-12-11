import type { CompanyOutKind, FitOut, JobCard, Money, PayOut } from "@careeros/api-client";

import { daysAgo } from "../../lib/days-ago";
import { locale } from "../../lib/locale";

// The backend decides the label; this only turns it into a word.
export const FIT_LABELS: Record<FitOut["label"], string> = {
  excellent: "Excellent",
  good: "Good",
  fair: "Fair",
  low: "Low",
};

/** The fit to show: none for a job that is not open to you (its capped Low score stays hidden). */
export function shownFit(job: Pick<JobCard, "fit" | "open_to_you">): FitOut | null {
  return job.open_to_you?.state === "not_open" ? null : (job.fit ?? null);
}

export function fitText(fit: Pick<FitOut, "score" | "label">): string {
  return `${fit.score} · ${FIT_LABELS[fit.label]}`;
}

/** A reason that only says the profile lacks a fact ("Add target titles…"); the Jobs page shows these once, not on every card. */
export const isProfileGap = (r: FitOut["reasons"][number]) =>
  r.status === "check" && (r.fact === "title" || r.fact === "pay") && /^(Add|Set) /.test(r.text);

const PERIOD: Record<Money["period"], string> = {
  hour: "/hr",
  day: "/day",
  week: "/wk",
  month: "/mo",
  year: "/yr",
  unknown: "",
};

// Amounts are decimal strings; Intl formats the string itself, so no float rounding happens.
function money({ amount, currency, period }: Money): string {
  try {
    if (period === "year") {
      const parts = new Intl.NumberFormat(locale(), {
        style: "currency",
        currency,
        notation: "compact",
        maximumFractionDigits: 1,
      }).formatToParts(amount as Intl.StringNumericLiteral);
      return parts.map((p) => (p.type === "compact" ? p.value.toLowerCase() : p.value)).join("");
    }
    return new Intl.NumberFormat(locale(), {
      style: "currency",
      currency,
      minimumFractionDigits: 2,
      trailingZeroDisplay: "stripIfInteger",
    }).format(amount as Intl.StringNumericLiteral);
  } catch {
    return `${amount} ${currency}`;
  }
}

/** "$58/hr": one amount with its period. */
export function moneyPer(m: Money): string {
  return `${money(m)}${PERIOD[m.period]}`;
}

/** "$70/hr", "$145k–$160k/yr", "$70/hr – $145k/yr", "From $70/hr", or "Pay not stated". Never guesses. */
export function formatPay(pay: PayOut | null): string {
  const { min, max } = pay ?? {};
  const first = min ?? max;
  if (!first) return "Pay not stated";
  const per = PERIOD[first.period];
  if (min && max && min.period !== max.period) {
    return `${money(min)}${per} – ${money(max)}${PERIOD[max.period]}`;
  }
  if (min && max) {
    return min.amount === max.amount ? `${money(min)}${per}` : `${money(min)}–${money(max)}${per}`;
  }
  return `${min ? "From" : "Up to"} ${money(first)}${per}`;
}

/** The pay and, when the posting said it, where it came from. */
export function payLine(pay: PayOut | null): string {
  return pay?.quote && (pay.min || pay.max)
    ? `${formatPay(pay)} · from the posting`
    : formatPay(pay);
}

const KIND: Record<CompanyOutKind, string | null> = {
  employer: "Employer",
  staffing_agency: "Staffing agency",
  prime_vendor: "Prime vendor",
  implementation_partner: "Implementation partner",
  consulting: "Consulting",
  unknown: null,
};

export function kindLabel(kind: CompanyOutKind): string | null {
  return KIND[kind];
}

/** "Reposted 3 times": the dated fact worth a glance, good ("Not reposted") too. "Open N days" counts
 * from the earliest copy, so it is kept only when that is older than the "Posted N days ago" line;
 * otherwise the two say the same thing and the posted line is its one home. */
export function honestyLine(
  job: Pick<JobCard, "quality" | "posted_at" | "first_seen_at" | "requisition" | "closed">,
): string {
  // A closed job is not "open N days".
  const older = earliestCopy(job) !== null && !job.closed;
  const glance = job.quality?.parts.filter(
    (p) => p.code === "reposts" || (older && p.code === "days_open"),
  );
  return (glance ?? []).map((p) => p.reason).join(" · ");
}

/** "Reposted 3 times" in the API's own words, only when the opening really came back; "Not reposted" is noise. */
export function repostsText(job: Pick<JobCard, "quality" | "requisition">): string | null {
  if (!job.requisition || job.requisition.repost_count < 1) return null;
  return job.quality?.parts.find((p) => p.code === "reposts")?.reason ?? null;
}

const BAD_NEWS_FIRST = { miss: 0, check: 1, match: 2 } as const;

/** "On-site; you asked for remote. · The title matches. · and 1 more": why the job fits or not,
 * the bad news first, short enough for a row or a phone card. */
export function whyLine(reasons: { status: keyof typeof BAD_NEWS_FIRST; text: string }[]): string {
  const texts = [...reasons]
    .sort((a, b) => BAD_NEWS_FIRST[a.status] - BAD_NEWS_FIRST[b.status])
    .map((r) => r.text);
  const rest = texts.length - 2;
  return [...texts.slice(0, 2), ...(rest > 0 ? [`and ${rest} more`] : [])].join(" · ");
}

const shortDay = new Intl.DateTimeFormat("en-US", {
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});
const dayOf = (iso: string) => new Date(iso).toISOString().slice(0, 10);

/** "first seen Nov 12 (earliest copy)" when an older copy of this opening came first, so a
 * repost never looks new; null when this posting is the first we saw. */
export function earliestCopy(
  job: Pick<JobCard, "posted_at" | "first_seen_at" | "requisition">,
): string | null {
  const earliest = job.requisition?.first_seen_at;
  if (!earliest || dayOf(earliest) >= dayOf(job.posted_at ?? job.first_seen_at)) return null;
  return `first seen ${shortDay.format(new Date(earliest))} (earliest copy)`;
}

/** "Posted 3 days ago"; "Found …" when the posting has no date and we only know when we first saw it. */
export function seenText(
  job: Pick<JobCard, "posted_at" | "first_seen_at" | "via" | "unchecked_since">,
  now: Date,
): string {
  const when = daysAgo(job.posted_at ?? job.first_seen_at, now);
  // A board whose terms ask to be named as the source (Remote OK) is named next to the date.
  const via = job.via ? ` · via ${job.via}` : "";
  // A paused board is never read again: say when the job was last seen open, never "Closed".
  const paused = job.unchecked_since
    ? ` · Not checked since ${shortDay.format(new Date(job.unchecked_since))}: its board is paused`
    : "";
  return `${job.posted_at ? "Posted" : "Found"} ${when}${via}${paused}`;
}
