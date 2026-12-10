import { Period, type Rate, useGetInsights } from "@careeros/api-client";
import { Link, useSearchParams } from "react-router";

import { Chip } from "../../components/chip";
import { LoadError } from "../../lib/load-error";
import { STAGE_LABELS } from "../../lib/stages";
import { SignalOutcomes } from "./signal-outcomes";
import { BridgeWork } from "./bridge-work";
import { CareerPaths } from "./career-paths";
import { ChannelShares } from "./channel-shares";
import { SkillReturn } from "./skill-return";
import { WhatIf } from "./what-if";

const PERIODS = Object.values(Period);
const DEFAULT_DAYS = Period.NUMBER_30;
const percent = new Intl.NumberFormat("en", { style: "percent", maximumFractionDigits: 0 });
const number = new Intl.NumberFormat("en", { maximumFractionDigits: 1 });

function count(n: number, one: string, many: string) {
  return `${number.format(n)} ${n === 1 ? one : many}`;
}

// The API decides when there is enough data for a percent; below that only "x of n" is shown.
function RateValue({ rate }: { rate: Rate }) {
  const base = `${rate.numerator} of ${rate.denominator}`;
  return (
    <dd>
      <span className="font-medium">
        {rate.enough_data && rate.rate !== null
          ? `${rate.text} · ${base}`
          : `Not enough data yet (${base})`}
      </span>
      {rate.wilson_low !== null && rate.wilson_high !== null && (
        <span className="block text-small text-muted">
          We are 95% sure the real rate is between {percent.format(rate.wilson_low)} and{" "}
          {percent.format(rate.wilson_high)}.
        </span>
      )}
    </dd>
  );
}

export function WeeklyReview() {
  const [url, setUrl] = useSearchParams();
  const days = PERIODS.find((p) => String(p) === url.get("days")) ?? DEFAULT_DAYS;
  const insights = useGetInsights({ days });

  // The default value leaves the URL, so the plain /autopilot link stays the same page.
  function choose(next: Period) {
    setUrl((current) => {
      const params = new URLSearchParams(current);
      if (next === DEFAULT_DAYS) params.delete("days");
      else params.set("days", String(next));
      return params;
    });
  }

  let body;
  if (insights.isPending) {
    body = (
      <div
        aria-hidden="true"
        className="h-40 rounded-card bg-soft opacity-100 transition-opacity delay-300 starting:opacity-0"
      />
    );
  } else if (insights.isError) {
    body = (
      <LoadError
        what="Your numbers"
        error={insights.error}
        onRetry={() => void insights.refetch()}
      />
    );
  } else if (insights.data.applied === 0 && insights.data.saved === 0) {
    body = (
      <div className="flex flex-col items-start gap-2">
        <p>No applications in the last {days} days yet.</p>
        <p className="text-muted">Save and apply to jobs, and your numbers show here.</p>
        <Link to="/jobs" className="font-medium text-primary underline">
          Find jobs
        </Link>
      </div>
    );
  } else {
    const data = insights.data;
    const median = data.median_days_to_first_reply;
    const rates = [
      { label: "Got a reply", rate: data.applied_to_reply },
      { label: "Got an interview", rate: data.applied_to_interview },
      { label: "Offer after an interview", rate: data.interview_to_offer },
      ...data.replied_by_day.map((r) => ({ label: `Replied within ${r.day} days`, rate: r.rate })),
    ];
    body = (
      <>
        <section aria-labelledby="review-applications" className="flex flex-col gap-3">
          <h2 id="review-applications" className="text-h2 font-semibold">
            Your applications
          </h2>
          <p>
            {count(data.applied, "application", "applications")} sent ·{" "}
            {count(data.saved, "job", "jobs")} saved
          </p>
          <ul aria-label="Where your applications are now" className="flex max-w-sm flex-col">
            {data.stages
              .filter((s) => s.count > 0)
              .map((s) => (
                <li key={s.stage} className="flex justify-between border-b border-line py-1.5">
                  <span>{STAGE_LABELS[s.stage]}</span>
                  <span className="font-medium">{s.count}</span>
                </li>
              ))}
          </ul>
        </section>
        <section aria-labelledby="review-rates" className="flex flex-col gap-3">
          <h2 id="review-rates" className="text-h2 font-semibold">
            How often it works
          </h2>
          <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-[auto_1fr]">
            {rates.map(({ label, rate }) => (
              <div key={label} className="contents">
                <dt className="text-muted">{label}</dt>
                <RateValue rate={rate} />
              </div>
            ))}
          </dl>
          <p>
            Typical wait for a first reply:{" "}
            {median === null
              ? `not enough data yet (${count(data.timed_replies, "reply", "replies")})`
              : `${count(median, "day", "days")} (half of ${count(data.timed_replies, "reply", "replies")} came in ${count(median, "day", "days")} or less)`}
            .
          </p>
          {data.applied_to_reply.maturity === "still_open" && (
            <p className="text-small text-muted">
              Some applications are recent, so more answers may still come.
            </p>
          )}
        </section>
      </>
    );
  }

  return (
    <div className="flex max-w-3xl flex-col gap-8">
      <fieldset className="flex gap-1.5">
        <legend className="sr-only">Period</legend>
        {PERIODS.map((p) => (
          <Chip kind="choice" key={p} selected={p === days} onClick={() => choose(p)}>
            {p} days
          </Chip>
        ))}
      </fieldset>
      {body}
      <SignalOutcomes days={days} />
      <WhatIf />
      <SkillReturn />
      <ChannelShares />
      <CareerPaths />
      <BridgeWork />
    </div>
  );
}
