import type { MailMessageOut, MailMessageOutCategory } from "@careeros/api-client";

import { TAX_TERM_LABELS, type TaxTerm } from "../../lib/job-labels";
import { formatPay } from "../jobs/format";

// The mail categories in plain words, in the order the filter shows them.
export const CATEGORY_LABELS: Record<MailMessageOutCategory, string> = {
  interview: "Interview",
  assessment: "Test or assignment",
  offer: "Offer",
  rejection: "Not selected",
  info_request: "Asks for papers",
  recruiter_outreach: "Recruiter or vendor",
  confirmation: "Application received",
  follow_up: "Follow-up",
  otp: "Sign-in code",
  unknown: "Other",
};

export function isCategory(value: string | null): value is MailMessageOutCategory {
  return value !== null && Object.hasOwn(CATEGORY_LABELS, value);
}

export const CATEGORIES = Object.keys(CATEGORY_LABELS).filter(isCategory);

export function documentWarning(item: string): string {
  return `Mentions your ${item} — answer this one yourself; CareerOS will never draft a reply.`;
}

const when = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

export function shownTime(iso: string): string {
  return when.format(new Date(iso));
}

// F3.1's calm groups on "All": what the person acts on first, then the rest.
export type MailGroup = "vendor" | "recruiter" | "news" | "other";
export const GROUPS: [MailGroup, string][] = [
  ["vendor", "Vendor requirements"],
  ["recruiter", "Recruiter replies"],
  ["news", "Application news"],
  ["other", "Other job mail"],
];
const NEWS = new Set<MailMessageOutCategory>([
  "confirmation",
  "interview",
  "assessment",
  "offer",
  "rejection",
  "info_request",
]);

export function isGroup(value: string | null): value is MailGroup {
  return GROUPS.some(([group]) => group === value);
}

// The C2C / W2 chips inside Vendor requirements: a mail counts when the vendor reader found any of the terms.
export const TERM_FILTERS: [string, string, Set<TaxTerm>][] = [
  ["c2c", "C2C", new Set<TaxTerm>(["c2c", "corp_to_corp_ok"])],
  ["w2", "W2", new Set<TaxTerm>(["w2", "w2_only"])],
];

export function hasTerms(mail: Pick<MailMessageOut, "understood">, wanted: Set<TaxTerm>): boolean {
  return (mail.understood?.tax_terms.value ?? []).some((term) => wanted.has(term));
}

export function groupOf(mail: Pick<MailMessageOut, "kind" | "category">): MailGroup {
  if (mail.kind === "vendor_requirement") return "vendor";
  if (mail.category === "recruiter_outreach" || mail.category === "follow_up") return "recruiter";
  return NEWS.has(mail.category) ? "news" : "other";
}

const UNDERSTOOD: Record<MailMessageOutCategory, string> = {
  interview: "interview news",
  assessment: "a test or assignment",
  offer: "an offer",
  rejection: "a “not selected” answer",
  info_request: "a request for papers",
  recruiter_outreach: "a recruiter or vendor writing to you",
  confirmation: "an application received",
  follow_up: "a follow-up",
  otp: "a sign-in code",
  unknown: "job mail CareerOS could not sort",
};

/** "Understood: a C2C requirement, $70–75/hr, for Example Bank" or "Understood: interview news
 * about Platform Engineer at Example Bank": from the rules' sorting, the vendor reader's facts and
 * the linked application only; never the mail's words as an instruction. */
export function understood(
  mail: Pick<MailMessageOut, "kind" | "category" | "application" | "understood">,
): string {
  const facts = mail.understood;
  if (mail.kind === "vendor_requirement" && facts) {
    const terms = (facts.tax_terms.value ?? []).map((t) => TAX_TERM_LABELS[t]).join(" or ");
    const pay = facts.pay?.min || facts.pay?.max ? formatPay(facts.pay) : null;
    const client = facts.end_client?.value ? `for ${facts.end_client.value}` : null;
    const parts = [`a ${terms || "vendor"} requirement`, pay, client].filter(Boolean);
    return `Understood: ${parts.join(", ")}`;
  }
  const what =
    mail.kind === "vendor_requirement"
      ? "a vendor requirement"
      : mail.kind === "job_alert"
        ? "a job alert"
        : UNDERSTOOD[mail.category];
  const job = mail.application?.job;
  const about = job
    ? ` about ${job.title}${job.company_name ? ` at ${job.company_name}` : ""}`
    : "";
  return `Understood: ${what}${about}`;
}

/** The requirement's words each understood fact was read from (this mail or an earlier copy), each once. */
export function readFrom(mail: Pick<MailMessageOut, "understood">): string[] {
  const facts = mail.understood;
  if (!facts) return [];
  const quotes = [facts.tax_terms.quote, facts.pay?.quote, facts.end_client?.quote];
  return [...new Set(quotes.filter((q): q is string => Boolean(q)))];
}

/** Two letters for the round avatar, from the address's name part ("priya.k@x" -> "PK", "lee@x" -> "LE"). */
export function initials(address: string): string {
  const name = address.split("@")[0] ?? "";
  const words = name.split(/[^\p{L}\p{N}]+/u).filter(Boolean);
  const letters =
    words.length > 1 ? `${words[0]![0]}${words[1]![0]}` : (words[0] ?? "?").slice(0, 2);
  return letters.toUpperCase();
}

const NEEDS_YOU = new Set<MailMessageOutCategory>([
  "interview",
  "assessment",
  "offer",
  "info_request",
]);

/** Mail that waits for a decision: an open suggestion, a warning, or news a person must answer. */
export function needsYou(
  mail: Pick<MailMessageOut, "category" | "suggestions" | "document_mention" | "sender_warnings">,
): boolean {
  return (
    mail.suggestions.length > 0 ||
    mail.document_mention !== null ||
    mail.sender_warnings.length > 0 ||
    NEEDS_YOU.has(mail.category)
  );
}

/** Short chips for a row: what the vendor reader found (terms, pay) or else the kind of mail. */
export function chipsOf(mail: Pick<MailMessageOut, "kind" | "category" | "understood">): string[] {
  const facts = mail.understood;
  if (mail.kind === "vendor_requirement" && facts) {
    const terms = (facts.tax_terms.value ?? []).map((t) => TAX_TERM_LABELS[t]).join(" or ");
    const pay = facts.pay?.min || facts.pay?.max ? formatPay(facts.pay) : null;
    const chips = [terms, pay].filter((c): c is string => Boolean(c));
    if (chips.length > 0) return chips;
  }
  return [CATEGORY_LABELS[mail.category]];
}

/** "8:10 AM" today, "Yesterday", a weekday within the week, else the date. */
export function shortWhen(iso: string, now: Date = new Date()): string {
  const then = new Date(iso);
  const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((day(now) - day(then)) / 86_400_000);
  if (days <= 0) return new Intl.DateTimeFormat(undefined, { timeStyle: "short" }).format(then);
  if (days === 1) return "Yesterday";
  if (days < 7) return new Intl.DateTimeFormat(undefined, { weekday: "short" }).format(then);
  return new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" }).format(then);
}

/** The next mail to show after `id` leaves the list (the one below it, else the one above), or null. */
export function afterRemoving(ids: string[], id: string): string | null {
  const at = ids.indexOf(id);
  return ids[at + 1] ?? ids[at - 1] ?? null;
}

// Where the person's own words end: a quoted older mail, a forwarded header, or a sign-off line on its own
// ("Thanks," but not "Thanks for the rate, it works").
const TAIL =
  /^(On .+ wrote:|>|-- ?$|From: |Sent from my |(Thanks|Thank you|Regards|Best|Best regards|Kind regards|Warm regards|Sincerely|Cheers)[,!.]?$)/i;

/** The mail's own paragraphs, and the rest (quoted mail, signature) to show only on request. */
export function mailParts(body: string): { main: string[]; rest: string | null } {
  const lines = body.replace(/\r\n?/g, "\n").split("\n");
  const cut = lines.findIndex((line) => TAIL.test(line.trimStart()));
  const own = cut > 0 ? lines.slice(0, cut) : lines;
  const main = own
    .join("\n")
    .split(/\n\s*\n/)
    .map((p) => p.trim())
    .filter(Boolean);
  const rest = cut > 0 ? lines.slice(cut).join("\n").trim() : null;
  return { main, rest: rest || null };
}
