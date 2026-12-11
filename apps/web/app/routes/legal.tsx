import { Link, useMatches } from "react-router";

import { AuthPage } from "../features/auth/auth-page";

// Frames only: the parts the book asks each page to cover (requirements.md CO-PRIV-03, 06, 07, 11,
// CO-LEGAL-05, 06). The words in each part come from the owner, after a lawyer's review; until then
// every part says so, and nothing here may be read as the final text.
type Page = { title: string; parts: string[] };

const PAGES: Record<string, Page> = {
  terms: {
    title: "Terms",
    parts: [
      "What CareerOS does",
      "No fee for getting a job",
      "No promise of a job",
      "Your account and your answers",
      "Ending your account",
    ],
  },
  privacy: {
    title: "Privacy notice",
    parts: [
      "What CareerOS keeps",
      "Gmail data (Google Limited Use)",
      "Work status is sensitive",
      "Where your data is kept",
      "See, download or delete your data",
      "Who to contact",
    ],
  },
  "privacy-contact": { title: "Privacy contact and complaints", parts: [] },
};

const CONTACT = "/privacy/contact";

// Public pages, linked from the sign-up questions; the route id says which one.
export default function Legal() {
  const id = useMatches().at(-1)?.id ?? "";
  const page = PAGES[id] ?? PAGES.terms!;
  return (
    <AuthPage title={page.title}>
      <h1 className="text-2xl font-semibold">{page.title}</h1>
      <p role="note" className="mt-3 rounded-xl border border-line bg-soft p-3 text-small">
        Draft, not yet approved. The owner and a lawyer write the final words; until then this page
        only shows what it will cover.
      </p>
      {page.parts.map((part) => (
        <section key={part} className="mt-5">
          <h2 className="font-semibold">{part}</h2>
          <p className="mt-1 text-small text-muted">Text waiting for approval.</p>
        </section>
      ))}
      {id === "privacy-contact" ? (
        <p className="mt-5">
          The owner has not named the privacy contact yet. Their name and email will be here, for
          privacy questions and complaints.
        </p>
      ) : (
        <p className="mt-6">
          <Link to={CONTACT} className="font-medium text-primary underline">
            Privacy contact and complaints
          </Link>
        </p>
      )}
    </AuthPage>
  );
}
