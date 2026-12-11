import { ApiError, useCaptureJob } from "@careeros/api-client";
import { type FormEvent, useId, useRef, useState } from "react";
import { Link } from "react-router";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { SaveButton } from "./save-button";

const ERRORS: Record<string, string> = {
  page_not_readable: "We could not read that page. Paste the job text instead.",
  url_not_allowed: "That link cannot be used. Use a public web address.",
  rate_limited: "You added many jobs this hour. Wait a bit, then try again.",
};

function linkProblem(link: string): string | null {
  if (!link) return "Paste the job's link.";
  try {
    if (["https:", "http:"].includes(new URL(link).protocol)) return null;
  } catch {
    // Not a link at all: the same message as a wrong kind of link.
  }
  return "Use a link that starts with https:// or http://.";
}

const field = "rounded-2xl border border-line-strong bg-page px-4 py-2";

/** A button that opens the Add a job dialog: paste a link and the job's text, then save it. */
export function AddJob() {
  const dialog = useRef<HTMLDialogElement>(null);
  const form = useRef<HTMLFormElement>(null);
  const id = useId();
  const [problem, setProblem] = useState<string | null>(null);
  const capture = useCaptureJob();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const url = String(data.get("url")).trim();
    const text = String(data.get("text")).trim();
    const found = linkProblem(url);
    setProblem(found);
    if (!found) capture.mutate({ data: text ? { url, text } : { url } });
  }

  const job = capture.data;
  const failed =
    capture.error &&
    ((capture.error instanceof ApiError && ERRORS[capture.error.code]) ||
      "The job could not be added. Try again.");

  return (
    <>
      <SecondaryButton onClick={() => dialog.current?.showModal()}>Add a job</SecondaryButton>
      <dialog
        ref={dialog}
        aria-labelledby={`${id}-title`}
        onClose={() => {
          form.current?.reset();
          setProblem(null);
          capture.reset();
        }}
        className="mx-auto mt-[12vh] w-[min(36rem,calc(100%-2rem))] rounded-card border border-line bg-surface p-6 text-ink backdrop:bg-ink/40"
      >
        <h2 id={`${id}-title`} className="text-h2 font-semibold">
          Add a job
        </h2>
        <p className="mb-4 text-small text-muted">
          Found a job somewhere else? Paste its link and its text. Only you see it.
        </p>
        <form ref={form} noValidate onSubmit={submit} className="flex flex-col gap-3">
          <label htmlFor={`${id}-url`} className="font-medium">
            Job link
          </label>
          <input
            id={`${id}-url`}
            name="url"
            type="url"
            maxLength={2048}
            autoComplete="off"
            aria-invalid={problem ? true : undefined}
            aria-describedby={problem ? `${id}-problem` : undefined}
            className={field}
          />
          {problem && (
            <p id={`${id}-problem`} className="text-small text-danger">
              {problem}
            </p>
          )}
          <label htmlFor={`${id}-text`} className="font-medium">
            Job text (optional, but we need it for most pages)
          </label>
          <textarea
            id={`${id}-text`}
            name="text"
            rows={6}
            maxLength={200_000}
            placeholder="Copy the whole posting. The first line becomes the title."
            className={field}
          />
          {failed && (
            <p role="alert" className="text-danger">
              {failed}
            </p>
          )}
          {job && (
            <output className="flex flex-wrap items-center gap-3">
              <span>Added.</span>
              <Link to={`/jobs/${job.id}`} className="font-medium text-primary underline">
                Open <bdi>{job.title}</bdi>
              </Link>
              <SaveButton job={job} />
            </output>
          )}
          <div className="flex flex-wrap justify-end gap-2 pt-2">
            <SecondaryButton onClick={() => dialog.current?.close()}>Close</SecondaryButton>
            <PrimaryButton type="submit" disabled={capture.isPending}>
              {capture.isPending ? "Adding…" : "Add job"}
            </PrimaryButton>
          </div>
        </form>
      </dialog>
    </>
  );
}
