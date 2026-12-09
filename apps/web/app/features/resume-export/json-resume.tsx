import type { CaseStudyOut, ContactDetails, PreferencesOutput } from "@careeros/api-client";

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
  return filled({ basics, work, skills, projects });
}

export function JsonResumeLink({
  email,
  contact,
  preferences,
  caseStudies = [],
}: {
  email: string;
  contact: ContactDetails | undefined;
  preferences: PreferencesOutput | undefined;
  caseStudies?: CaseStudyOut[];
}) {
  const json = JSON.stringify(toJsonResume(email, contact, preferences, caseStudies), null, 2);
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
