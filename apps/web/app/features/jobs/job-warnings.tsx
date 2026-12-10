import type { QualityFlagOut } from "@careeros/api-client";
import { CircleHelp, TriangleAlert } from "lucide-react";

// Words and an icon carry the level; colour only adds to them. A warning never hides the job.
const LEVEL = {
  high: {
    Icon: TriangleAlert,
    word: "Be careful",
    chip: "bg-danger-bg text-danger",
    icon: "text-danger",
  },
  check: { Icon: CircleHelp, word: "Check", chip: "bg-soft text-muted", icon: "text-muted" },
} as const;

/** Small chips on a row or card: "Be careful: Asks for a fee". */
export function WarningChips({ flags }: { flags: QualityFlagOut[] }) {
  if (!flags.length) return null;
  return (
    <ul aria-label="Warnings" className="inline-flex flex-wrap gap-1">
      {flags.map((flag, index) => {
        const { Icon, word, chip } = LEVEL[flag.level];
        return (
          <li
            key={`${flag.code}-${index}`}
            className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-caption font-medium ${chip}`}
          >
            <Icon size={14} aria-hidden="true" className="shrink-0" />
            {word}: {flag.reason}
          </li>
        );
      })}
    </ul>
  );
}

/** "Why?" under a card's one-line warnings: the posting's own words for each. Only shown when there are words. */
export function WarningWhy({ flags }: { flags: QualityFlagOut[] }) {
  const quoted = flags.filter((flag) => flag.quote);
  if (!quoted.length) return null;
  return (
    <details className="text-small">
      <summary className="w-fit cursor-pointer font-medium text-primary">Why?</summary>
      <ul className="mt-1 flex flex-col gap-1">
        {quoted.map((flag, index) => (
          <li key={`${flag.code}-${index}`} className="text-muted">
            {LEVEL[flag.level].word}: {flag.reason}. From the posting: “<bdi>{flag.quote}</bdi>”
          </li>
        ))}
      </ul>
    </details>
  );
}

/** The detail's list: each reason with the posting's own words as proof. */
export function WarningList({ flags }: { flags: QualityFlagOut[] }) {
  if (!flags.length) return null;
  return (
    <section aria-labelledby="job-warnings" className="rounded-card border border-line p-4">
      <h3 id="job-warnings" className="font-semibold">
        Before you apply
      </h3>
      <ul className="mt-2 flex flex-col gap-2">
        {flags.map((flag, index) => {
          const { Icon, word, icon } = LEVEL[flag.level];
          return (
            <li key={`${flag.code}-${index}`} className="flex items-start gap-2">
              <Icon size={16} aria-hidden="true" className={`mt-0.5 shrink-0 ${icon}`} />
              <span>
                <span className="font-medium">
                  {word}: {flag.reason}
                </span>
                <span className="block text-small text-muted">
                  From the posting: “<bdi>{flag.quote}</bdi>”
                </span>
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
