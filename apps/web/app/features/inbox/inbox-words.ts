import type { MailMessageOutCategory } from "@careeros/api-client";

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
