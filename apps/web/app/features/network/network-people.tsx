import {
  type PersonOut,
  useGetWarmContacts,
  useListContracts,
  useListPeople,
} from "@careeros/api-client";
import { Link } from "react-router";

import { LogoTile } from "../../components/logo-tile";

import { ROLE_LABELS } from "../contacts/person-form";
import { dateText } from "./words";

const SHOWN = 5;

// Newest contact first; people with no contact logged go last.
const byLastContact = (a: PersonOut, b: PersonOut) =>
  (b.last_contacted_on ?? "").localeCompare(a.last_contacted_on ?? "");

/** The people behind the firms: recruiters and vendor reps, newest contact first. */
export function PeopleSection() {
  // shortcut: sorts the newest 100 people only; enough until someone has more contacts.
  const people = useListPeople({ limit: 100 });
  if (people.isPending) return null;
  if (people.isError) {
    return <p className="text-small text-muted">People could not be loaded.</p>;
  }
  const shown = [...people.data.items].sort(byLastContact).slice(0, SHOWN);
  return (
    <section aria-labelledby="people-heading" className="flex flex-col gap-2">
      <h2 id="people-heading" className="font-semibold">
        People you talked to
      </h2>
      {shown.length === 0 ? (
        <p className="text-muted">
          No people yet. Add the recruiters and vendor reps you work with.
        </p>
      ) : (
        <ul className="flex flex-col gap-2">
          {shown.map((person) => (
            <li
              key={person.id}
              className="flex items-center gap-3 rounded-card border border-line bg-surface p-3"
            >
              {person.company && <LogoTile name={person.company} />}
              <div className="min-w-0">
                <Link
                  to={`/network/contacts/${person.id}`}
                  className="inline-flex min-h-11 items-center font-medium text-primary underline"
                >
                  <bdi>{person.name}</bdi>
                </Link>
                <p className="text-small text-muted">
                  {[
                    ROLE_LABELS[person.role],
                    person.company,
                    person.last_contacted_on
                      ? `last contact ${dateText(person.last_contacted_on)}`
                      : "no contact logged",
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
              </div>
            </li>
          ))}
        </ul>
      )}
      <Link
        to="/network/contacts"
        className="inline-flex min-h-11 items-center font-medium text-primary underline"
      >
        All people
      </Link>
    </section>
  );
}

/** Shown only while a contract ends in 4 to 6 weeks: the people to tell you are free soon. */
export function WarmContacts() {
  const contracts = useListContracts();
  const running = contracts.data?.items.find(
    (c) => (c.status === "active" || c.status === "extended") && c.end_date,
  );
  const warm = useGetWarmContacts(running?.id ?? "", { query: { enabled: Boolean(running) } });
  const data = warm.data;
  if (!data?.in_window || data.items.length === 0) return null;
  return (
    <section aria-labelledby="warm-heading" className="flex flex-col gap-2 rounded-2xl bg-soft p-4">
      <h2 id="warm-heading" className="font-semibold">
        Warm contacts
      </h2>
      <p className="text-small">
        Your contract ends in {data.ends_in_days} days. These people worked with you before.
      </p>
      <ul className="flex flex-col gap-2">
        {data.items.map((contact) => (
          <li key={`${contact.firm}-${contact.name ?? ""}`}>
            <bdi className="font-medium">
              {[contact.name, contact.firm].filter(Boolean).join(" · ")}
            </bdi>
            <p className="text-small text-muted">
              {contact.why}
              {contact.last_contact && ` · last contact ${dateText(contact.last_contact)}`}
            </p>
            {contact.caution === "non_solicitation" && (
              <p className="text-small text-warn">
                End client: your vendor agreement may have a non-solicitation clause that forbids
                going around the vendor. Check it first.
              </p>
            )}
          </li>
        ))}
      </ul>
      {data.note && (
        <p className="text-small">
          A note you can copy (CareerOS never sends it): <bdi>{data.note}</bdi>
        </p>
      )}
    </section>
  );
}
