import { type PersonIn, PersonInRole, type PersonOut } from "@careeros/api-client";

import { safeHref } from "../../lib/safe-link";

/** What the boxes hold; tags are chips, the rest is text. */
export type PersonFields = {
  name: string;
  role: string;
  company: string;
  title: string;
  email: string;
  phone: string;
  linkedin_url: string;
  last_contacted_on: string;
  notes: string;
  tags: string[];
};
export type PersonErrors = Partial<Record<keyof PersonFields, string>>;

export const ROLE_LABELS: Record<PersonInRole, string> = {
  recruiter: "Recruiter",
  vendor_rep: "Vendor rep",
  hiring_manager: "Hiring manager",
  referral: "Referral",
  interviewer: "Interviewer",
  other: "Other",
};

export const BLANK_PERSON: PersonFields = {
  name: "",
  role: "",
  company: "",
  title: "",
  email: "",
  phone: "",
  linkedin_url: "",
  last_contacted_on: "",
  notes: "",
  tags: [],
};

export function fieldsOf(person: PersonOut): PersonFields {
  return {
    name: person.name,
    role: person.role,
    company: person.company ?? "",
    title: person.title ?? "",
    email: person.email ?? "",
    phone: person.phone ?? "",
    linkedin_url: person.linkedin_url ?? "",
    last_contacted_on: person.last_contacted_on ?? "",
    notes: person.notes ?? "",
    tags: person.tags,
  };
}

// The API's own rules: the email shape from the old app, the phone shape of the profile phone.
const EMAIL = /^[^@\s<>"]+@[^@\s<>"]+\.[^@\s<>"]+$/;
const PHONE = /^\+?[0-9(][0-9 ().-]{5,28}[0-9]$/;

function onLinkedIn(link: string): boolean {
  const href = safeHref(link);
  if (!href) return false;
  const host = new URL(href).hostname;
  return host === "linkedin.com" || host.endsWith(".linkedin.com");
}

/** The body to send, or what to fix; nothing is sent while a box is wrong. */
export function readPersonForm(
  fields: PersonFields,
): { data: PersonIn } | { errors: PersonErrors } {
  const errors: PersonErrors = {};
  const text = (value: string) => value.trim() || null;
  const role = Object.values(PersonInRole).find((r) => r === fields.role);
  const email = fields.email.trim();
  const phone = fields.phone.trim();
  const link = fields.linkedin_url.trim();
  if (!fields.name.trim()) errors.name = "Enter a name.";
  if (!role) errors.role = "Choose who they are to you.";
  if (email && !EMAIL.test(email)) errors.email = "Enter a valid email address or leave it blank.";
  if (phone && !PHONE.test(phone)) {
    errors.phone = "Use only digits, spaces and + ( ) - . in the phone number.";
  }
  if (link && !onLinkedIn(link)) {
    errors.linkedin_url = "Use a linkedin.com link, like https://www.linkedin.com/in/priya.";
  }
  if (fields.tags.some((tag) => tag.length > 40)) errors.tags = "Keep each tag to 40 characters.";
  if (!role || Object.keys(errors).length > 0) return { errors };
  return {
    data: {
      name: fields.name.trim(),
      role,
      company: text(fields.company),
      title: text(fields.title),
      email: text(email),
      phone: text(phone),
      linkedin_url: text(link),
      last_contacted_on: text(fields.last_contacted_on),
      notes: text(fields.notes),
      tags: fields.tags,
    },
  };
}
