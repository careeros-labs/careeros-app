import { type JobPriority, type RoleRubricOut, useGetJobRubric } from "@careeros/api-client";

import { LoadError } from "../../lib/load-error";

const NEED: Record<JobPriority["need"], string> = {
  must: "must-have",
  nice: "nice-to-have",
  listed: "listed",
};

/** Your proof in words; null means stories cannot prove it (work status, years). */
export function proofText({ proof, stories }: Pick<JobPriority, "proof" | "stories">): string {
  if (proof === "proven")
    return `you have proof (${stories} ${stories === 1 ? "story" : "stories"})`;
  if (proof === "mentioned") return "mentioned, not proven yet";
  if (proof === "none") return "no proof yet";
  return "check this yourself";
}

function RoleRubric({ role }: { role: RoleRubricOut }) {
  return (
    <section aria-labelledby="role-rubric" className="pt-3">
      <h4 id="role-rubric" className="font-semibold">
        What recruiters check: {role.role}
      </h4>
      <p className="text-small text-muted">
        {role.target_title ? (
          <>
            From your target title “<bdi>{role.target_title}</bdi>”
          </>
        ) : (
          "From this job's title"
        )}
      </p>
      <ul className="mt-2 flex flex-col gap-2">
        {role.priorities.map((p) => (
          <li key={p.name}>
            <p>
              {p.name} ({p.weight}): {proofText(p)}
            </p>
            <p className="text-small text-muted">
              {p.why} Good proof: {p.good_proof}
            </p>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** What the posting asks for, each with its own words and your proof, then the role's list. */
export function JobRubric({ jobId }: { jobId: string }) {
  const { data, error, refetch } = useGetJobRubric(jobId);
  if (error) {
    return <LoadError what="What this job asks for" error={error} onRetry={() => void refetch()} />;
  }
  if (!data) return null;
  return (
    <section aria-labelledby="job-rubric" className="rounded-card border border-line p-4">
      <h3 id="job-rubric" className="font-semibold">
        What this job asks for
      </h3>
      {data.priorities.length ? (
        <ul className="mt-2 flex flex-col gap-2">
          {data.priorities.map((p) => (
            <li key={`${p.kind}-${p.name}`}>
              <p>
                <bdi>{p.name}</bdi>: {NEED[p.need]}, {proofText(p)}
              </p>
              {p.why && <p className="text-small">{p.why}</p>}
              <p className="text-small text-muted">
                From the posting: “<bdi>{p.quote}</bdi>”
              </p>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-small text-muted">
          We found no skills or limits in this posting's words.
        </p>
      )}
      {data.role && <RoleRubric role={data.role} />}
      <p className="pt-2 text-small text-muted">{data.note}</p>
    </section>
  );
}
