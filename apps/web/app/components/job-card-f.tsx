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
  application?: "prepared" | "applied" | "not_selected";
};

const APPLICATION_WORD = {
  prepared: "Application prepared",
  applied: "Applied",
  not_selected: "Not selected",
};

const TAG_STYLE: Record<FoundationJob["taxTag"], string> = {
  C2C: "text-tag-c2c bg-tag-c2c-bg",
  W2: "text-tag-w2 bg-tag-w2-bg",
  "1099": "text-tag-1099 bg-tag-1099-bg",
  "Full-time": "text-ink bg-soft",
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
  const stateWord = job.application ? APPLICATION_WORD[job.application] : undefined;
  const settled = job.application === "applied" || job.application === "not_selected";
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
        <span
          className={`rounded-full border border-solid border-line-strong px-2 text-small font-semibold ${TAG_STYLE[job.taxTag]}`}
        >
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
      {/* No score when the job is closed to the person or already has an application state. */}
      <p>
        <span aria-hidden="true">{closed || stateWord ? "— " : ""}</span>
        {closed ? (
          "Not open to you"
        ) : stateWord ? (
          <span className="font-semibold">{stateWord}</span>
        ) : job.match ? (
          `${job.match.score} · ${job.match.word} · estimate`
        ) : (
          "Add skills to see your match"
        )}
      </p>
      {closed && <p className="font-semibold">{`Not open to you: “${job.closedReason}”`}</p>}
      <div className="flex flex-wrap gap-2">
        {!settled && (
          <>
            <SecondaryButton disabled={closed} onClick={act("Saved", onSave)}>
              Save
            </SecondaryButton>
            <SecondaryButton disabled={closed} onClick={act("Passed", onPass)}>
              Pass
            </SecondaryButton>
          </>
        )}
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
