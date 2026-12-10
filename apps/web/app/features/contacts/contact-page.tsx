import {
  ApiError,
  type PersonOut,
  getGetPersonQueryKey,
  getListPeopleQueryKey,
  useDeletePerson,
  useGetPerson,
  useUpdatePerson,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { SecondaryButton } from "../../components/button";
import { LoadError } from "../../lib/load-error";
import { SafeLink } from "../../lib/safe-link";
import { fieldsOf, ROLE_LABELS } from "./person-form";
import { PersonForm } from "./person-form-fields";
import { CallsSection } from "./calls-section";
import { LinkedApplications } from "./linked-applications";
import { ReferralsSection } from "./referrals-section";

// Same words as applications/stage-select.tsx; features do not import each other.
const CHANGED_ELSEWHERE = "This changed in another tab or device. Reload to see the latest.";
const day = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" });
const BACK = "/network/contacts";

function failureText(error: unknown, otherwise: string) {
  if (!error) return null;
  return error instanceof ApiError && error.code === "conflict" ? CHANGED_ELSEWHERE : otherwise;
}

function Details({ person }: { person: PersonOut }) {
  const rows: [string, ReactNode][] = [
    ["Email", person.email && <bdi>{person.email}</bdi>],
    ["Phone", person.phone && <bdi>{person.phone}</bdi>],
    [
      "LinkedIn",
      person.linkedin_url && <SafeLink href={person.linkedin_url}>LinkedIn profile</SafeLink>,
    ],
    ["Last contacted", person.last_contacted_on && day.format(new Date(person.last_contacted_on))],
    ["Tags", person.tags.length > 0 && <bdi>{person.tags.join(", ")}</bdi>],
    ["Notes", person.notes && <bdi className="whitespace-pre-line">{person.notes}</bdi>],
    ["Source", "Added by you"],
  ];
  return (
    <dl className="grid gap-x-6 gap-y-2 sm:grid-cols-[10rem_minmax(0,1fr)]">
      {rows
        .filter(([, value]) => value)
        .map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-small font-medium text-muted">{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
    </dl>
  );
}

function Person({ person }: { person: PersonOut }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [editing, setEditing] = useState(false);
  const reload = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: getGetPersonQueryKey(person.id) }),
      queryClient.invalidateQueries({ queryKey: getListPeopleQueryKey() }),
    ]);
  // The server only changes the version we loaded; an older one gets 409.
  const request = { headers: { "If-Match": `"${person.version}"` } };
  const edit = useUpdatePerson({
    request,
    mutation: { onSuccess: () => setEditing(false), onSettled: reload },
  });
  const links = useUpdatePerson({ request, mutation: { onSettled: reload } });
  const remove = useDeletePerson({
    request,
    mutation: { onSuccess: () => void reload().then(() => navigate(BACK)) },
  });
  const about = [person.title, person.company].filter(Boolean).join(" at ");

  return (
    <div className="flex flex-col gap-6">
      <div>
        <Link to={BACK} className="text-small font-medium text-primary underline">
          Back to contacts
        </Link>
        <h1 className="mt-2 text-h1 font-semibold">
          <bdi>{person.name}</bdi>
        </h1>
        <title>{`${person.name} · CareerOS`}</title>
        <p className="mt-1 text-muted">
          <bdi>{[ROLE_LABELS[person.role], about].filter(Boolean).join(" · ")}</bdi>
        </p>
      </div>
      {editing ? (
        <PersonForm
          name="Edit contact"
          initial={fieldsOf(person)}
          saving={edit.isPending}
          failure={failureText(edit.error, "Could not save the contact. Try again.")}
          onSave={(data) => edit.mutateAsync({ contactId: person.id, data })}
          onCancel={() => setEditing(false)}
        />
      ) : (
        <>
          <Details person={person} />
          <div className="flex flex-wrap items-center gap-2">
            <SecondaryButton onClick={() => setEditing(true)}>Edit</SecondaryButton>
            <SecondaryButton
              disabled={remove.isPending}
              onClick={() => {
                if (window.confirm(`Delete ${person.name} from your contacts?`)) {
                  remove.mutate({ contactId: person.id });
                }
              }}
            >
              Delete
            </SecondaryButton>
            {remove.isError && (
              <p role="alert" className="text-small text-danger">
                {failureText(remove.error, "Could not delete the contact. Try again.")}
              </p>
            )}
          </div>
        </>
      )}
      <CallsSection person={person} />
      <ReferralsSection person={person} />
      <LinkedApplications
        person={person}
        saving={links.isPending}
        failure={failureText(links.error, "Could not change the links. Try again.")}
        onChange={(ids) => links.mutate({ contactId: person.id, data: { application_ids: ids } })}
      />
    </div>
  );
}

/** One contact: who they are, their details, Edit, Delete and the applications they are about. */
export function ContactPage() {
  const { contactId = "" } = useParams();
  const person = useGetPerson(contactId);
  if (person.isPending) return <p className="text-muted">Loading the contact…</p>;
  if (person.isError) {
    if (person.error instanceof ApiError && person.error.status === 404) {
      return (
        <p>
          This contact was not found.{" "}
          <Link to={BACK} className="font-medium text-primary underline">
            Back to contacts
          </Link>
        </p>
      );
    }
    return (
      <LoadError what="The contact" error={person.error} onRetry={() => void person.refetch()} />
    );
  }
  return <Person person={person.data} />;
}
