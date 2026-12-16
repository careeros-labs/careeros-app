import {
  useGetContact,
  useGetMe,
  useGetResumeEngagements,
  useListAnswers,
  useListCaseStudies,
  useListEvidence,
  useListResumes,
} from "@careeros/api-client";

import { Link } from "react-router";

import { SecondaryButton } from "../../components/button";
import { PageHeader } from "../../shell/page-header";
import { placeById } from "../../shell/places";
import { useDefaultProfile } from "../../lib/default-profile";
import { AnswersSection } from "./answers-section";
import { EeoPolicySection } from "./eeo-policy-section";
import { MoneyClockSection } from "../money-clock/money-clock";
import { PaySection } from "./pay-section";
import { KnownSummary } from "./known-summary";
import { ContactForm } from "./contact-form";
import { PreferencesForm } from "./preferences-form";
import { EMPTY_PREFERENCES } from "./preferences";
import { ResumesSection } from "./resumes-section";
import { BackgroundCheckSheet } from "./background-check-sheet";
import { LinkedInCheck } from "../linkedin-check/linkedin-check";
import { JsonResumeLink } from "../resume-export/json-resume";

const me = placeById("me");

// The sections with a fixed heading id, in page order (the LinkedIn check makes its id at render time).
const SECTIONS = [
  ["preferences-heading", "What you are looking for"],
  ["pay-heading", "Pay"],
  ["money-clock", "Money clock"],
  ["contact-heading", "Contact"],
  ["answers-heading", "Answers"],
  ["resumes-heading", "Resumes"],
  ["background-check-heading", "Background check"],
] as const;

function OnThisPage() {
  return (
    <nav
      aria-label="On this page"
      className="sticky top-4 hidden flex-col gap-0.5 text-small lg:flex"
    >
      {SECTIONS.map(([id, label]) => (
        <a
          key={id}
          href={`#${id}`}
          className="rounded-md px-2.5 py-1.5 text-muted hover:bg-soft hover:text-ink"
        >
          {label}
        </a>
      ))}
    </nav>
  );
}

function Problem({ retry }: { retry: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-start gap-2 py-6">
      <p>Your profile could not be loaded.</p>
      <SecondaryButton onClick={retry}>Try again</SecondaryButton>
    </div>
  );
}

function Loading() {
  return (
    <div
      aria-hidden="true"
      className="h-60 rounded-card bg-soft opacity-100 transition-opacity delay-300 starting:opacity-0"
    />
  );
}

export function ProfilePage() {
  const account = useGetMe();
  const { profiles, profile, preferences } = useDefaultProfile();
  const contact = useGetContact(profile?.id ?? "", { query: { enabled: !!profile } });
  const caseStudies = useListCaseStudies();
  // For the x-careeros block of the JSON Resume file; the link shows as soon as the basics are in.
  const answers = useListAnswers(profile?.id ?? "", { query: { enabled: !!profile } });
  const evidence = useListEvidence();
  const resumes = useListResumes();
  const resumeId = resumes.data?.[0]?.id ?? "";
  const engagements = useGetResumeEngagements(resumeId, { query: { enabled: !!resumeId } });

  if (account.data && !account.data.flags.profile) {
    return <PageHeader title={me.label} purpose="Your profile is not turned on yet." />;
  }

  let body;
  if (profiles.isError) body = <Problem retry={() => void profiles.refetch()} />;
  else if (profile && preferences.isError)
    body = <Problem retry={() => void preferences.refetch()} />;
  else if (profiles.isPending || (profile && preferences.isPending)) body = <Loading />;
  else {
    body = (
      <PreferencesForm profileId={profile?.id} initial={preferences.data ?? EMPTY_PREFERENCES} />
    );
  }

  let contactBody;
  if (profiles.isPending) contactBody = <Loading />;
  else if (!profile) {
    contactBody = <p>Save what you are looking for first. Then add your contact details here.</p>;
  } else if (contact.isError) contactBody = <Problem retry={() => void contact.refetch()} />;
  else if (contact.isPending) contactBody = <Loading />;
  else contactBody = <ContactForm profileId={profile.id} initial={contact.data} />;

  return (
    <>
      <PageHeader title={me.label} purpose={me.purpose} />
      <div className="lg:grid lg:grid-cols-[9.5rem_minmax(0,1fr)] lg:items-start lg:gap-7">
        <OnThisPage />
        <div className="min-w-0">
          <div className="grid items-start gap-6 lg:grid-cols-[22rem_minmax(0,1fr)]">
            <KnownSummary />
            <section aria-labelledby="preferences-heading" className="flex min-w-0 flex-col gap-4">
              <h2 id="preferences-heading" className="text-h2 font-semibold">
                What you are looking for
              </h2>
              {body}
            </section>
          </div>
          <PaySection />
          <MoneyClockSection />
          <section aria-labelledby="contact-heading" className="mt-10 flex flex-col gap-4">
            <h2 id="contact-heading" className="text-h2 font-semibold">
              Contact
            </h2>
            <p className="text-muted">
              The browser extension uses these to fill job applications. Only fields you fill are
              used.
            </p>
            {contactBody}
            {account.data && contact.data && preferences.isSuccess && caseStudies.isSuccess && (
              <p className="text-small">
                <JsonResumeLink
                  email={account.data.email}
                  contact={contact.data}
                  preferences={preferences.data}
                  caseStudies={caseStudies.data?.items}
                  extras={{
                    answers: answers.data?.items,
                    engagements: engagements.data?.items,
                    evidence: evidence.data?.items,
                  }}
                />{" "}
                <span className="text-muted">
                  Your name, contact links, title and skills in a standard file, plus your confirmed
                  contractor details, proven evidence and plain form answers in an x-careeros block;
                  never your work status or pay.
                </span>
              </p>
            )}
          </section>
          <section aria-labelledby="answers-heading" className="mt-10 flex flex-col gap-4">
            <h2 id="answers-heading" className="text-h2 font-semibold">
              Answers to form questions
            </h2>
            {profile ? (
              <>
                <AnswersSection profileId={profile.id} />
                <EeoPolicySection profileId={profile.id} />
              </>
            ) : (
              <p>Save what you are looking for first. Then add your answers here.</p>
            )}
          </section>
          <div className="mt-10">
            <ResumesSection />
            <p className="mt-3">
              <Link
                to="/me/versions"
                className="inline-flex min-h-11 items-center font-medium text-primary underline"
              >
                Resume versions
              </Link>{" "}
              <span className="text-muted">
                Your approved tailored resumes: download, print or pin them.
              </span>
            </p>
          </div>
          <div className="mt-10">
            <BackgroundCheckSheet />
          </div>
          <p className="mt-10">
            <Link
              to="/me/journal"
              className="inline-flex min-h-11 items-center font-medium text-primary underline"
            >
              Private journal
            </Link>
            <span className="text-muted">
              {" "}
              · a place to write how the search feels, only for you
            </span>
          </p>
          <div className="mt-10">
            <LinkedInCheck />
          </div>
          <p className="mt-10">
            <Link to="/evidence" className="font-medium text-primary underline">
              Your evidence bank: true stories that prove your skills →
            </Link>
          </p>
        </div>
      </div>
    </>
  );
}
