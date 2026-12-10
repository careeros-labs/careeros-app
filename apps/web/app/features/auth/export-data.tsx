import {
  getDownloadAccountExportUrl,
  useGetAccountExport,
  useRequestAccountExport,
} from "@careeros/api-client";
import { useState } from "react";

import { SecondaryButton } from "../../components/button";
import { LIVE_CHECK_MS, useLiveOpen } from "../../lib/live-events";
import { errorCode } from "./query-client";
import { SignInAgain } from "./sign-in-again";

const CHECK_EVERY_MS = 2000;
const until = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

const WORDS = {
  preparing: "Preparing your file… You can stay on this page; it takes a minute or two.",
  ready: "Your file is ready.",
  expired: "That download has expired. Export again for a new one.",
  failed: "Something went wrong while preparing your file. Export again.",
} as const;

/** "Export all my data": start it, check on it until it is ready, then a download link. */
export function ExportData() {
  const [exportId, setExportId] = useState<string | null>(null);
  const start = useRequestAccountExport({ mutation: { onSuccess: (job) => setExportId(job.id) } });
  // While the live stream is open, its task.done event refreshes the export; checks are a safety net.
  const checkEvery = useLiveOpen() ? LIVE_CHECK_MS : CHECK_EVERY_MS;
  const job = useGetAccountExport(exportId ?? "", {
    query: {
      enabled: exportId !== null,
      // A failed check keeps the old "preparing" data, so stop on an error instead of polling forever.
      refetchInterval: (query) =>
        query.state.data?.status === "preparing" && !query.state.error ? checkEvery : false,
    },
  });
  const current = job.data ?? start.data;
  const code = errorCode(start.error);

  let words: string | null = null;
  if (start.isPending) words = "Starting…";
  else if (code === "rate_limited") words = "You have exported a few times today. Try again later.";
  else if (start.isError && code !== "reauth_required")
    words = "Could not start the export. Try again.";
  else if (current) words = WORDS[current.status];

  return (
    <div className="flex flex-col items-start gap-2">
      <h3 className="font-semibold">Export all my data</h3>
      <p className="text-muted">
        One JSON file with your account, profiles (with preferences and contact details), resume
        text, applications with their interview rounds and timelines (notes included), follow-up
        settings, saved searches, consents and the jobs you captured.
      </p>
      <SecondaryButton
        disabled={start.isPending || current?.status === "preparing"}
        onClick={() => start.mutate()}
      >
        Export all my data
      </SecondaryButton>
      <output>{words}</output>
      {current?.status === "ready" && (
        <p>
          <a
            href={getDownloadAccountExportUrl(current.id)}
            download="careeros-export.json"
            className="min-h-6 font-medium text-primary underline"
          >
            Download my data (JSON)
          </a>{" "}
          <span className="text-muted">
            The link works for 24 hours, until{" "}
            {current.expires_at ? until.format(new Date(current.expires_at)) : "tomorrow"}.
          </span>
        </p>
      )}
      {job.isError && (
        <p role="alert">
          Could not check on your file.{" "}
          <button type="button" onClick={() => void job.refetch()} className="underline">
            Try again
          </button>
        </p>
      )}
      {code === "reauth_required" && <SignInAgain action="exporting your data" />}
    </div>
  );
}
