import { useGetJobTrust } from "@careeros/api-client";

import { LoadError } from "../../lib/load-error";

const signed = (n: number) => (n > 0 ? `+${n}` : n < 0 ? `−${Math.abs(n)}` : "0");

/** The 0-100 trust score of a job and its sender: every input with its value and source, and
 *  "not known" where we do not have it. A hint to check, never a verdict. */
export function TrustScore({ jobId }: { jobId: string }) {
  const { data, error, refetch } = useGetJobTrust(jobId);
  if (error) return <LoadError what="Trust" error={error} onRetry={() => void refetch()} />;
  if (!data) return null;
  return (
    <section aria-labelledby="job-trust" className="rounded-card border border-line p-4">
      <h3 id="job-trust" className="font-semibold">
        Trust
      </h3>
      <p>
        <span className="text-2xl font-semibold">{data.score ?? "Not enough known"}</span>
        {data.score !== null && <span className="text-muted"> of 100</span>}
      </p>
      <ul className="my-2 space-y-2">
        {data.inputs.map((i) => (
          <li key={i.code}>
            <span className="font-medium">{i.label}:</span>{" "}
            <span className={i.known ? undefined : "text-muted"}>{i.value}</span>
            {i.known && <span className="text-muted"> ({signed(i.points)})</span>}
            <br />
            <span className="text-small text-muted">{i.source}</span>
          </li>
        ))}
      </ul>
      <p className="text-small text-muted">{data.note}</p>
    </section>
  );
}
