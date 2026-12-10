import type { ApplyAtSourceOut } from "@careeros/api-client";
import { Link } from "react-router";

import { SafeLink } from "../../lib/safe-link";

/** The same opening on the employer's own site, always with the reason we think so. */
export function ApplyAtSource({ source }: { source: ApplyAtSourceOut | null | undefined }) {
  if (!source) return null;
  const sure = source.match === "same_opening";
  return (
    <section aria-labelledby="apply-at-source" className="rounded-card border border-line p-4">
      <h3 id="apply-at-source" className="font-semibold">
        {sure ? "Apply at the source" : "Possibly the same job"}
      </h3>
      <p className="mt-1">
        {sure
          ? "The employer posts this same opening on its own site. Applying there skips the middleman."
          : "The employer has a posting that looks the same. Check it before you apply: only you can tell."}
      </p>
      <ul aria-label="Why we think so" className="mt-2 list-disc pl-5 text-small text-muted">
        {source.evidence.map((line) => (
          <li key={line}>
            <bdi>{line}</bdi>
          </li>
        ))}
      </ul>
      <p className="mt-2">
        <bdi>{source.title}</bdi> at <bdi>{source.company}</bdi> ·{" "}
        <Link to={`/jobs/${source.job_id}`} className="text-primary underline">
          See that posting
        </Link>
      </p>
      <p className="mt-2">
        <SafeLink href={source.apply_url}>
          Apply on <bdi>{source.company}</bdi>&apos;s site
        </SafeLink>
      </p>
      <p className="mt-2 text-small text-muted">
        If an agency already submitted you for this job, do not apply again yourself: a second
        submission can get you rejected.
      </p>
    </section>
  );
}
