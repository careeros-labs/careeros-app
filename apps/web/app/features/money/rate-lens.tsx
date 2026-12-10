import { Link } from "react-router";
import { useId, useState } from "react";

import { Chip } from "../../components/chip";
import { TruthTag } from "../../components/truth-tag";
import { useDefaultProfile } from "../../lib/default-profile";
import { LoadError } from "../../lib/load-error";
import { useGap } from "../../lib/rate-gap";
import { type Lens, throughLens } from "../../lib/rates";
import { HowWeEstimate } from "../jobs/rate-estimate";

const LENSES: [Lens, string][] = [
  ["contract", "C2C or 1099 per hour"],
  ["w2", "W2 per hour"],
  ["year", "Per year"],
];
const FLOOR_NAMES: Record<string, string> = {
  c2c: "C2C floor",
  "1099": "1099 floor",
  w2: "W2 floor",
  full_time: "Full-time floor",
};

/** F3.1 rate lens: the person's own pay floors as C2C, W2 or yearly pay. Only their own numbers;
 * every conversion is marked an estimate and "How we estimate" says how it is made. */
export function RateLens() {
  const id = useId();
  const gap = useGap();
  const [lens, setLens] = useState<Lens>("contract");
  const { profiles, preferences } = useDefaultProfile();
  const floors = preferences.data?.rate_floors ?? [];

  let body;
  if (profiles.isError || preferences.isError)
    body = (
      <LoadError
        what="Your pay floors"
        error={profiles.error ?? preferences.error}
        onRetry={() => void (profiles.isError ? profiles.refetch() : preferences.refetch())}
      />
    );
  else if (profiles.isPending || (preferences.isPending && preferences.isFetching))
    body = <output className="block">Loading your pay floors…</output>;
  else if (floors.length === 0)
    body = (
      <p>
        Nothing to compare yet.{" "}
        <Link to="/me" className="font-medium underline">
          Add your pay floors
        </Link>{" "}
        and Money shows each one as C2C, W2 and yearly pay.
      </p>
    );
  else
    body = (
      <>
        <fieldset className="flex flex-wrap gap-1.5">
          <legend className="sr-only">Show pay as</legend>
          {LENSES.map(([value, label]) => (
            <Chip
              key={value}
              kind="choice"
              large
              selected={lens === value}
              onClick={() => setLens(value)}
            >
              {label}
            </Chip>
          ))}
        </fieldset>
        <ul className="flex flex-col gap-1">
          {floors.map((floor) => {
            const seen = throughLens(floor, lens, gap);
            return (
              <li key={floor.tax_term} className="flex flex-wrap items-baseline gap-2">
                <span>{FLOOR_NAMES[floor.tax_term] ?? floor.tax_term}:</span>
                {seen ? (
                  <>
                    <span className="font-semibold tabular-nums">{seen.text}</span>
                    {seen.estimate && <TruthTag kind="estimate" />}
                  </>
                ) : (
                  <span className="text-muted">cannot be shown this way</span>
                )}
              </li>
            );
          })}
        </ul>
        {lens === "year" && (
          <p className="text-small text-muted">
            Per year means as a yearly W2 salary: a C2C or 1099 floor goes through the W2 range
            first, then 2,080 hours.
          </p>
        )}
        <HowWeEstimate />
      </>
    );
  return (
    <section
      aria-labelledby={id}
      className="mb-4 flex flex-col gap-2 rounded-card border border-line bg-surface p-4"
    >
      <h2 id={id} className="font-semibold">
        Your pay floors, three ways
      </h2>
      {body}
    </section>
  );
}
