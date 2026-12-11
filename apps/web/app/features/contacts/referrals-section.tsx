import {
  type PersonOut,
  type ReferralOut,
  ReferralInStatus,
  getListReferralsQueryKey,
  useCreateReferral,
  useListReferrals,
  useUpdateReferral,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useId, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { LoadError } from "../../lib/load-error";
import { REFERRAL_STATUS_LABELS, askedFor, dayText, daysSince } from "./referral-words";

const box = "min-h-11 rounded-xl border border-line-strong bg-surface px-3";
// The book's rule of thumb: give a person 30 days before asking them again.
const WAIT_DAYS = 30;

function useReload() {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: getListReferralsQueryKey() });
}

function Ask({ referral }: { referral: ReferralOut }) {
  const reload = useReload();
  const id = useId();
  const change = useUpdateReferral({
    request: { headers: { "If-Match": `"${referral.version}"` } },
    mutation: { onSettled: reload },
  });
  const what = askedFor(referral);
  const send = (data: { status?: ReferralInStatus; thanked?: boolean }) =>
    change.mutate({ referralId: referral.id, data });
  return (
    <li className="flex flex-col gap-1 border-b border-line pb-2">
      <bdi>{`${what} · asked ${dayText(referral.asked_on)}`}</bdi>
      {referral.note && <bdi className="text-small text-muted">{referral.note}</bdi>}
      <div className="flex flex-wrap items-center gap-2">
        <label htmlFor={`${id}-status`} className="sr-only">
          {`Status of the ask for ${what}`}
        </label>
        <select
          id={`${id}-status`}
          value={referral.status}
          disabled={change.isPending}
          onChange={(e) => {
            const status = Object.values(ReferralInStatus).find((s) => s === e.target.value);
            if (status) send({ status });
          }}
          className={box}
        >
          {Object.values(ReferralInStatus).map((s) => (
            <option key={s} value={s}>
              {REFERRAL_STATUS_LABELS[s]}
            </option>
          ))}
        </select>
        {referral.thanked_at ? (
          <span className="text-small text-muted">Thanked.</span>
        ) : (
          referral.thank_you_on && (
            <>
              <span className="text-small text-muted">
                Thank-you due {dayText(referral.thank_you_on)}
              </span>
              <SecondaryButton disabled={change.isPending} onClick={() => send({ thanked: true })}>
                Thank-you sent
              </SecondaryButton>
            </>
          )
        )}
        {change.isError && (
          <p role="alert" className="text-small text-danger">
            Could not save. Reload and try again.
          </p>
        )}
      </div>
    </li>
  );
}

function NewAsk({
  person,
  last,
  onDone,
}: {
  person: PersonOut;
  last?: ReferralOut;
  onDone: () => void;
}) {
  const reload = useReload();
  const id = useId();
  const [now] = useState(() => new Date());
  const [fields, setFields] = useState({
    application_id: "",
    company: "",
    asked_on: now.toISOString().slice(0, 10),
    thank_you_on: "",
    note: "",
  });
  const [missing, setMissing] = useState(false);
  const add = useCreateReferral({ mutation: { onSuccess: onDone, onSettled: reload } });
  const since = last ? daysSince(last.asked_on, now) : null;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (add.isPending) return;
    const text = (value: string) => value.trim() || null;
    if (!fields.application_id && !fields.company.trim()) return setMissing(true);
    setMissing(false);
    add.mutate({
      contactId: person.id,
      data: {
        application_id: fields.application_id || null,
        company: text(fields.company),
        asked_on: fields.asked_on,
        thank_you_on: fields.thank_you_on || null,
        note: text(fields.note),
      },
    });
  }

  const input = (key: keyof typeof fields, label: string, type = "text", max = 160) => (
    <div className="flex flex-col gap-1">
      <label htmlFor={`${id}-${key}`} className="text-small font-medium">
        {label}
      </label>
      <input
        id={`${id}-${key}`}
        type={type}
        maxLength={max}
        value={fields[key]}
        onChange={(e) => setFields({ ...fields, [key]: e.target.value })}
        className={box}
      />
    </div>
  );

  return (
    <form
      aria-label="New referral ask"
      noValidate
      onSubmit={submit}
      className="grid gap-3 rounded-2xl border border-line bg-surface p-4 sm:grid-cols-2"
    >
      {since !== null && since < WAIT_DAYS && (
        <p role="note" className="text-small font-medium sm:col-span-2">
          {`You asked ${person.name} ${since} days ago. Waiting ${WAIT_DAYS} days between asks is kinder.`}
        </p>
      )}
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-application`} className="text-small font-medium">
          For which application
        </label>
        <select
          id={`${id}-application`}
          value={fields.application_id}
          onChange={(e) => setFields({ ...fields, application_id: e.target.value })}
          className={box}
        >
          <option value="">None, a company</option>
          {person.applications.map((a) => (
            <option key={a.application_id} value={a.application_id}>
              {a.job.title}
            </option>
          ))}
        </select>
      </div>
      {input("company", "Company")}
      {input("asked_on", "Asked on", "date", 10)}
      {input("thank_you_on", "Thank-you reminder", "date", 10)}
      <div className="sm:col-span-2">{input("note", "Note (only you see it)", "text", 2000)}</div>
      {missing && (
        <p className="text-small text-danger sm:col-span-2">
          Choose an application or write a company.
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2 sm:col-span-2">
        <PrimaryButton type="submit" disabled={add.isPending}>
          Save ask
        </PrimaryButton>
        <SecondaryButton onClick={onDone}>Cancel</SecondaryButton>
        {add.isError && (
          <p role="alert" className="text-small text-danger">
            Could not save the ask. Try again.
          </p>
        )}
      </div>
    </form>
  );
}

/** The contact page's referral ledger: every ask to this person, and Record an ask. */
export function ReferralsSection({ person }: { person: PersonOut }) {
  const referrals = useListReferrals({ contact_id: person.id });
  const [adding, setAdding] = useState(false);
  let body;
  if (referrals.isPending) body = <p className="text-muted">Loading referral asks…</p>;
  else if (referrals.isError) {
    body = (
      <LoadError
        what="Referral asks"
        error={referrals.error}
        onRetry={() => void referrals.refetch()}
      />
    );
  } else if (referrals.data.items.length === 0) {
    body = <p className="text-muted">No referral asks yet.</p>;
  } else {
    body = (
      <ul className="flex flex-col gap-2">
        {referrals.data.items.map((r) => (
          <Ask key={r.id} referral={r} />
        ))}
      </ul>
    );
  }
  return (
    <section aria-label={`Referrals with ${person.name}`} className="flex flex-col gap-3">
      <h2 className="text-h2 font-semibold">Referrals</h2>
      {body}
      {adding ? (
        <NewAsk person={person} last={referrals.data?.items[0]} onDone={() => setAdding(false)} />
      ) : (
        <div>
          <SecondaryButton onClick={() => setAdding(true)}>Record an ask</SecondaryButton>
        </div>
      )}
    </section>
  );
}
