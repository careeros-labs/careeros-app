import { useId, useState } from "react";

import { SecondaryButton } from "../../components/button";
import { EMPLOYMENT_LABELS, TAX_TERM_LABELS, WORK_STATUS_LABELS } from "../../lib/job-labels";
import { type Draft, FLOOR_TERMS, TERMS } from "./preferences";

const label = (labels: Record<string, string>, value: string) => labels[value] ?? value;

type Choice = {
  name: string;
  fields: (keyof Draft)[];
  shown: (draft: Draft) => string;
  changes: string;
  safe: string;
};

// CO-AUTO-11: each setup choice as a decision card, in plain words: what was picked, what it
// changes, the safe default, and an Undo that puts back what was there before the setup.
const CHOICES: Choice[] = [
  {
    name: "Work status",
    fields: ["work_status", "work_status_consent"],
    shown: (d) => (d.work_status ? label(WORK_STATUS_LABELS, d.work_status) : ""),
    changes:
      "Jobs your status cannot take say “Not open to you”, show no match score, and are never prepared for you.",
    safe: "Not set: every job is shown, and we never guess your status.",
  },
  {
    name: "Job types",
    fields: ["employment_types", "tax_terms"],
    shown: (d) =>
      [
        ...(d.employment_types ?? []).map((t) => label(EMPLOYMENT_LABELS, t)),
        ...(d.tax_terms ?? []).map((t) => label(TAX_TERM_LABELS, t)),
      ].join(", "),
    changes: "Jobs of other types count as a weaker fit.",
    safe: "None picked: every job type counts the same.",
  },
  {
    name: "Lowest pay",
    fields: ["rates"],
    shown: (d) =>
      TERMS.filter((term) => d.rates[term].amount.trim())
        .map((term) => {
          const { amount, period } = d.rates[term];
          return `${FLOOR_TERMS[term].label} $${amount.trim()} ${period === "hour" ? "an" : "a"} ${period}`;
        })
        .join("; "),
    changes: "A job that pays less counts as a weaker fit.",
    safe: "No lowest pay: every job's pay counts the same.",
  },
];

type Props = {
  saved: Draft;
  before: Draft;
  onUndo: (draft: Draft) => Promise<boolean>;
};

/** The choices made in the setup, one card each; only choices the person actually made. */
export function OnboardingChoices({ saved, before, onUndo }: Props) {
  const heading = useId();
  const [undone, setUndone] = useState<string[]>([]);
  const [now, setNow] = useState(saved);
  const made = CHOICES.filter((c) => c.shown(saved) && c.shown(saved) !== c.shown(before));
  if (made.length === 0) return null;

  async function undo(choice: Choice) {
    const next = { ...now, ...Object.fromEntries(choice.fields.map((f) => [f, before[f]])) };
    if (await onUndo(next)) {
      setNow(next);
      setUndone((names) => [...names, choice.name]);
    }
  }

  return (
    <section aria-labelledby={heading} className="flex flex-col gap-3">
      <h2 id={heading} className="text-h3 font-semibold">
        Your choices
      </h2>
      {made.map((choice) => (
        <ChoiceCard
          key={choice.name}
          choice={choice}
          picked={choice.shown(saved)}
          undone={undone.includes(choice.name)}
          hadBefore={Boolean(choice.shown(before))}
          onUndo={() => void undo(choice)}
        />
      ))}
    </section>
  );
}

type CardProps = {
  choice: Choice;
  picked: string;
  undone: boolean;
  hadBefore: boolean;
  onUndo: () => void;
};

function ChoiceCard({ choice, picked, undone, hadBefore, onUndo }: CardProps) {
  const id = useId();
  return (
    <article aria-labelledby={id} className="rounded-card border border-line bg-surface p-4">
      <h3 id={id} className="font-semibold">
        {choice.name}
      </h3>
      <p>{picked}</p>
      <p className="text-small text-muted">What it changes: {choice.changes}</p>
      <p className="text-small text-muted">Safe default: {choice.safe}</p>
      {undone ? (
        <p className="mt-2 text-small font-medium">
          {hadBefore ? "Undone: back to what you had before." : "Undone: back to the safe default."}
        </p>
      ) : (
        <div className="mt-2">
          <SecondaryButton onClick={onUndo}>Undo</SecondaryButton>
        </div>
      )}
    </article>
  );
}
