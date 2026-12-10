import {
  ApiError,
  type RateFloorOutputTaxTerm,
  type SkillReturnOut,
  getListProjectBriefsQueryKey,
  useCreateProjectBrief,
  useGetSkillReturn,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";
import { Link } from "react-router";

import { SecondaryButton } from "../../components/button";
import { LoadError } from "../../lib/load-error";
import { moneyPer } from "../jobs/format";

const TERM: Record<RateFloorOutputTaxTerm, string> = {
  c2c: "C2C",
  w2: "W2",
  "1099": "1099",
  full_time: "full-time",
};
const field = "min-h-9 rounded-full border border-line-strong bg-surface px-3";

function verdict(d: SkillReturnOut): string {
  const window = `jobs we saw in the last ${d.days} days`;
  if (d.already_proven) return `You already have a proven ${d.skill} story, so your fit counts it.`;
  if (d.listed && d.more > 0)
    return `${d.more} of the ${window} score Good or better partly because your profile lists ${d.skill}. A story with proof backs that up.`;
  if (d.more === 0) return `None of the ${window} would change with a proven ${d.skill} story.`;
  if (d.more === 1)
    return `Only 1 job we saw in the last ${d.days} days would score Good or better with a proven ${d.skill} story.`;
  return `With a proven ${d.skill} story, ${d.more} more of the ${window} would score Good or better by our fit scoring.`;
}

function payLine(d: SkillReturnOut): string {
  if (d.with_pay === 0) return d.more === 1 ? "It states no pay." : "None of them state pay.";
  let line = `${d.with_pay} of the ${d.more} state pay`;
  if (d.median_hourly) {
    line += `; their median stated rate is ${moneyPer(d.median_hourly)}`;
    const yours = d.your_rates.map((f) => `${TERM[f.tax_term]} ${moneyPer(f)}`).join(", ");
    if (yours) line += `; your lowest rate: ${yours}`;
  } else if (d.hourly > 0) {
    line += ` (${d.hourly} as an hourly rate: too few for a typical rate)`;
  }
  return `${line}.`;
}

/** What one proven skill would add to the good matches; the API scores a copy and saves nothing. */
export function SkillReturn() {
  const headingId = useId();
  const [typed, setTyped] = useState("");
  const [skill, setSkill] = useState("");
  const answer = useGetSkillReturn({ skill }, { query: { enabled: skill !== "", retry: false } });
  const queryClient = useQueryClient();
  const plan = useCreateProjectBrief({
    mutation: {
      onSettled: () =>
        void queryClient.invalidateQueries({ queryKey: getListProjectBriefsQueryKey() }),
    },
  });
  let body = null;
  if (answer.isError) {
    body =
      answer.error instanceof ApiError && answer.error.status === 422 ? (
        <p role="alert">That skill is not in our skills list yet. Try another name for it.</p>
      ) : (
        <LoadError what="The answer" error={answer.error} onRetry={() => void answer.refetch()} />
      );
  } else if (answer.data) {
    const d = answer.data;
    body = (
      <div className="flex flex-col gap-2" aria-live="polite">
        <p className="font-medium">{verdict(d)}</p>
        {!d.already_proven && d.more > 0 && <p>{payLine(d)}</p>}
        {d.examples.length > 0 && (
          <p className="text-small text-muted">
            For example: <bdi>{d.examples.join(", ")}</bdi>
          </p>
        )}
        <p className="text-small text-muted">
          Past postings scored by our fit rules, not a promise of interviews or pay.
        </p>
        {!d.already_proven &&
          (plan.isSuccess ? (
            <p className="text-small">
              Planned a practice project for {d.skill}.{" "}
              <Link to="/evidence" className="font-medium text-primary underline">
                See it on Evidence
              </Link>
            </p>
          ) : (
            <div className="flex flex-col items-start gap-1">
              <p className="text-small">
                Not done it yet? Build a small project first, then add it as a story.
              </p>
              <SecondaryButton
                busy={plan.isPending}
                onClick={() => plan.mutate({ data: { skill: d.skill } })}
              >
                Start a practice project
              </SecondaryButton>
              {plan.isError && (
                <p role="alert" className="text-small">
                  That did not work. Try again.
                </p>
              )}
            </div>
          ))}
      </div>
    );
  }
  return (
    <section aria-labelledby={headingId} className="flex flex-col gap-3">
      <h2 id={headingId} className="text-h2 font-semibold">
        Is learning a skill worth it?
      </h2>
      <form
        className="flex flex-wrap items-center gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          plan.reset();
          setSkill(typed.trim());
        }}
      >
        <label className="inline-flex items-center gap-2">
          Skill
          <input
            required
            maxLength={100}
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
            className={field}
          />
        </label>
        <SecondaryButton type="submit" busy={answer.isFetching}>
          Check
        </SecondaryButton>
      </form>
      {body}
    </section>
  );
}
