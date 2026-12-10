import type { MailMessageOut, MailMessageOutCategory } from "@careeros/api-client";

import { TAX_TERM_LABELS } from "../../lib/job-labels";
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
