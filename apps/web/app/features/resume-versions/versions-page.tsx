import {
  DownloadDocumentDocxLayout,
  type PinInOn,
  type VersionOut,
  getDownloadDocumentDocxUrl,
  getListResumeVersionsQueryKey,
  usePinResumeVersion,
  useListResumeVersions,
  useUnpinResumeVersion,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";

import { SecondaryButton } from "../../components/button";
import { LoadError } from "../../lib/load-error";
import { PageHeader } from "../../shell/page-header";

// shortcut: shows the newest 100 versions only; add "Show more" with the cursor when someone has more.
const PAGE = { limit: 100 };
const day = new Intl.DateTimeFormat("en", { dateStyle: "medium" });

function PinButton({ version, on, name }: { version: VersionOut; on: PinInOn; name: string }) {
  const queryClient = useQueryClient();
  const settled = {
    mutation: {
      onSettled: () =>
        queryClient.invalidateQueries({ queryKey: getListResumeVersionsQueryKey(PAGE) }),
    },
  };
  const pin = usePinResumeVersion(settled);
  const unpin = useUnpinResumeVersion(settled);
  const pinned = version.pinned_for.includes(on);
  const busy = pin.isPending || unpin.isPending;
  return (
    <SecondaryButton
      disabled={busy}
      aria-pressed={pinned}
      onClick={() =>
        pinned
          ? unpin.mutate({ documentId: version.document_id, on })
          : pin.mutate({ documentId: version.document_id, data: { on } })
      }
    >
      {pinned ? `Unpin for ${name}` : `Pin for ${name}`}
    </SecondaryButton>
  );
}

function VersionRow({ version }: { version: VersionOut }) {
  const { company, end_client: client } = version;
  const approved = `Approved ${day.format(new Date(version.approved_at))}`;
  return (
    <li className="flex flex-col gap-2 rounded-card border border-line p-4">
      <h2 className="font-semibold">{version.job_title}</h2>
      <p className="text-small text-muted">
        {[company, client && `end client ${client}`, approved].filter(Boolean).join(" · ")}
      </p>
      {version.pinned_for.length > 0 && (
        <p className="text-small font-medium">
          Pinned for{" "}
          {version.pinned_for.map((on) => (on === "company" ? company : client)).join(" and ")}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <a
          href={getDownloadDocumentDocxUrl(version.document_id)}
          className="font-medium text-primary underline"
        >
          Download Word
        </a>
        <a
          href={getDownloadDocumentDocxUrl(version.document_id, {
            layout: DownloadDocumentDocxLayout.consultant,
          })}
          className="font-medium text-primary underline"
        >
          Word (consultant layout)
        </a>
        <Link
          to={`/me/versions/${version.document_id}/print`}
          className="font-medium text-primary underline"
        >
          Print / PDF
        </Link>
        {company && <PinButton version={version} on="company" name={company} />}
        {client && <PinButton version={version} on="end_client" name={client} />}
      </div>
    </li>
  );
}

/** Every approved tailored resume: download, print, and pin one per company or end client. */
export function VersionsPage() {
  const versions = useListResumeVersions(PAGE);
  let body;
  if (versions.isPending)
    body = (
      <div
        aria-hidden="true"
        className="h-40 rounded-card bg-soft opacity-100 transition-opacity delay-300 starting:opacity-0"
      />
    );
  else if (!versions.data)
    body = (
      <LoadError
        what="Your resume versions"
        error={versions.error}
        onRetry={() => void versions.refetch()}
      />
    );
  else if (versions.data.items.length === 0)
    body = (
      <p>
        None yet. Tailor your resume on a{" "}
        <Link to="/jobs" className="text-primary underline">
          job
        </Link>{" "}
        and approve it; it shows up here.
      </p>
    );
  else
    body = (
      <ul className="flex flex-col gap-3">
        {versions.data.items.map((v) => (
          <VersionRow key={v.document_id} version={v} />
        ))}
      </ul>
    );
  return (
    <>
      <PageHeader
        title="Resume versions"
        purpose="Your approved tailored resumes. An approved copy never changes. Pin one per company or end client, so they always see the same resume from you."
      />
      {body}
    </>
  );
}
