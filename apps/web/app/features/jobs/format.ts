import type {
  CompanyOutKind,
  EmploymentFact,
  FitOut,
  JobCard,
  Money,
  PayOut,
  TaxTermsFact,
} from "@careeros/api-client";

export type TaxTerm = NonNullable<TaxTermsFact["value"]>[number];
export type EmploymentType = NonNullable<EmploymentFact["value"]>[number];
export type Workplace = NonNullable<JobCard["workplace"]>;

// Record<...> makes the compiler fail when the API adds a value we have no words for.
export const TAX_TERM_LABELS: Record<TaxTerm, string> = {
  c2c: "C2C",
  w2: "W2",
  "1099": "1099",
  w2_only: "W2 only",
  no_c2c: "No C2C",
  corp_to_corp_ok: "C2C ok",
};

export const WORKPLACE_LABELS: Record<Workplace, string> = {
  remote: "Remote",
  hybrid: "Hybrid",
  onsite: "On-site",
};

export const EMPLOYMENT_LABELS: Record<EmploymentType, string> = {
  contract: "Contract",
  contract_to_hire: "Contract-to-hire",
  full_time: "Full-time",
  part_time: "Part-time",
  temporary: "Temporary",
  internship: "Internship",
};

// The backend decides the label; this only turns it into a word.
export const FIT_LABELS: Record<FitOut["label"], string> = {
  excellent: "Excellent",
  good: "Good",
  fair: "Fair",
  low: "Low",
};

export function fitText(fit: Pick<FitOut, "score" | "label">): string {
  return `${fit.score} · ${FIT_LABELS[fit.label]}`;
}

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
      const parts = new Intl.NumberFormat("en-US", {
        style: "currency",
        currency,
        notation: "compact",
        maximumFractionDigits: 1,
      }).formatToParts(amount as Intl.StringNumericLiteral);
      return parts.map((p) => (p.type === "compact" ? p.value.toLowerCase() : p.value)).join("");
    }
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency,
      minimumFractionDigits: 2,
      trailingZeroDisplay: "stripIfInteger",
    }).format(amount as Intl.StringNumericLiteral);
  } catch {
    return `${amount} ${currency}`;
  }
}

/** "$70/hr", "$145k–$160k/yr", "From $70/hr", or "Pay not stated". Never guesses. */
export function formatPay(pay: PayOut | null): string {
  const { min, max } = pay ?? {};
  const first = min ?? max;
  if (!first) return "Pay not stated";
  const per = PERIOD[first.period];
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
  employer: "Direct employer",
  staffing_agency: "Staffing agency",
  prime_vendor: "Prime vendor",
  implementation_partner: "Implementation partner",
  consulting: "Consulting",
  unknown: null,
};

export function kindLabel(kind: CompanyOutKind): string | null {
  return KIND[kind];
}

const relative = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
const DAY_MS = 86_400_000;

/** "Posted 3 days ago"; "Found …" when the posting has no date and we only know when we first saw it. */
export function seenText(job: Pick<JobCard, "posted_at" | "first_seen_at">, now: Date): string {
  const when = job.posted_at ?? job.first_seen_at;
  const days = Math.max(0, Math.floor((now.getTime() - new Date(when).getTime()) / DAY_MS));
  return `${job.posted_at ? "Posted" : "Found"} ${relative.format(-days, "day")}`;
}
