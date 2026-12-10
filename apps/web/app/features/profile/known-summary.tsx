import { useListEvidence, useListResumes } from "@careeros/api-client";
import { Link } from "react-router";

import { TruthTag } from "../../components/truth-tag";
import { type KnownPart, knownParts } from "./known-parts";
import { EMPTY_PREFERENCES } from "./preferences";
import { useDefaultProfile } from "../../lib/default-profile";

const TARGET: Record<KnownPart["id"], string> = {
  status: "#preferences-heading",
  titles: "#preferences-heading",
  places: "#preferences-heading",
  pay: "#preferences-heading",
  resume: "#resumes-heading",
};

/** Top of Me: what the app knows. Own data is "Sure"; things read from a resume wait for a tap. */
export function KnownSummary() {
  const { profiles, profile, preferences } = useDefaultProfile();
  const resumes = useListResumes();
  const evidence = useListEvidence();
  if (profiles.isPending || (profile && preferences.isPending) || resumes.isPending) return null;
  const parts = knownParts(preferences.data ?? EMPTY_PREFERENCES, resumes.data?.length ?? 0);
  const known = parts.filter((p) => p.known);
  const missing = parts.filter((p) => !p.known);
  const read = (evidence.data?.items ?? []).filter((e) => !e.verified && e.source_line != null);
  return (
    <section aria-labelledby="known-heading" className="mb-8 flex max-w-3xl flex-col gap-3">
      <h2 id="known-heading" className="text-h2 font-semibold">
        Profile {known.length} of {parts.length} known
      </h2>
      {known.length > 0 && (
        <ul className="flex flex-wrap gap-2" aria-label="Known">
          {known.map((p) => (
            <li key={p.id} className="flex items-center gap-1.5">
              {p.label} <TruthTag kind="fact" source="Sure" />
            </li>
          ))}
        </ul>
      )}
      {missing.length > 0 && (
        <ul className="flex flex-col gap-1" aria-label="Not known yet">
          {missing.map((p) => (
            <li key={p.id}>
              <a
                href={TARGET[p.id]}
                className="inline-flex min-h-11 items-center font-medium text-primary underline"
              >
                {p.step}
              </a>
              <span className="text-muted"> → {p.unlocks}</span>
            </li>
          ))}
        </ul>
      )}
      {read.length > 0 && (
        <div>
          <p className="font-medium">Read from your resume, not yet confirmed by you</p>
          <ul className="mt-1 flex flex-col gap-1">
            {read.slice(0, 3).map((e) => (
              <li key={e.id} className="flex flex-wrap items-center gap-2">
                <TruthTag
                  kind="fact"
                  source={`Fairly sure · from your resume line ${e.source_line}`}
                />
                <span>{e.where ?? e.situation ?? "A story"}</span>
              </li>
            ))}
          </ul>
          <Link
            to="/evidence"
            className="inline-flex min-h-11 items-center font-medium text-primary underline"
          >
            Check and confirm them
          </Link>
        </div>
      )}
      <p className="text-muted">
        <Link
          to="/me/status"
          className="inline-flex min-h-11 items-center font-medium text-primary underline"
        >
          Work status and its clocks
        </Link>
      </p>
    </section>
  );
}
