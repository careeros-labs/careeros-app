import type { ProfileKey } from "./profile";

/** The ATS families with a site note. */
export type Ats = "greenhouse" | "lever" | "workday";

/**
 * CO-APP-14: one note per ATS, read by tests, drivers and the extension. Only what the saved
 * fixtures show is written here; anything not yet seen on a live page is null, never guessed.
 */
export type SiteNote = {
  /** The page addresses of this ATS (the host, whole labels only). */
  hosts: RegExp;
  form: string;
  /** The button that sends or moves to the next step. */
  submit: string;
  /** How the form moves on: "one page", or each step's button words. */
  steps: string[];
  /** The words that prove the form was sent; null until read on a live page. */
  confirmation: RegExp | null;
  /** The ATS's own field names (its template), first on the detector ladder. */
  fields: { name: RegExp; key: ProfileKey }[];
  checked: string;
};

const FIXTURES_ONLY =
  "fixtures only (fixtures/forms.ts): check on a live page before a driver relies on it";

export const SITE_NOTES: Record<Ats, SiteNote> = {
  greenhouse: {
    hosts: /(^|\.)greenhouse\.io$/,
    form: "#application_form",
    submit: 'input[type="submit"]',
    steps: ["one page"],
    confirmation: null,
    fields: [
      { name: /^job_application\[first_name\]$/, key: "firstName" },
      { name: /^job_application\[last_name\]$/, key: "lastName" },
      { name: /^job_application\[email\]$/, key: "email" },
      { name: /^job_application\[phone\]$/, key: "phone" },
      { name: /^job_application\[resume\]$/, key: "resume" },
    ],
    checked: FIXTURES_ONLY,
  },
  lever: {
    hosts: /(^|\.)lever\.co$/,
    form: "form",
    submit: 'button[type="submit"]',
    steps: ["one page"],
    confirmation: null,
    fields: [
      { name: /^name$/, key: "fullName" },
      { name: /^email$/, key: "email" },
      { name: /^org$/, key: "currentCompany" },
      { name: /^urls\[GitHub\]$/, key: "github" },
      { name: /^urls\[Portfolio\]$/, key: "website" },
    ],
    checked: FIXTURES_ONLY,
  },
  workday: {
    hosts: /(^|\.)myworkdayjobs\.com$/,
    form: '[data-automation-id="applyFlowPage"]',
    submit: '[data-automation-id="bottom-navigation-next-button"]',
    steps: ["Save and Continue"],
    confirmation: null,
    // Its fields carry autocomplete and labels; the ids are generated, so no template yet.
    fields: [],
    checked: FIXTURES_ONLY,
  },
};

/** The ATS of a page address, by its host; null for any other page or a bad address. */
export function atsOf(url: string): Ats | null {
  let host: string;
  try {
    host = new URL(url).hostname.toLowerCase();
  } catch {
    return null;
  }
  const found = (Object.keys(SITE_NOTES) as Ats[]).find((ats) => SITE_NOTES[ats].hosts.test(host));
  return found ?? null;
}
