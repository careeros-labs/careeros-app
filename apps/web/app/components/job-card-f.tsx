import { useState } from "react";

import { SecondaryButton } from "./button";
import { TruthTag } from "./truth-tag";
import { UndoToast } from "./undo-toast";

export type FoundationJob = {
  title: string;
  company: string;
  employerType: "employer" | "agency";
  cities: string[];
  taxTag: "C2C" | "W2" | "1099" | "Full-time";
  pay?: { text: string; source: string };
  freshness: string;
  match?: { score: number; word: string };
  /** Why this job is not open to the person: a quote from the posting. */
  closedReason?: string;
};

/** The foundation job card. Save and Pass work in place and show an Undo; nothing here opens another page. */
export function FoundationJobCard({
  job,
  onSave,
  onPass,
  onDetails,
}: {
  job: FoundationJob;
  onSave?: () => void;
  onPass?: () => void;
  onDetails?: () => void;
}) {
  const [done, setDone] = useState<"Saved" | "Passed">();
  const closed = job.closedReason !== undefined;
  const [first, ...rest] = job.cities;
  const act = (what: "Saved" | "Passed", cb?: () => void) => () => {
    setDone(what);
    cb?.();
  };
  return (
    <article
      className={`grid gap-2 rounded-2xl border border-line bg-surface p-4 text-body text-ink ${closed ? "opacity-70" : ""}`}
    >
      <h3 className="text-h2 font-semibold">{job.title}</h3>
      <p className="text-muted">
        {job.company} ·{" "}
        <span>{job.employerType === "agency" ? "Staffing agency" : "Direct employer"}</span>
      </p>
      <p>{rest.length ? `${first} +${rest.length} more` : first}</p>
      <p className="flex flex-wrap items-center gap-2">
        <span className="rounded-full border border-solid border-line-strong px-2 text-small font-semibold">
          {job.taxTag}
        </span>
        {job.pay ? (
          <>
            <span>{job.pay.text}</span>
            <TruthTag kind="fact" source={job.pay.source} />
          </>
        ) : (
          <span className="text-muted">Pay not stated</span>
        )}
      </p>
      <p className="text-muted">{job.freshness}</p>
      <p>
        {job.match
          ? `${job.match.score} · ${job.match.word} · estimate`
          : "Add skills to see your match"}
      </p>
      {closed && <p className="font-semibold">{`Not open to you: “${job.closedReason}”`}</p>}
      <div className="flex flex-wrap gap-2">
        <SecondaryButton disabled={closed} onClick={act("Saved", onSave)}>
          Save
        </SecondaryButton>
        <SecondaryButton disabled={closed} onClick={act("Passed", onPass)}>
          Pass
        </SecondaryButton>
        <SecondaryButton onClick={onDetails}>Details</SecondaryButton>
      </div>
      {done && (
        <UndoToast
          message={done}
          onUndo={() => setDone(undefined)}
          onExpire={() => setDone(undefined)}
        />
      )}
    </article>
  );
}
