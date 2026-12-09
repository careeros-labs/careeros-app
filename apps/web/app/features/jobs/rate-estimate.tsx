import type { JobCard } from "@careeros/api-client";
import { Link } from "react-router";

import { useDefaultProfile } from "../../lib/default-profile";
import { rateExample } from "../../lib/rate-example";
import { useGap } from "../../lib/rate-gap";
import { estimateLine, floorLine } from "../../lib/rates";

/** "≈ $53–60/hr W2 (rule of thumb) · Meets your $65 C2C floor", or nothing when it cannot be said honestly. */
export function RateEstimate({ job }: { job: Pick<JobCard, "pay" | "tax_terms"> }) {
  const gap = useGap();
  const { preferences } = useDefaultProfile();
  const lines = [
    estimateLine(job.pay, job.tax_terms, gap),
    floorLine(job.pay, job.tax_terms, preferences.data?.rate_floors ?? []),
  ].filter(Boolean);
  if (lines.length === 0) return null;
  return <span className="block text-small text-muted">{lines.join(" · ")}</span>;
}

export function HowWeEstimate() {
  const gap = useGap();
  return (
    <details className="text-small">
      <summary className="cursor-pointer font-medium text-primary">How we estimate</summary>
      <div className="mt-2 flex flex-col gap-1 text-muted">
        <p>
          For C2C or 1099 pay we take {gap.min}% to {gap.max}% off to guess the W2 pay for the same
          work, because a contractor pays the employer's share of taxes and gets no paid benefits.
          For W2 pay we do the opposite.
        </p>
        <p>For example: {rateExample(gap)}.</p>
        <p>
          A year is 2,080 working hours, so $70/hr is about $145,600 a year in the same tax type.
        </p>
        <p>
          This is a rule of thumb, not tax advice. You can change the range in{" "}
          <Link to="/settings" className="underline">
            Settings
          </Link>
          .
        </p>
      </div>
    </details>
  );
}
