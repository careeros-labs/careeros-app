import {
  ApiError,
  type ApplicationOut,
  type MailMessageOut,
  updateMailMessage,
  useListApplications,
} from "@careeros/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import { SecondaryButton } from "../../components/button";
import { LoadError } from "../../lib/load-error";
import { STAGE_LABELS } from "../../lib/stages";
import { refreshMail } from "./suggestion-row";

const SHOWN = 8;

function named(a: ApplicationOut): string {
  return a.job.company_name ? `${a.job.title} at ${a.job.company_name}` : a.job.title;
}

/** The application a mail is about, set by the person: any of their own applications, changed or
 * removed at any time. */
export function MailLink({ mail }: { mail: MailMessageOut }) {
  const [changing, setChanging] = useState(false);
  const queryClient = useQueryClient();
  const save = useMutation({
    mutationFn: (applicationId: string | null) =>
      updateMailMessage(mail.id, { application_id: applicationId }),
    onSuccess: () => {
      setChanging(false);
      refreshMail(queryClient);
    },
  });
  const linked = mail.application;
  let problem = null;
  if (save.error instanceof ApiError && save.error.code === "not_found") {
    problem = "That application is no longer yours to link. Reload to see the latest.";
  } else if (save.error) problem = "That did not work. Try again.";
  return (
    <fieldset aria-label="Link to an application" className="flex min-w-0 flex-col gap-2">
      {linked && !changing ? (
        <div className="flex flex-wrap items-center gap-2">
          <p>
            About <bdi>{named(linked)}</bdi> · {STAGE_LABELS[linked.stage]}
          </p>
          <SecondaryButton disabled={save.isPending} onClick={() => setChanging(true)}>
            Change
          </SecondaryButton>
          <SecondaryButton disabled={save.isPending} onClick={() => save.mutate(null)}>
            Unlink
          </SecondaryButton>
        </div>
      ) : (
        <ApplicationPicker busy={save.isPending} onPick={(id) => save.mutate(id)} />
      )}
      {changing && (
        <SecondaryButton onClick={() => setChanging(false)}>Keep the current link</SecondaryButton>
      )}
      {problem && (
        <p role="alert" className="text-small text-danger">
          {problem}
        </p>
      )}
    </fieldset>
  );
}

function ApplicationPicker({ busy, onPick }: { busy: boolean; onPick: (id: string) => void }) {
  const id = useId();
  const [text, setText] = useState("");
  // shortcut: searches only the 100 most recently moved applications, in the browser; search on
  // the server once people keep more. It also lists every member's applications (the server
  // refuses others with 404); add a `mine` filter on listApplications when workspaces are shared.
  const apps = useListApplications({ limit: 100 });
  const words = text.trim().toLowerCase();
  const found = (apps.data?.items ?? [])
    .filter((a) => `${named(a)} ${STAGE_LABELS[a.stage]}`.toLowerCase().includes(words))
    .slice(0, SHOWN);
  let list;
  if (apps.isPending) list = <p className="text-muted">Loading…</p>;
  else if (apps.isError) {
    list = (
      <LoadError what="Your applications" error={apps.error} onRetry={() => void apps.refetch()} />
    );
  } else if (found.length === 0) list = <p className="text-muted">No application matches.</p>;
  else {
    list = (
      <ul aria-label="Your applications" className="flex flex-col items-start gap-1">
        {found.map((a) => (
          <li key={a.id}>
            <SecondaryButton disabled={busy} onClick={() => onPick(a.id)}>
              <bdi>{named(a)}</bdi> · {STAGE_LABELS[a.stage]}
            </SecondaryButton>
          </li>
        ))}
      </ul>
    );
  }
  return (
    <>
      <label htmlFor={id} className="text-small font-medium">
        Find an application
      </label>
      <input
        id={id}
        type="search"
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="Company, job title or stage"
        className="min-h-11 rounded-xl border border-line-strong bg-surface px-3"
      />
      {list}
    </>
  );
}
