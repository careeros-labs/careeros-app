import { ApiError, usePasteJob } from "@careeros/api-client";
import { type FormEvent, useState } from "react";
import { Link } from "react-router";

import { PrimaryButton } from "../../components/button";
import { PageHeader } from "../../shell/page-header";
import { serverReason } from "../../lib/server-reason";

const FROM = [
  ["telegram", "Telegram"],
  ["whatsapp", "WhatsApp"],
  ["other", "Somewhere else"],
] as const;
type From = (typeof FROM)[number][0];

const NO_JOB =
  "No job could be read from that text. Paste the post with its role, and its rate, client or duration.";

/** C8: a job post copied from a group becomes a private job; links in it are never opened. */
export function PastePage() {
  const [text, setText] = useState("");
  const [from, setFrom] = useState<From>("telegram");
  const [problem, setProblem] = useState("");
  const save = usePasteJob();

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!text.trim()) return setProblem("Paste the post first.");
    setProblem("");
    save.mutate({ data: { text, from } });
  }

  const failure =
    save.error instanceof ApiError && save.error.code === "no_job_found"
      ? NO_JOB
      : save.isError
        ? serverReason(save.error, "The post could not be saved. Try again.")
        : "";

  return (
    <>
      <PageHeader
        title="Paste a job post"
        purpose="A post copied from a Telegram or WhatsApp group becomes a private job that only your workspace sees. Links in it are never opened. A job email works too: paste its text and choose Somewhere else."
      />
      <form onSubmit={submit} noValidate className="flex max-w-2xl flex-col gap-3">
        <label className="flex flex-col gap-1">
          The post, as you copied it
          <textarea
            value={text}
            rows={10}
            maxLength={20000}
            onChange={(e) => setText(e.target.value)}
            className="rounded-2xl border border-line-strong bg-surface p-2"
          />
        </label>
        <label className="flex flex-col gap-1">
          Copied from
          <select
            value={from}
            onChange={(e) => setFrom(FROM.find(([v]) => v === e.target.value)?.[0] ?? "other")}
            className="min-h-11 w-fit rounded-full border border-line-strong bg-surface px-3"
          >
            {FROM.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <div>
          <PrimaryButton type="submit" busy={save.isPending}>
            Save as a private job
          </PrimaryButton>
        </div>
        <p role="alert" className="text-danger">
          {problem || failure}
        </p>
      </form>
      {save.data && (
        <p className="mt-4">
          {save.data.created ? "Saved as a private job. " : "You saved this post before. "}
          <Link to={`/jobs/${save.data.job_id}`} className="font-medium text-primary underline">
            Open {save.data.title}
          </Link>
        </p>
      )}
    </>
  );
}
