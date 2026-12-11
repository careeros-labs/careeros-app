import {
  ApiError,
  type TailorInStrength,
  type TaskOut,
  TaskOutState,
  tailorResume,
  useGetTask,
  useListJobResumePins,
  useListResumes,
} from "@careeros/api-client";
import { useMutation } from "@tanstack/react-query";
import { type ReactNode, useId, useRef, useState } from "react";
import { Link } from "react-router";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { LIVE_CHECK_MS, useLiveOpen } from "../../lib/live-events";
import { LoadError } from "../../lib/load-error";
import { DocumentView, focusOnArrival } from "./tailor-document";

const TASK_FAILED: Record<string, string> = {
  ai_output_invalid: "The AI answer could not be used, so nothing was changed.",
  local_ai_invalid: "Local AI could not produce a valid answer, so nothing was changed.",
  local_ai_unreachable: "The free model on this Mac did not answer. Is Ollama running?",
  upstream_unavailable: "The AI service did not answer. Try again in a few minutes.",
};

function resetsAt(details: unknown): string | undefined {
  if (typeof details !== "object" || details === null || !("resets_at" in details)) return;
  return typeof details.resets_at === "string" ? details.resets_at : undefined;
}

function startProblem(error: unknown): { text: string; retry: boolean } {
  if (!(error instanceof ApiError)) return { text: "Could not start. Try again.", retry: true };
  if (error.code === "not_configured")
    return { text: "Add the AI key to turn this on.", retry: false };
  if (error.status === 404) return { text: "Not found.", retry: false };
  if (error.code === "not_built") return { text: "Not built yet.", retry: false };
  if (error.code === "usage_limit_reached") {
    const resets = resetsAt(error.details);
    const when =
      resets &&
      new Date(resets).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" });
    const text = `Daily limit reached. ${when ? `Try again after ${when}.` : "Try again tomorrow."}`;
    return { text, retry: false };
  }
  return { text: "Could not start. Try again.", retry: true };
}

const ENDED: TaskOut["state"][] = [
  TaskOutState.succeeded,
  TaskOutState.failed,
  TaskOutState.cancelled,
];
const done = (task?: TaskOut) => task && ENDED.includes(task.state);

// Ask often at first, then less: 0.5 s, 0.75 s, 1.1 s … up to 5 s between asks.
const pollDelay = (asked: number) => Math.min(500 * 1.5 ** asked, 5000);

function Progress({ task, onRetry }: { task?: TaskOut; onRetry?: () => void }) {
  if (onRetry) {
    const text =
      (task?.error && TASK_FAILED[task.error.code]) ??
      (task ? "Tailoring did not finish." : "We lost track of this tailoring.");
    return (
      <p role="alert" className="flex flex-wrap items-center gap-2">
        {text}
        <SecondaryButton ref={focusOnArrival} onClick={onRetry}>
          Try again
        </SecondaryButton>
      </p>
    );
  }
  return (
    <div className="flex flex-col gap-2">
      <output tabIndex={-1} ref={focusOnArrival} className="block">
        {task?.step ?? "Starting…"}
      </output>
      <progress
        aria-label="Tailoring progress"
        max={100}
        value={task?.progress ?? 0}
        className="w-full"
      />
    </div>
  );
}

type Strength = TailorInStrength | "off";

// CO-TLR-06. Off is decided here: no call is made, so nothing on the server changes.
const STRENGTHS: { value: Strength; name: string; what: string; example: string }[] = [
  {
    value: "off",
    name: "Off",
    what: "use my resume as it is",
    example: "Your resume stays word for word.",
  },
  {
    value: "honest",
    name: "Honest",
    what: "rewords your own lines to show how you used the job's skills",
    example: "“Built pipelines in Python and Spark” becomes “Built Spark pipelines in Python”.",
  },
  {
    value: "strong",
    name: "Strong",
    what: "also reorders your lines and rewrites more",
    example: "The same, and your Spark line moves to the top.",
  },
];

function StrengthChoice({ value, onChange }: { value: Strength; onChange: (s: Strength) => void }) {
  const id = useId();
  return (
    <div role="radiogroup" aria-labelledby={id} className="mb-3 flex flex-col gap-1">
      <p id={id} className="font-medium">
        How much to change
      </p>
      {STRENGTHS.map((s) => (
        <label key={s.value} className="flex items-center gap-2">
          <input
            type="radio"
            name={`${id}-strength`}
            value={s.value}
            checked={value === s.value}
            onChange={() => onChange(s.value)}
          />
          <span>
            <span className="font-medium">{s.name}</span> · {s.what}
            <span className="block text-small text-muted">Example: {s.example}</span>
          </span>
        </label>
      ))}
      <p className="text-small text-muted">Never adds a skill you have no proof for.</p>
    </div>
  );
}

/** "Pinned for Example Bank": the version the person chose for this company or end client. */
function PinnedHint({ jobId }: { jobId: string }) {
  const pins = useListJobResumePins(jobId);
  return pins.data?.map((pin) => (
    <p key={pin.on} className="mb-3 rounded-lg bg-primary-soft p-3">
      Pinned for {pin.name}:{" "}
      <Link to={`/me/versions/${pin.document_id}/print`} className="font-medium underline">
        use it
      </Link>{" "}
      or tailor again.
    </p>
  ));
}

/** "Tailor my resume": starts a draft, shows its progress, then the draft itself. */
export function TailorSection({ jobId }: { jobId: string }) {
  const resumes = useListResumes();
  const [picked, setPicked] = useState<string>();
  const [strength, setStrength] = useState<Strength>("honest");
  // One key per click intent: a second click while the first is on its way repeats the same request.
  const key = useRef<string | null>(null);
  const start = useMutation({
    mutationFn: ({ resumeId, level }: { resumeId: string; level: TailorInStrength }) =>
      tailorResume(
        jobId,
        { resume_id: resumeId, strength: level },
        { headers: { "Idempotency-Key": (key.current ??= crypto.randomUUID()) } },
      ),
    onSettled: () => {
      key.current = null;
    },
  });

  const live = useLiveOpen();
  // Stops by itself when the task ends or this section leaves the page. While the live stream is
  // open, its task.done event refreshes the task, so a slow check is only a safety net.
  const task = useGetTask(start.data?.task_id ?? "", {
    query: {
      enabled: Boolean(start.data),
      refetchInterval: (query) =>
        done(query.state.data) || query.state.error
          ? false
          : live
            ? LIVE_CHECK_MS
            : pollDelay(query.state.dataUpdateCount),
    },
  });

  if (resumes.isPending) return <Box>Loading your resumes…</Box>;
  if (!resumes.data)
    return (
      <Box>
        <LoadError
          what="Your resumes"
          error={resumes.error}
          onRetry={() => void resumes.refetch()}
        />
      </Box>
    );
  const newestFirst = resumes.data.toSorted((a, b) => b.created_at.localeCompare(a.created_at));
  const resumeId = picked ?? newestFirst[0]?.id;
  const begin = () => {
    if (resumeId && strength !== "off" && !start.isPending)
      start.mutate({ resumeId, level: strength });
  };
  const problem = start.isError ? startProblem(start.error) : null;
  const documentId =
    task.data?.state === TaskOutState.succeeded ? task.data.result?.split("/").pop() : undefined;
  const failed = task.isError || (done(task.data) && !documentId);

  let body;
  if (documentId) body = <DocumentView documentId={documentId} />;
  else if (start.data)
    body = (
      <Progress
        task={task.data}
        onRetry={
          failed
            ? () => {
                start.reset();
                begin();
              }
            : undefined
        }
      />
    );
  else if (!resumeId)
    body = (
      <p className="text-muted">
        <Link to="/me" className="text-primary underline">
          Add a resume
        </Link>{" "}
        to tailor it to this job.
      </p>
    );
  else
    body = (
      <>
        <PinnedHint jobId={jobId} />
        <StrengthChoice value={strength} onChange={setStrength} />
        <div className="flex flex-wrap items-end gap-3">
          {newestFirst.length > 1 && (
            <label className="flex flex-col gap-1 text-small">
              Resume
              <select
                value={resumeId}
                onChange={(e) => setPicked(e.target.value)}
                className="min-h-11 rounded-lg border border-line-strong bg-surface px-2 md:min-h-9"
              >
                {newestFirst.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.filename}
                  </option>
                ))}
              </select>
            </label>
          )}
          {strength === "off" ? (
            <p>
              Off: nothing is tailored and nothing is changed. Your resume is used as you uploaded
              it.
            </p>
          ) : problem && !problem.retry ? null : (
            <PrimaryButton onClick={begin} busy={start.isPending}>
              Tailor my resume
            </PrimaryButton>
          )}
          {problem && (
            <p role="alert" className="basis-full">
              {problem.text}
            </p>
          )}
        </div>
      </>
    );

  return <Box>{body}</Box>;
}

function Box({ children }: { children: ReactNode }) {
  return (
    <section aria-labelledby="tailor-heading" className="rounded-card border border-line p-4">
      <h3 id="tailor-heading" className="mb-2 font-semibold">
        Tailored resume
      </h3>
      {children}
    </section>
  );
}
