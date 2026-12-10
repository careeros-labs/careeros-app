import { ApiError, useGetDocument } from "@careeros/api-client";
import { Link, useParams } from "react-router";

import { PrimaryButton } from "../../components/button";
import { LoadError } from "../../lib/load-error";

/** The approved text alone on a page, for the browser's "Save as PDF": no new PDF library needed. */
export function PrintPage() {
  const document = useGetDocument(useParams().documentId ?? "");
  if (document.isPending) return <output className="block p-6">Loading…</output>;
  if (document.error instanceof ApiError && document.error.status === 404)
    return <p role="alert">Not found.</p>;
  if (!document.data)
    return (
      <LoadError
        what="This version"
        error={document.error}
        onRetry={() => void document.refetch()}
      />
    );
  const { lines, status } = document.data;
  return (
    <main className="mx-auto max-w-3xl bg-surface p-6 text-ink print:max-w-none print:p-0 print:scheme-light">
      <title>Resume · CareerOS</title>
      <div className="mb-6 flex flex-wrap items-center gap-3 print:hidden">
        <PrimaryButton onClick={() => window.print()} disabled={status === "draft"}>
          Print / Save as PDF
        </PrimaryButton>
        <Link to="/me/versions" className="text-primary underline">
          Back to resume versions
        </Link>
        {status === "draft" && <p>This is still a draft. Approve it first.</p>}
      </div>
      {lines.map((line) => (
        <p key={line.n} className="whitespace-pre-wrap leading-snug">
          {line.text}
        </p>
      ))}
    </main>
  );
}
