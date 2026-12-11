import {
  ApiError,
  type ResumeOut,
  type ResumeDateCheck,
  type ResumeWarning,
  getListResumeDateChecksQueryKey,
  getListResumeWarningsQueryKey,
  getListResumesQueryKey,
  useGetResumeLines,
  useListResumeDateChecks,
  useListResumeWarnings,
  useListResumes,
  useUploadResume,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useSearchParams } from "react-router";

import { SecondaryButton } from "../../components/button";
import { ContractEntries } from "./contract-entries";
import { ResumeFacts } from "./resume-facts";

// Same limit and types as the API; checked here first so a wrong file never travels.
const MAX_BYTES = 10 * 1024 * 1024;
const TYPES = {
  "application/pdf": ".pdf",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
};
const TOO_BIG = "This file is bigger than 10 MB. Save a smaller copy and try again.";
const WRONG_TYPE = "We can read PDF and Word (.docx) files only.";
const TOO_COMPLEX =
  "This file is too complex for us to read. Save it as a simpler PDF or DOCX and upload again.";
const SCANNED = "This PDF is a scanned image. We can't read its text.";
const HIDDEN =
  "Hidden text found: recruiters and screening tools treat this as a red flag. Remove it in your file and upload again.";
const DATES =
  "Dates differ between your files. A recruiter who sees both may doubt them. Make them match in your file and upload again.";

// Only warnings: nothing is blocked, and there is no dismiss button; fixing the file is the way.
function Warnings({ title, items }: { title: string; items: ResumeWarning[] }) {
  if (items.length === 0) return null;
  return (
    <div className="flex flex-col gap-1 text-small text-warn">
      <p>{title}</p>
      <ul className="list-disc pl-5">
        {items.map((w) => (
          <li key={w.message}>{w.message}</li>
        ))}
      </ul>
    </div>
  );
}

// CO-PARSE-04: notes, not errors. Overlaps and breaks are often right, so the tone stays calm.
function DateChecks({ items, more }: { items: ResumeDateCheck[]; more: number }) {
  if (items.length === 0) return null;
  return (
    <div id="resume-date-checks" className="flex flex-col gap-1 text-small">
      <p className="font-semibold">Dates to check in your newest file (only you see these notes)</p>
      <ul className="list-disc pl-5">
        {items.map((c) => (
          <li key={`${c.kind} ${c.lines.join(" ")}`}>
            {c.message}{" "}
            <span className="text-muted">
              ({c.lines.length > 1 ? "lines" : "line"} {c.lines.join(" and ")})
            </span>
          </li>
        ))}
      </ul>
      {more > 0 && <p className="text-muted">And {more} more like these.</p>}
    </div>
  );
}

function fileProblem(file: File): string | null {
  if (file.size > MAX_BYTES) return TOO_BIG;
  const name = file.name.toLowerCase();
  const typeOk = Object.hasOwn(TYPES, file.type);
  const extensionOk = Object.values(TYPES).some((ext) => name.endsWith(ext));
  return typeOk || extensionOk ? null : WRONG_TYPE;
}

function uploadProblem(error: unknown): string {
  if (error instanceof ApiError && error.status === 413) return TOO_BIG;
  if (error instanceof ApiError && error.status === 415) {
    const reason = (error.details as { reason?: string } | undefined)?.reason;
    return reason === "too complex to read" ? TOO_COMPLEX : WRONG_TYPE;
  }
  return "Could not upload. Try again.";
}

const size = new Intl.NumberFormat("en", {
  style: "unit",
  unit: "kilobyte",
  maximumFractionDigits: 0,
});

function ResumeLines({ resume }: { resume: ResumeOut }) {
  const lines = useGetResumeLines(resume.id);
  if (lines.isPending) return <p className="text-muted">Loading the lines…</p>;
  if (lines.isError) {
    return (
      <p role="alert">
        The lines could not be loaded.{" "}
        <button type="button" onClick={() => void lines.refetch()} className="underline">
          Try again
        </button>
      </p>
    );
  }
  // Each line keeps its number, so later steps can point to "line 12" as proof.
  return (
    <ol
      aria-label={`Lines of ${resume.filename}`}
      className="list-decimal rounded-2xl bg-soft py-3 pr-4 pl-12 text-small marker:text-muted"
    >
      {lines.data.lines.map((line) => (
        <li key={line.n} value={line.n} className="whitespace-pre-wrap [overflow-wrap:anywhere]">
          {line.text}
        </li>
      ))}
    </ol>
  );
}

export function ResumesSection() {
  const queryClient = useQueryClient();
  const [url, setUrl] = useSearchParams();
  const openId = url.get("resume");
  const resumes = useListResumes();
  const warnings = useListResumeWarnings().data ?? [];
  const dateChecks = useListResumeDateChecks().data ?? { items: [], more: 0 };
  const [message, setMessage] = useState("");
  const upload = useUploadResume({
    mutation: {
      onSuccess: (resume) => {
        setMessage(resume.scanned ? SCANNED : `Uploaded. We read ${resume.line_count} lines.`);
        void queryClient.invalidateQueries({ queryKey: getListResumeWarningsQueryKey() });
        void queryClient.invalidateQueries({ queryKey: getListResumeDateChecksQueryKey() });
        return queryClient.invalidateQueries({ queryKey: getListResumesQueryKey() });
      },
      onError: (error) => setMessage(uploadProblem(error)),
    },
  });

  function choose(file: File | undefined) {
    if (!file) return;
    const problem = fileProblem(file);
    if (problem) setMessage(problem);
    else upload.mutate({ data: { file } });
  }

  function toggle(id: string) {
    setUrl((current) => {
      const next = new URLSearchParams(current);
      if (openId === id) next.delete("resume");
      else next.set("resume", id);
      return next;
    });
  }

  return (
    <section aria-labelledby="resumes-heading" className="flex max-w-3xl flex-col gap-4">
      <h2 id="resumes-heading" className="text-h2 font-semibold">
        Resumes
      </h2>
      <label className="flex flex-col gap-2">
        <span className="font-medium">Upload a resume (PDF or Word, up to 10 MB)</span>
        <input
          type="file"
          accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          disabled={upload.isPending}
          onChange={(event) => {
            choose(event.target.files?.[0]);
            event.target.value = "";
          }}
          className="text-small file:mr-3 file:min-h-11 file:rounded-full file:border file:border-line-strong file:bg-surface file:px-4 file:font-medium"
        />
      </label>
      <output className="block">{upload.isPending ? "Uploading…" : message}</output>
      {resumes.isPending ? (
        <p className="text-muted">Loading your resumes…</p>
      ) : resumes.isError ? (
        <p role="alert">
          Your resumes could not be loaded.{" "}
          <button type="button" onClick={() => void resumes.refetch()} className="underline">
            Try again
          </button>
        </p>
      ) : resumes.data?.length === 0 ? (
        <p className="text-muted">No resume yet. Jobs and skills come from it, so you type less.</p>
      ) : (
        <ul className="flex flex-col gap-3">
          {resumes.data?.map((resume) => (
            <li
              key={resume.id}
              className="flex flex-col gap-2 rounded-2xl border border-line bg-surface p-4"
            >
              <div className="flex flex-wrap items-center gap-3">
                <bdi className="font-medium [overflow-wrap:anywhere]">{resume.filename}</bdi>
                <span className="text-small text-muted">
                  {size.format(Math.ceil(resume.size_bytes / 1024))} · {resume.line_count} lines
                </span>
                {!resume.scanned && (
                  <SecondaryButton
                    aria-expanded={openId === resume.id}
                    onClick={() => toggle(resume.id)}
                  >
                    {openId === resume.id ? "Hide" : "Show"} lines
                    <span className="sr-only"> of {resume.filename}</span>
                  </SecondaryButton>
                )}
              </div>
              {resume.scanned && <p className="text-warn">{SCANNED}</p>}
              <Warnings
                title={HIDDEN}
                items={warnings.filter(
                  (w) => w.kind === "hidden_text" && w.resume_id === resume.id,
                )}
              />
              {openId === resume.id && (
                <>
                  <ResumeLines resume={resume} />
                  <ContractEntries resume={resume} />
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      {resumes.data?.[0] && !resumes.data[0].scanned && (
        <ResumeFacts resumeId={resumes.data[0].id} />
      )}
      <Warnings title={DATES} items={warnings.filter((w) => w.kind === "dates_differ")} />
      <DateChecks items={dateChecks.items} more={dateChecks.more} />
    </section>
  );
}
