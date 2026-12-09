import { useCheckLinkedIn } from "@careeros/api-client";
import { type FormEvent, useId, useState } from "react";

import { SecondaryButton } from "../../components/button";

/** Paste LinkedIn text; see where it differs from your resume. Rules only; nothing is stored. */
export function LinkedInCheck() {
  const id = useId();
  const [text, setText] = useState("");
  const [problem, setProblem] = useState("");
  const check = useCheckLinkedIn();

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!text.trim()) return setProblem("Paste your LinkedIn text first.");
    setProblem("");
    check.mutate({ data: { text } });
  }

  const result = check.data;
  let found = null;
  if (result && result.linkedin_roles === 0) {
    found = (
      <p>
        No jobs with dates could be read from that text. Paste your Experience part, with each
        job&apos;s dates.
      </p>
    );
  } else if (result && result.resume_roles === 0) {
    found = <p>Upload a resume with an Experience section first; then the two can be compared.</p>;
  } else if (result && result.mismatches.length === 0) {
    found = <p>No differences found between LinkedIn and your resume.</p>;
  } else if (result) {
    found = (
      <ul aria-label="Differences" className="list-disc pl-5">
        {result.mismatches.map((line) => (
          <li key={line}>
            <bdi>{line}</bdi>
          </li>
        ))}
      </ul>
    );
  }

  return (
    <section aria-labelledby={id} className="flex flex-col gap-3">
      <h2 id={id} className="text-h2 font-semibold">
        Does LinkedIn match your resume?
      </h2>
      <form onSubmit={submit} noValidate className="flex flex-col gap-2">
        <label className="flex flex-col gap-1">
          Your LinkedIn About and Experience text
          <textarea
            value={text}
            maxLength={20000}
            rows={6}
            onChange={(e) => setText(e.target.value)}
            className="rounded-2xl border border-line-strong bg-surface p-2"
          />
        </label>
        <div>
          <SecondaryButton type="submit" disabled={check.isPending}>
            Check
          </SecondaryButton>
        </div>
        <p role="alert" className="text-danger">
          {problem || (check.isError ? "The check did not work. Try again." : "")}
        </p>
      </form>
      {found}
      {result && <p className="text-small text-muted">{result.note}</p>}
    </section>
  );
}
