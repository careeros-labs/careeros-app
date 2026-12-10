import {
  type PersonOut,
  getListPeopleQueryKey,
  useCreatePerson,
  useListPeople,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { SecondaryButton } from "../../components/button";
import { LoadError } from "../../lib/load-error";
import { LinkedinImport } from "./linkedin-import";
import { BLANK_PERSON, ROLE_LABELS } from "./person-form";
import { PersonForm } from "./person-form-fields";

// shortcut: the newest 100 only, with a note; add "Show more" when someone has more contacts.
const LIMIT = 100;
const day = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" });

function AddPerson({ onDone }: { onDone: () => void }) {
  const queryClient = useQueryClient();
  const add = useCreatePerson({
    mutation: {
      onSuccess: onDone,
      onSettled: () => queryClient.invalidateQueries({ queryKey: getListPeopleQueryKey() }),
    },
  });
  return (
    <PersonForm
      name="New contact"
      initial={BLANK_PERSON}
      saving={add.isPending}
      failure={add.error ? "Could not save the contact. Try again." : null}
      onSave={(data) => add.mutateAsync({ data })}
      onCancel={onDone}
    />
  );
}

function PeopleTable({ people }: { people: PersonOut[] }) {
  const cell = "border-b border-line px-3 py-2 text-left align-top";
  return (
    <div className="overflow-x-auto">
      <table aria-label="Contacts" className="w-full border-collapse">
        <thead className="text-small text-muted">
          <tr>
            <th scope="col" className={cell}>
              Name
            </th>
            <th scope="col" className={cell}>
              Who
            </th>
            <th scope="col" className={cell}>
              Company or vendor
            </th>
            <th scope="col" className={cell}>
              Last contacted
            </th>
          </tr>
        </thead>
        <tbody>
          {people.map((person) => (
            <tr key={person.id}>
              <th scope="row" className={cell}>
                <Link
                  to={`/network/contacts/${person.id}`}
                  dir="auto"
                  className="font-medium text-primary underline"
                >
                  {person.name}
                </Link>
              </th>
              <td className={cell}>{ROLE_LABELS[person.role]}</td>
              <td className={cell}>
                <bdi>{person.company ?? ""}</bdi>
              </td>
              <td className={cell}>
                {person.last_contacted_on ? day.format(new Date(person.last_contacted_on)) : "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Network → Contacts: the people the user deals with, and Add a contact. */
export function ContactsTab() {
  const people = useListPeople({ limit: LIMIT });
  const [adding, setAdding] = useState(false);
  const [importing, setImporting] = useState(false);

  let body;
  if (people.isPending) body = <p className="text-muted">Loading contacts…</p>;
  else if (people.isError) {
    body = <LoadError what="Contacts" error={people.error} onRetry={() => void people.refetch()} />;
  } else if (people.data.items.length === 0) {
    body = (
      <p className="text-muted">
        No contacts yet. Add the recruiters, vendor reps and hiring managers you talk to.
      </p>
    );
  } else {
    body = (
      <>
        <PeopleTable people={people.data.items} />
        {people.data.next_cursor && (
          <p className="text-small text-muted">Showing your newest {LIMIT} contacts.</p>
        )}
      </>
    );
  }

  return (
    <section aria-label="Contacts" className="flex flex-col gap-4">
      {adding ? (
        <AddPerson onDone={() => setAdding(false)} />
      ) : (
        <div className="flex flex-wrap gap-2">
          <SecondaryButton onClick={() => setAdding(true)}>Add a contact</SecondaryButton>
          <SecondaryButton aria-expanded={importing} onClick={() => setImporting(!importing)}>
            Import from LinkedIn
          </SecondaryButton>
        </div>
      )}
      {importing && <LinkedinImport />}
      {body}
    </section>
  );
}
