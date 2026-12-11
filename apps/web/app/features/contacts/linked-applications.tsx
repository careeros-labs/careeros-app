import { type PersonOut, useListApplications } from "@careeros/api-client";
import { useId, useState } from "react";
import { Link } from "react-router";

import { SecondaryButton } from "../../components/button";

type LinkedApplicationsProps = {
  person: PersonOut;
  saving: boolean;
  failure: string | null;
  onChange: (applicationIds: string[]) => void;
};

/** The applications this person is about: Link one from the tracker, or Unlink it. */
export function LinkedApplications({ person, saving, failure, onChange }: LinkedApplicationsProps) {
  // shortcut: the 100 most recently moved applications are offered; add a search when that is short.
  const applications = useListApplications({ limit: 100 });
  const [chosen, setChosen] = useState("");
  const id = useId();
  const linkedIds = person.applications.map((a) => a.application_id);
  const choices = (applications.data?.items ?? []).filter((a) => !linkedIds.includes(a.id));

  return (
    <section aria-label={`Applications with ${person.name}`} className="flex flex-col gap-3">
      <h2 className="text-h2 font-semibold">Applications</h2>
      {person.applications.length === 0 ? (
        <p className="text-muted">No applications linked yet.</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {person.applications.map(({ application_id, job }) => (
            <li key={application_id} className="flex flex-wrap items-center gap-3">
              <Link to={`/jobs/${job.id}`} className="font-medium text-primary underline">
                <bdi>{job.title}</bdi>
              </Link>
              {job.company_name && (
                <span className="text-muted">
                  <bdi>{job.company_name}</bdi>
                </span>
              )}
              <SecondaryButton
                aria-label={`Unlink ${job.title}`}
                disabled={saving}
                onClick={() => onChange(linkedIds.filter((linked) => linked !== application_id))}
              >
                Unlink
              </SecondaryButton>
            </li>
          ))}
        </ul>
      )}
      {applications.isError ? (
        <p role="alert">Your applications could not be loaded, so none can be linked now.</p>
      ) : (
        <div className="flex flex-wrap items-end gap-2">
          <div className="flex flex-col gap-1">
            <label htmlFor={`${id}-application`} className="text-small font-medium">
              Application
            </label>
            <select
              id={`${id}-application`}
              value={chosen}
              onChange={(event) => setChosen(event.target.value)}
              className="min-h-11 max-w-full rounded-xl border border-line-strong bg-surface px-3"
            >
              <option value="">{applications.isPending ? "Loading…" : "Choose…"}</option>
              {choices.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.job.title}
                  {a.job.company_name ? ` · ${a.job.company_name}` : ""}
                </option>
              ))}
            </select>
          </div>
          <SecondaryButton
            disabled={!chosen || saving}
            onClick={() => {
              onChange([...linkedIds, chosen]);
              setChosen("");
            }}
          >
            Link
          </SecondaryButton>
        </div>
      )}
      {failure && (
        <p role="alert" className="text-small text-danger">
          {failure}
        </p>
      )}
    </section>
  );
}
