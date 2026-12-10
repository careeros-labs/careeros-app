import type { MailMessageOut, MailMessageOutCategory } from "@careeros/api-client";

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

/** "Understood: interview news about Platform Engineer at Example Bank", from the rules' own
 * sorting and the linked application only; never from words in the mail. */
export function understood(
  mail: Pick<MailMessageOut, "kind" | "category" | "application">,
): string {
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
