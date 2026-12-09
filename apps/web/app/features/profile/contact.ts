import type { ContactDetails } from "@careeros/api-client";

export type ContactField = Exclude<keyof ContactDetails, "phone_consent">;
export type ContactDraft = Record<ContactField, string> & { phone_consent: boolean };

type FieldInfo = { label: string; autoComplete: string; type: "text" | "tel" | "url" };

// A Record, so a field the contract adds cannot be left out of the full-set save.
export const CONTACT_FIELDS: Record<ContactField, FieldInfo> = {
  first_name: { label: "First name", autoComplete: "given-name", type: "text" },
  last_name: { label: "Last name", autoComplete: "family-name", type: "text" },
  phone: { label: "Phone", autoComplete: "tel", type: "tel" },
  city: { label: "City", autoComplete: "address-level2", type: "text" },
  state: { label: "State", autoComplete: "address-level1", type: "text" },
  country: { label: "Country", autoComplete: "country-name", type: "text" },
  linkedin_url: { label: "LinkedIn URL", autoComplete: "url", type: "url" },
  github_url: { label: "GitHub URL", autoComplete: "url", type: "url" },
  website_url: { label: "Website", autoComplete: "url", type: "url" },
  years_experience: { label: "Years of experience", autoComplete: "off", type: "text" },
  current_title: { label: "Current title", autoComplete: "organization-title", type: "text" },
  current_company: { label: "Current company", autoComplete: "organization", type: "text" },
};
// The keys of the Record just above, in its order.
export const CONTACT_KEYS = Object.keys(CONTACT_FIELDS) as ContactField[];

export const CONTACT_NOTES = {
  phone_consent: "Tick this box to store your phone number, or leave the phone empty.",
  linkedin_url: "Use your linkedin.com link, like https://www.linkedin.com/in/ravi.",
  github_url: "Use your github.com link, like https://github.com/ravi.",
  website_url: "Use a public web link that starts with https://.",
};

// The API checks the same: LinkedIn and GitHub links must be on their own site.
const LINK_SITES: [Exclude<keyof typeof CONTACT_NOTES, "phone_consent">, string][] = [
  ["linkedin_url", "linkedin.com"],
  ["github_url", "github.com"],
  ["website_url", ""],
];

export function toContactDraft(contact: ContactDetails): ContactDraft {
  const draft = { phone_consent: contact.phone_consent ?? false } as ContactDraft; // fields set below
  for (const field of CONTACT_KEYS) draft[field] = String(contact[field] ?? "");
  return draft;
}

/** The whole set, every time: the API stores a field left out as null, and "" means null too. */
export function toContactInput(draft: ContactDraft): ContactDetails {
  const input: ContactDetails = { phone_consent: draft.phone_consent };
  for (const field of CONTACT_KEYS) {
    const value = draft[field].trim() || null;
    if (field === "years_experience") input[field] = value === null ? null : Number(value);
    else input[field] = value;
  }
  return input;
}

function onSite(link: string, site: string): boolean {
  try {
    const { protocol, hostname } = new URL(link);
    const host = hostname.toLowerCase();
    const sameSite = !site || host === site || host.endsWith(`.${site}`);
    return (protocol === "https:" || protocol === "http:") && sameSite;
  } catch {
    return false;
  }
}

/** Errors the browser can find before sending, keyed like the server's. */
export function checkContact(draft: ContactDraft): Record<string, string> {
  const errors: Record<string, string> = {};
  if (draft.phone.trim() && !draft.phone_consent)
    errors.phone_consent = CONTACT_NOTES.phone_consent;
  for (const [field, site] of LINK_SITES) {
    const link = draft[field].trim();
    if (link && !onSite(link, site)) errors[field] = CONTACT_NOTES[field];
  }
  const years = draft.years_experience.trim();
  if (years && (!/^\d{1,2}$/.test(years) || Number(years) > 60)) {
    errors.years_experience = "Use a whole number from 0 to 60.";
  }
  return errors;
}
