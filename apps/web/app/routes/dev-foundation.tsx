import "../components/foundation.css";

import { AutomaticItemCard } from "../components/automatic-item-card";
import { ClockStrip } from "../components/clock-strip";
import { FoundationJobCard, type FoundationJob } from "../components/job-card-f";
import { LogoTile } from "../components/logo-tile";
import { TruthTag } from "../components/truth-tag";
import { UndoToast } from "../components/undo-toast";
import { SEVEN_PLACES } from "../shell/places-seven";

// Development only (routes.ts adds this page only when import.meta.env.DEV). Fictional data.
const job: FoundationJob = {
  title: "Senior Java Developer",
  company: "Example Bank",
  employerType: "agency",
  cities: ["Austin, TX", "Dallas, TX", "Remote"],
  taxTag: "C2C",
  pay: { text: "$70-80/h", source: "from the posting" },
  freshness: "First seen 2 days ago (earliest copy)",
  match: { score: 82, word: "Strong" },
};
const base = {
  what: "Reply to Meera",
  why: "She asked about your rate",
  source: "Email from Meera, 9 Dec",
  certainty: { kind: "fact" as const, ownData: false },
  ifNothing: "Nothing is sent.",
};
const draft = {
  text: "Hi Meera, my rate is $70/h on C2C.",
  facts: [
    { fact: "Rate $70/h", from: "your profile" },
    { fact: "Available 5 Jan", from: "your status page" },
  ],
};

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="grid gap-3">
      <h2 className="text-h2 font-semibold">{title}</h2>
      {children}
    </section>
  );
}

export default function DevFoundation() {
  return (
    <>
      <main className="mx-auto grid max-w-3xl gap-8 bg-page p-4 text-ink">
        <title>Foundation · CareerOS</title>
        <h1 className="text-h1 font-semibold">Design foundation</h1>
        <Section title="TruthTag">
          <div className="flex flex-wrap gap-2">
            <TruthTag kind="fact" source="from the posting" />
            <TruthTag kind="fact" source="from your resume" />
            <TruthTag kind="estimate" />
            <TruthTag kind="unknown" />
          </div>
        </Section>
        <Section title="AutomaticItemCard: prepared, draft, sending, sent">
          <AutomaticItemCard {...base} status="prepared" />
          <AutomaticItemCard
            {...base}
            status="prepared"
            draft={draft}
            certainty={{ kind: "fact", ownData: true }}
          />
          <AutomaticItemCard {...base} status="sending" seconds={30} draft={draft} />
          <AutomaticItemCard {...base} status="sent" sentAt={new Date(2026, 11, 10, 14, 5)} />
        </Section>
        <Section title="FoundationJobCard: normal, unknown pay and match, not open">
          <FoundationJobCard job={job} />
          <FoundationJobCard
            job={{ ...job, pay: undefined, match: undefined, cities: ["Austin, TX"], taxTag: "W2" }}
          />
          <FoundationJobCard job={{ ...job, closedReason: "US citizens only" }} />
          <FoundationJobCard job={{ ...job, taxTag: "1099", application: "applied" }} />
          <FoundationJobCard job={{ ...job, application: "not_selected" }} />
        </Section>
        <Section title="ClockStrip: known, unknown">
          <ClockStrip
            clock={{ name: "H-1B grace", daysLeft: 15, totalDays: 60, href: "/me/status" }}
          />
          <ClockStrip
            clock={{
              name: "H-1B grace",
              totalDays: 60,
              href: "/me/status",
              missing: "add your last work day",
            }}
          />
        </Section>
        <Section title="LogoTile: same company, same colour">
          <div className="flex flex-wrap items-center gap-2">
            {[
              "Capital One",
              "Wells Fargo",
              "Infosys",
              "Example Bank",
              "TEKsystems",
              "Deloitte",
            ].map((name) => (
              <span key={name} className="flex items-center gap-2 text-small">
                <LogoTile name={name} /> {name}
              </span>
            ))}
            <LogoTile name="Capital One" small />
          </div>
        </Section>
        <Section title="Seven places">
          <ol className="flex flex-wrap gap-2">
            {SEVEN_PLACES.map((p) => (
              <li key={p.id} className="rounded-full border border-line-strong px-3 py-1">
                {p.label}
              </li>
            ))}
          </ol>
        </Section>
        <Section title="UndoToast (fixed at the bottom)">
          <p className="text-muted">The toast below counts down from 60 s.</p>
        </Section>
        <UndoToast message="Passed" seconds={60} onUndo={() => undefined} />
      </main>
    </>
  );
}
