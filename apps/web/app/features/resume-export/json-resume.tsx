import type {
  AnswerOut,
  CaseStudyOut,
  ContactDetails,
  EvidenceOut,
  PreferencesOutput,
  ResumeEngagementOut,
} from "@careeros/api-client";

/** What the standard schema has no field for, so it travels in an `x-careeros` block (CO-PROF-08). */
export type CareerOsExtras = {
  answers?: AnswerOut[];
  engagements?: ResumeEngagementOut[];
  evidence?: EvidenceOut[];
};
// Pay answers stay out of the file, like the pay floors; legal answers stay out with the work status.
const PAY_KEYS = new Set(["salary_expectation", "desired_rate"]);

/** Keeps only the keys that hold something, so the file has no empty fields. */
function filled<T extends Record<string, unknown>>(value: T): Partial<T> {
  return Object.fromEntries(
    Object.entries(value).filter(
      ([, v]) => v !== undefined && v !== null && v !== "" && !(Array.isArray(v) && !v.length),
    ),
  ) as Partial<T>;
}

/** The person's own profile as a JSON Resume (jsonresume.org) object. Only facts they typed:
 * never the work status, pay floors or form answers. */
export function toJsonResume(
  email: string,
  contact: ContactDetails | undefined,
  preferences: PreferencesOutput | undefined,
  caseStudies: CaseStudyOut[] = [],
  extras: CareerOsExtras = {},
) {
  const name = [contact?.first_name, contact?.last_name].filter(Boolean).join(" ");
  const location = filled({ city: contact?.city, region: contact?.state });
  const profiles = [
    contact?.linkedin_url && { network: "LinkedIn", url: contact.linkedin_url },
    contact?.github_url && { network: "GitHub", url: contact.github_url },
  ].filter(Boolean);
  const basics = filled({
    name,
    label: contact?.current_title,
    email,
    phone: contact?.phone,
    url: contact?.website_url,
    location: Object.keys(location).length ? location : undefined,
    profiles,
  });
  const work = contact?.current_company
    ? [filled({ name: contact.current_company, position: contact.current_title })]
    : [];
  const skills = (preferences?.skills ?? []).map((skill) => ({ name: skill }));
  // Case studies are built from confirmed stories only, so they can stand as projects.
  const projects = caseStudies.map((study) =>
    filled({
      name: study.title,
      description: study.problem,
      highlights: [study.built, study.result, study.learned].filter((v): v is string => !!v),
      keywords: study.skills ?? [],
      url: study.url,
    }),
  );
  const careeros = filled({
    // Only the bank's own keys: a learned q_ answer is tied to one exact question and can hold pay
    // the rules did not recognise ("What pay range are you looking for?").
    answers: (extras.answers ?? [])
      .filter((a) => !a.legal && !PAY_KEYS.has(a.key) && !a.key.startsWith("q_"))
      .map((a) => ({ key: a.key, answer: a.answer })),
    // Only what the person confirmed: the draft read from the resume is not theirs yet.
    engagements: (extras.engagements ?? [])
      .filter((e) => e.confirmed)
      .map(({ line, confirmed }) => {
        const { confirmed_at: _at, version: _v, ...fields } = confirmed!;
        return filled({ line, ...fields });
      }),
    evidence: (extras.evidence ?? [])
      .filter((e) => e.verified)
      .map((e) => filled({ id: e.id, where: e.where, skills: e.skills })),
  });
  return filled({
    basics,
    work,
    skills,
    projects,
    "x-careeros": Object.keys(careeros).length ? { version: 1, ...careeros } : undefined,
  });
}

export function JsonResumeLink({
  email,
  contact,
  preferences,
  caseStudies = [],
  extras = {},
}: {
  email: string;
  contact: ContactDetails | undefined;
  preferences: PreferencesOutput | undefined;
  caseStudies?: CaseStudyOut[];
  extras?: CareerOsExtras;
}) {
  const json = JSON.stringify(
    toJsonResume(email, contact, preferences, caseStudies, extras),
    null,
    2,
  );
  return (
    // A data link: the browser saves the file; nothing is sent anywhere.
    <a
      href={`data:application/json;charset=utf-8,${encodeURIComponent(json)}`}
      download="resume.json"
      className="font-medium text-primary underline"
    >
      Download as JSON Resume
    </a>
  );
}
