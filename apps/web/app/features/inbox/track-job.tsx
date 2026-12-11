import {
  ApiError,
  type JobCard,
  type MailMessageOut,
  type MailTrackOut,
  trackMailJob,
  untrackMailJob,
} from "@careeros/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { TAX_TERM_LABELS, WORKPLACE_LABELS } from "../../lib/job-labels";
import { STAGE_LABELS } from "../../lib/stages";
import { formatPay } from "../jobs/format";
import { refreshMail } from "./suggestion-row";

const OUTCOME_WORDS: Record<MailTrackOut["outcome"], string> = {
  tracked: "Saved as",
  already_linked: "This mail was already linked. It is at",
  had_application: "You already track this job, so this mail is linked to it. It is at",
  same_opening:
    "You already track this same opening (same title, client and length), so this mail is linked to it and no copy was made. It is at",
};

/** Each fact the mail stated, with the mail's own words; one it did not state stays empty. */
export function trackedRows(job: JobCard): [string, string | null, string | null][] {
  const terms = (job.tax_terms.value ?? []).map((t) => TAX_TERM_LABELS[t]).join(" or ");
  const hasPay = Boolean(job.pay?.min || job.pay?.max);
  return [
    ["Job", job.title, null],
    ["End client", job.end_client.value ?? null, job.end_client.quote ?? null],
    ["Rate", hasPay ? formatPay(job.pay) : null, job.pay?.quote ?? null],
    ["Tax terms", terms || null, job.tax_terms.quote ?? null],
    ["Location", job.locations.join(" · ") || null, null],
    [
      "Work mode",
      job.workplace ? WORKPLACE_LABELS[job.workplace] : null,
      job.workplace_quote ?? null,
    ],
  ];
}

function TrackedFacts({ job }: { job: JobCard }) {
  return (
    <dl aria-label="Job read from the mail" className="flex flex-col">
      {trackedRows(job).map(([label, value, quote]) => (
        <div
          key={label}
          className="grid grid-cols-[6rem_minmax(0,1fr)] items-baseline gap-x-3 border-t border-line py-2 first:border-t-0"
        >
          <dt className="text-small text-muted">{label}</dt>
          <dd>
            {value === null ? (
              <span className="text-muted">Not stated in the mail</span>
            ) : (
              <>
                <bdi className="font-semibold">{value}</bdi>
                <span className="block text-small text-muted">
                  Read from the mail
                  {quote ? (
                    <>
                      : “<bdi>{quote}</bdi>”
                    </>
                  ) : null}
                </span>
              </>
            )}
          </dd>
        </div>
      ))}
    </dl>
  );
}

/** One click: the job in this vendor mail becomes an application and the mail is linked to it. */
export function TrackJob({ mail }: { mail: MailMessageOut }) {
  const queryClient = useQueryClient();
  const [tracked, setTracked] = useState<MailTrackOut | null>(null);
  const track = useMutation({
    mutationFn: () => trackMailJob(mail.id),
    onSuccess: (result) => {
      setTracked(result);
      refreshMail(queryClient);
    },
  });
  const undo = useMutation({
    mutationFn: () => untrackMailJob(mail.id),
    onSuccess: () => {
      setTracked(null);
      track.reset();
      refreshMail(queryClient);
    },
  });

  if (tracked) {
    return (
      <output aria-label="Tracked" className="flex flex-col gap-2 rounded-card bg-soft p-4">
        <p className="font-semibold">Tracked</p>
        <p>
          {OUTCOME_WORDS[tracked.outcome]} {STAGE_LABELS[tracked.application.stage]}.
        </p>
        <TrackedFacts job={tracked.job} />
        <div className="flex flex-wrap gap-2">
          <Link
            to="/applications"
            className="btn-main inline-flex min-h-11 items-center justify-center rounded-full px-4 font-medium md:min-h-9"
          >
            Open application
          </Link>
          <SecondaryButton busy={undo.isPending} onClick={() => undo.mutate()}>
            Undo
          </SecondaryButton>
        </div>
        {undo.error && (
          <p role="alert" className="text-small">
            {undo.error instanceof ApiError && undo.error.code === "application_has_history"
              ? "This application has moved on since, so it stays. Unlink the mail below if you want."
              : "Undo did not work. Try again."}
          </p>
        )}
      </output>
    );
  }
  if (mail.application) {
    return (
      <Link
        to="/applications"
        className="btn-main inline-flex min-h-11 items-center justify-center rounded-full px-4 font-medium md:min-h-9"
      >
        Open application
      </Link>
    );
  }
  const noJob = track.error instanceof ApiError && track.error.code === "mail_has_no_job";
  return (
    <>
      <PrimaryButton busy={track.isPending} onClick={() => track.mutate()}>
        {track.isPending ? "Tracking…" : "Track this job"}
      </PrimaryButton>
      {track.error && (
        <p role="alert" className="basis-full text-small">
          {noJob ? (
            <>
              CareerOS could not read a job in this mail.{" "}
              <Link to="/jobs/paste" className="underline">
                Paste the job instead
              </Link>
              .
            </>
          ) : (
            "That did not work. Try again."
          )}
        </p>
      )}
    </>
  );
}
