import { type JobDetail, getGetJobQueryOptions } from "@careeros/api-client";
import { useQueries } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { Link, useSearchParams } from "react-router";

import { LoadError } from "../../lib/load-error";
import {
  CITIZENSHIP_LABELS,
  CLEARANCE_LABELS,
  EMPLOYMENT_LABELS,
  SPONSORSHIP_LABELS,
  TAX_TERM_LABELS,
} from "../../lib/job-labels";
import { STAGE_LABELS } from "../../lib/stages";
import { PageHeader } from "../../shell/page-header";
import { MIN_COMPARE, readPicked, writePicked } from "./compare";
import { fitText, payLine, seenText, shownFit } from "./format";
import { CompanyLine, PreferencesHint, placeLine } from "./job-facts";

const KEY = "ids";

/** The value, then the posting's own words when it gave them; "Not stated" is never guessed. */
function Fact({ value, quote }: { value: ReactNode; quote?: string | null }) {
  if (!value) return <span className="text-muted">Not stated</span>;
  return (
    <>
      <span className="font-medium">{value}</span>
      {quote && (
        <span className="block text-small text-muted">
          From the posting: “<bdi>{quote}</bdi>”
        </span>
      )}
    </>
  );
}

/** Citizenship, sponsorship and clearance when the posting states them, each with its words. */
function WorkAuthorizationCell({ job }: { job: JobDetail }) {
  const { citizenship, sponsorship, clearance } = job.work_authorization;
  const stated = [
    citizenship.value && { text: CITIZENSHIP_LABELS[citizenship.value], quote: citizenship.quote },
    sponsorship.value && { text: SPONSORSHIP_LABELS[sponsorship.value], quote: sponsorship.quote },
    clearance.value && { text: CLEARANCE_LABELS[clearance.value], quote: clearance.quote },
  ].filter((fact) => !!fact);
  if (!stated.length) return <Fact value={null} />;
  return (
    <ul className="flex flex-col gap-1">
      {stated.map((fact) => (
        <li key={fact.text}>
          <Fact value={fact.text} quote={fact.quote} />
        </li>
      ))}
    </ul>
  );
}

function rows(now: Date): [string, (job: JobDetail) => ReactNode][] {
  return [
    ["Company", (job) => <CompanyLine job={job} />],
    ["Place", (job) => <Fact value={placeLine(job)} />],
    [
      "Job type",
      (job) => (
        <Fact
          value={job.employment_type.value?.map((t) => EMPLOYMENT_LABELS[t]).join(", ")}
          quote={job.employment_type.quote}
        />
      ),
    ],
    [
      "Tax terms",
      (job) => (
        <Fact
          value={job.tax_terms.value?.map((t) => TAX_TERM_LABELS[t]).join(", ")}
          quote={job.tax_terms.quote}
        />
      ),
    ],
    ["Pay", (job) => <Fact value={payLine(job.pay)} quote={job.pay?.quote} />],
    ["Posted", (job) => seenText(job, now)],
    [
      "Fit",
      (job) => {
        const fit = shownFit(job);
        return fit ? (
          <>
            <span className="font-medium">{fitText(fit)}</span>
            <ul className="mt-1 text-small">
              {fit.reasons.map((r) => (
                <li key={r.fact + r.text}>{r.text}</li>
              ))}
            </ul>
          </>
        ) : job.open_to_you?.state === "not_open" ? (
          <PreferencesHint job={job} />
        ) : (
          <Link to="/me" className="text-primary underline">
            Set your preferences to see fit
          </Link>
        );
      },
    ],
    ["Work authorization", (job) => <WorkAuthorizationCell job={job} />],
    [
      "Warnings",
      (job) =>
        job.quality_flags.length ? (
          <ul className="text-small">
            {job.quality_flags.map((f, i) => (
              <li key={`${f.code}-${i}`}>
                {f.level === "high" ? "Be careful" : "Check"}: {f.reason}
              </li>
            ))}
          </ul>
        ) : (
          <span className="text-muted">None found</span>
        ),
    ],
    [
      "Your stage",
      (job) => (job.my_application ? STAGE_LABELS[job.my_application.stage] : "Not saved"),
    ],
  ];
}

export function ComparePage() {
  const [url, setUrl] = useSearchParams();
  const [now] = useState(() => new Date());
  const ids = readPicked(url, KEY);
  const jobs = useQueries({
    queries: ids.map((id) => getGetJobQueryOptions(id)),
  });

  let body;
  if (ids.length < MIN_COMPARE) {
    body = (
      <p>
        Pick 2 to 4 jobs on{" "}
        <Link to="/jobs" className="text-primary underline">
          Jobs
        </Link>{" "}
        to compare them here.
      </p>
    );
  } else if (jobs.some((j) => j.isPending)) {
    body = <p className="text-muted">Loading the jobs…</p>;
  } else if (jobs.some((j) => j.isError)) {
    const failed = jobs.find((j) => j.isError);
    body = (
      <LoadError
        what="These jobs"
        error={failed?.error}
        onRetry={() => jobs.forEach((j) => j.isError && void j.refetch())}
      />
    );
  } else {
    const loaded = jobs.map((j) => j.data!);
    body = (
      <div className="overflow-x-auto">
        <table className="w-full min-w-[40rem] table-fixed border-collapse text-left align-top">
          <caption className="sr-only">The picked jobs side by side</caption>
          <thead>
            <tr>
              <th scope="col" className="w-32">
                <span className="sr-only">Fact</span>
              </th>
              {loaded.map((job) => (
                <th key={job.id} scope="col" className="p-2 align-top">
                  <Link to={`/jobs/${job.id}`} className="font-semibold text-primary underline">
                    <bdi>{job.title}</bdi>
                  </Link>
                  <button
                    type="button"
                    aria-label={`Remove ${job.title} from the comparison`}
                    onClick={() =>
                      setUrl(
                        writePicked(
                          ids.filter((id) => id !== job.id),
                          url,
                          KEY,
                        ),
                      )
                    }
                    className="mt-1 flex min-h-8 items-center text-small font-normal underline"
                  >
                    Remove
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows(now).map(([name, cell]) => (
              <tr key={name} className="border-t border-line">
                <th scope="row" className="p-2 align-top text-small text-muted">
                  {name}
                </th>
                {loaded.map((job) => (
                  <td key={job.id} className="p-2 align-top">
                    {cell(job)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  return (
    <>
      <PageHeader
        title="Compare jobs"
        purpose="Only what the postings say. “Not stated” means the posting does not say it."
      />
      <Link to="/jobs" className="mb-4 inline-block text-primary underline">
        Back to Jobs
      </Link>
      {body}
    </>
  );
}
