import { ApiError, type VendorResumeCheckOut, useCheckVendorResume } from "@careeros/api-client";
import { useId, useState } from "react";

import { SecondaryButton } from "../../components/button";

const MAX_FILE = 10_000_000;
const ASK = "Please share the exact resume you will submit for this role. Thank you.";
const PROOF = {
  proven: "proven in your evidence",
  mentioned: "named in your evidence, not proven",
  none: "not in your evidence",
} as const;

function problem(error: unknown) {
  const code = error instanceof ApiError ? error.code : "";
  if (code === "validation_failed") {
    return "No resume version is linked to this job yet. Approve a tailored resume for it first.";
  }
  if (code === "unsupported_media_type") return "Upload a PDF or Word (.docx) file.";
  if (code === "payload_too_large") return "That file is over 10 MB.";
  return "That could not be checked. Try again.";
}

function CopyText({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState<"yes" | "no" | null>(null);
  return (
    <>
      <p dir="auto" className="whitespace-pre-line rounded-2xl border border-line bg-surface p-3">
        {text}
      </p>
      <div>
        <SecondaryButton
          onClick={() =>
            navigator.clipboard.writeText(text).then(
              () => setCopied("yes"),
              () => setCopied("no"),
            )
          }
        >
          {label}
        </SecondaryButton>
      </div>
      <output className="text-small">
        {copied === "yes" && "Copied. Paste it into your reply; CareerOS sends nothing."}
        {copied === "no" && "Could not copy. Select the text and copy it yourself."}
      </output>
    </>
  );
}

function Result({ found }: { found: VendorResumeCheckOut }) {
  const nothing = !found.added.length && !found.dates_changed.length && !found.roles_changed.length;
  return (
    <section aria-label="What the vendor changed" className="flex flex-col gap-2">
      {nothing && <p>No added skills, changed dates or changed jobs. Re-wording is not shown.</p>}
      {found.added.length > 0 && (
        <div>
          <p className="font-medium">Added by the vendor:</p>
          <ul className="list-disc pl-5">
            {found.added.map((line) => (
              <li key={line.text}>
                <bdi>{line.text}</bdi> ({PROOF[line.evidence]})
              </li>
            ))}
          </ul>
        </div>
      )}
      {found.dates_changed.map((d) => (
        <p key={d.employer}>
          Dates changed: <bdi>{d.employer}</bdi>: {d.yours} → {d.theirs}
        </p>
      ))}
      {found.roles_changed.map((sentence) => (
        <p key={sentence}>
          <bdi>{sentence}</bdi>
        </p>
      ))}
      {found.partial && (
        <p className="text-muted">
          A file was too long to check fully. Only its first part was compared, so a job left out or
          added may not be shown.
        </p>
      )}
      {found.draft && <CopyText text={found.draft} label="Copy draft" />}
    </section>
  );
}

/** Compare the vendor's re-formatted copy of the resume with the version the person sent. */
export function VendorCopy({ applicationId }: { applicationId: string }) {
  const id = useId();
  const [tooBig, setTooBig] = useState(false);
  const check = useCheckVendorResume();

  function choose(picked: File | undefined) {
    if (!picked) return;
    setTooBig(picked.size > MAX_FILE);
    if (picked.size <= MAX_FILE) check.mutate({ applicationId, data: { file: picked } });
  }

  return (
    <section aria-labelledby={id} className="flex flex-col gap-3 rounded-2xl bg-soft p-3">
      <h3 id={id} className="font-semibold">
        The vendor&apos;s copy of your resume
      </h3>
      <p className="text-small text-muted">
        Vendors often move your resume onto their own template. Ask for the copy they will submit,
        then check it here. The file is read once and not kept.
      </p>
      <details className="text-small">
        <summary className="cursor-pointer">Draft: ask for the copy</summary>
        <div className="flex flex-col gap-2 pt-2">
          <CopyText text={ASK} label="Copy request" />
        </div>
      </details>
      <label className="flex flex-col gap-1">
        Upload the vendor&apos;s copy
        <input
          type="file"
          accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          onChange={(e) => choose(e.target.files?.[0])}
        />
      </label>
      {check.isPending && <p className="text-muted">Comparing…</p>}
      {(tooBig || check.isError) && (
        <p role="alert">{tooBig ? "That file is over 10 MB." : problem(check.error)}</p>
      )}
      {check.isSuccess && !tooBig && <Result found={check.data} />}
    </section>
  );
}
