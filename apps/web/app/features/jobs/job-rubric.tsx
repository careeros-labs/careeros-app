import {
  type GapActionOutAction,
  type JobPriority,
  type RoleRubricOut,
  getListGapActionsQueryKey,
  useActOnGap,
  useCreateProjectBrief,
  useGetJobRubric,
  useGetTopGaps,
  useListGapActions,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";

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

// CO-EVAL-06: what to look at first. Work status and years cannot be proven by stories, so they
// come first as "check"; then missing, weak, nice-to-have, and proven last.
type Gap = "check" | "missing" | "weak" | "nice" | "proven";
const ORDER: Gap[] = ["check", "missing", "weak", "nice", "proven"];

function gapOf(p: JobPriority): Gap {
  if (p.proof === null) return "check";
  if (p.proof === "proven") return "proven";
  if (p.need === "nice") return "nice";
  return p.proof === "none" ? "missing" : "weak";
}

const action = "inline-flex min-h-11 items-center font-medium text-primary underline";

/** Only actions that keep what they do: proof is written by the person on Evidence, never here. */
const SAID: Record<GapActionOutAction, string> = {
  learn_later: "You said: learn later",
  not_for_me: "You said: not for you",
};

function GapActions({
  priority,
  jobId,
  choice,
}: {
  priority: JobPriority;
  jobId: string;
  choice: GapActionOutAction | undefined;
}) {
  const brief = useCreateProjectBrief();
  const queryClient = useQueryClient();
  const choose = useActOnGap({
    mutation: {
      onSettled: () =>
        queryClient.invalidateQueries({ queryKey: getListGapActionsQueryKey(jobId) }),
    },
  });
  // Shown at once, before the list reloads; the API keeps every choice in its log.
  const said = (choose.isSuccess ? choose.data.action : undefined) ?? choice;
  if (priority.kind === "work_authorization") {
    // The page already answers this once; never a second, different verdict here.
    return (
      <a href="#work-authorization" className={action}>
        See what this posting says about work status
      </a>
    );
  }
  const gap = gapOf(priority);
  if (gap === "proven" || gap === "check") return null;
  // "Not for me": no more pushes about it here, and one tap takes it back (the newest choice wins).
  if (said === "not_for_me") {
    return (
      <div className="flex flex-wrap items-center gap-x-4">
        <p className="text-small text-muted">{SAID[said]}</p>
        <button
          type="button"
          disabled={choose.isPending}
          onClick={() =>
            choose.mutate({ jobId, data: { name: priority.name, action: "learn_later" } })
          }
          className={action}
        >
          Change to learn later
        </button>
        {choose.isError && (
          <span role="alert" className="text-small text-danger">
            Could not save your choice. Try again.
          </span>
        )}
      </div>
    );
  }
  return (
    <div className="flex flex-wrap items-center gap-x-4">
      <Link to="/evidence" className={action}>
        {priority.proof === "mentioned" ? "Add numbers" : "I have done this"}
      </Link>
      {priority.proof === "none" &&
        (brief.isSuccess ? (
          <span className="text-small">Project brief started. Find it in Evidence.</span>
        ) : (
          <button
            type="button"
            disabled={brief.isPending}
            onClick={() => brief.mutate({ data: { skill: priority.name } })}
            className={action}
          >
            Make a project brief
          </button>
        ))}
      {said ? (
        <span className="text-small text-muted">{SAID[said]}</span>
      ) : (
        (["learn_later", "not_for_me"] as const).map((option) => (
          <button
            key={option}
            type="button"
            disabled={choose.isPending}
            onClick={() => choose.mutate({ jobId, data: { name: priority.name, action: option } })}
            className={action}
          >
            {option === "learn_later" ? "Learn later" : "Not for me"}
          </button>
        ))
      )}
      {brief.isError && (
        <span role="alert" className="text-small text-danger">
          Could not start the brief. Try again.
        </span>
      )}
      {choose.isError && (
        <span role="alert" className="text-small text-danger">
          Could not save your choice. Try again.
        </span>
      )}
    </div>
  );
}

/** "Across the 12 jobs you saved or applied to": must-haves most of them ask for, unproven. */
function TopGaps() {
  const top = useGetTopGaps();
  const data = top.data;
  if (!data || data.items.length === 0) return null;
  // The API reads at most the newest 100 saved or applied jobs; the words say which jobs.
  const n = data.jobs_checked;
  const jobs =
    n >= 100 ? `your ${n} newest saved or applied jobs` : `the ${n} jobs you saved or applied to`;
  const label = `Across ${jobs}: must-haves you have no proof of yet`;
  return (
    <div className="pt-3">
      <p className="font-medium">{label}</p>
      <ul aria-label={label} className="mt-1 flex flex-col gap-1 text-small">
        {data.items.map((gap) => (
          <li key={gap.name}>
            <bdi>{gap.name}</bdi>: missing in {gap.jobs} of {data.jobs_checked}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** "6 of 9 must-haves you can prove are proven · 1 more must-have to check yourself": each
 * number counts exactly what it names. Then the way to the tailored resume. */
function GapSummary({ priorities }: { priorities: JobPriority[] }) {
  const musts = priorities.filter((p) => p.need === "must" && p.proof !== null);
  const proven = musts.filter((p) => p.proof === "proven").length;
  // Work status and years: stories cannot prove them, so they are counted apart, musts only.
  const check = priorities.filter((p) => p.need === "must" && p.proof === null).length;
  if (priorities.length === 0) return null;
  return (
    <div className="flex flex-wrap items-center gap-x-4">
      <p className="text-small">
        {proven} of {musts.length}{" "}
        {musts.length === 1
          ? "must-have you can prove is proven"
          : "must-haves you can prove are proven"}
        {check > 0 && ` · ${check} more must-have${check === 1 ? "" : "s"} to check yourself`}
      </p>
      <a href="#tailor-heading" className={action}>
        Tailor resume for this job
      </a>
    </div>
  );
}

/** What the posting asks for, each with its own words and your proof, then the role's list. */
export function JobRubric({ jobId }: { jobId: string }) {
  const { data, error, refetch } = useGetJobRubric(jobId);
  const choices = useListGapActions(jobId);
  const said = new Map(choices.data?.items.map((c) => [c.name, c.action]));
  if (error) {
    return <LoadError what="What this job asks for" error={error} onRetry={() => void refetch()} />;
  }
  if (!data) return null;
  return (
    <section aria-labelledby="job-rubric" className="rounded-card border border-line p-4">
      <h3 id="job-rubric" className="font-semibold">
        What this job asks for
      </h3>
      <GapSummary priorities={data.priorities} />
      {data.priorities.length ? (
        <ul className="mt-2 flex flex-col gap-2">
          {[...data.priorities]
            .sort((a, b) => ORDER.indexOf(gapOf(a)) - ORDER.indexOf(gapOf(b)))
            .map((p) => (
              <li key={`${p.kind}-${p.name}`}>
                <p>
                  <bdi>{p.name}</bdi>: {NEED[p.need]}, {proofText(p)}
                </p>
                {p.why && <p className="text-small">{p.why}</p>}
                <p className="text-small text-muted">
                  From the posting: “<bdi>{p.quote}</bdi>”
                </p>
                <GapActions priority={p} jobId={jobId} choice={said.get(p.name)} />
              </li>
            ))}
        </ul>
      ) : (
        <p className="text-small text-muted">
          We found no skills or limits in this posting's words.
        </p>
      )}
      <TopGaps />
      {data.role && <RoleRubric role={data.role} />}
      <p className="pt-2 text-small text-muted">{data.note}</p>
    </section>
  );
}
