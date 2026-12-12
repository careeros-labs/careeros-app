import {
  type JobPriority,
  type RoleRubricOut,
  useCreateProjectBrief,
  useGetJobRubric,
} from "@careeros/api-client";
import { Link } from "react-router";

import { LoadError } from "../../lib/load-error";
import { type SkillPlan, setSkillPlan, useSkillPlan } from "../../lib/skill-plans";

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

const PLAN_WORDS: Record<SkillPlan, string> = {
  learn_later: "You will learn this later.",
  not_for_me: "Not for you. It stays on the list so the count stays honest.",
};

/** Only actions that keep what they do: proof is written by the person on Evidence, never here. */
function GapActions({ priority }: { priority: JobPriority }) {
  const brief = useCreateProjectBrief();
  const plan = useSkillPlan(priority.name);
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
  if (plan) {
    return (
      <div className="flex flex-wrap items-center gap-x-4 text-small">
        <span>{PLAN_WORDS[plan]}</span>
        <button type="button" onClick={() => setSkillPlan(priority.name, null)} className={action}>
          Change
        </button>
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
      <button
        type="button"
        onClick={() => setSkillPlan(priority.name, "learn_later")}
        className={action}
      >
        Learn later
      </button>
      <button
        type="button"
        onClick={() => setSkillPlan(priority.name, "not_for_me")}
        className={action}
      >
        Not for me
      </button>
      {brief.isError && (
        <span role="alert" className="text-small text-danger">
          Could not start the brief. Try again.
        </span>
      )}
    </div>
  );
}

/** "6 of 9 must-haves you can prove are proven · 2 with no proof yet · 1 mentioned on your resume, not
 * proven yet · 1 more must-have to check yourself" (CO-ROLE-05): each number counts exactly what it
 * names, and proven + missing + mentioned are the must-haves you can prove. Then the way to the
 * tailored resume. */
function GapSummary({ priorities }: { priorities: JobPriority[] }) {
  const musts = priorities.filter((p) => p.need === "must" && p.proof !== null);
  const count = (proof: JobPriority["proof"]) => musts.filter((p) => p.proof === proof).length;
  const proven = count("proven");
  const missing = count("none");
  const mentioned = count("mentioned");
  // Work status and years: stories cannot prove them, so they are counted apart, musts only.
  const check = priorities.filter((p) => p.need === "must" && p.proof === null).length;
  if (priorities.length === 0) return null;
  const parts = [
    `${proven} of ${musts.length} ${
      musts.length === 1
        ? "must-have you can prove is proven"
        : "must-haves you can prove are proven"
    }`,
    missing > 0 && `${missing} with no proof yet`,
    mentioned > 0 && `${mentioned} mentioned on your resume, not proven yet`,
    check > 0 && `${check} more must-have${check === 1 ? "" : "s"} to check yourself`,
  ];
  return (
    <div className="flex flex-wrap items-center gap-x-4">
      <p className="text-small">{parts.filter(Boolean).join(" · ")}</p>
      <a href="#tailor-heading" className={action}>
        Tailor resume for this job
      </a>
    </div>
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
                <GapActions priority={p} />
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
