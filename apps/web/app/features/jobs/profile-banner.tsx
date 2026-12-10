import type { JobCard } from "@careeros/api-client";
import { Link } from "react-router";

import { isProfileGap } from "./format";

const WORDS: Record<string, string> = { title: "target titles", pay: "a minimum rate" };

/** The profile gaps every card used to repeat, said once above the cards. Never claims more than the matches say. */
export function ProfileBanner({ jobs }: { jobs: JobCard[] }) {
  const facts = [
    ...new Set(
      jobs.flatMap((job) => (job.fit?.reasons ?? []).filter(isProfileGap).map((r) => r.fact)),
    ),
  ];
  // No match at all (and not ruled out by the posting): the preferences are missing, said once.
  const unscored = jobs.some((job) => !job.fit && job.open_to_you?.state !== "not_open");
  if (!facts.length) {
    return unscored ? (
      <p className="rounded-card border border-line bg-soft px-4 py-2 text-small">
        <Link
          to="/me"
          className="inline-flex min-h-11 items-center font-medium text-primary underline"
        >
          Set your preferences to see how well jobs fit
        </Link>
      </p>
    ) : null;
  }
  return (
    <p className="rounded-card border border-line bg-soft px-4 py-2 text-small">
      Your profile has no {facts.map((f) => WORDS[f] ?? f).join(" or ")} yet, so these matches are
      rough.{" "}
      <Link to="/me" className="font-medium text-primary underline">
        Add them (2 min) →
      </Link>
    </p>
  );
}
