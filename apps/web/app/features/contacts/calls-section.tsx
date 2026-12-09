import {
  type CallOut,
  type PersonOut,
  type PromiseOut,
  type ToldOut,
  getGetCallBriefingQueryKey,
  getListCallsQueryKey,
  useDeleteCall,
  useGetCallBriefing,
  useListCalls,
  useLogCall,
  useUpdatePromise,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { SecondaryButton } from "../../components/button";
import { LoadError } from "../../lib/load-error";
import { STAGE_LABELS } from "../../lib/stages";
import { WHO_OWES_LABELS } from "./call-form";
import { CallForm } from "./call-form-fields";

const when = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const day = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" });

/** After any change: this contact's briefing and calls load again. */
function useReload(contactId: string) {
  const queryClient = useQueryClient();
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: getGetCallBriefingQueryKey(contactId) }),
      queryClient.invalidateQueries({ queryKey: getListCallsQueryKey(contactId) }),
    ]);
}

function promiseText(p: PromiseOut) {
  return `${WHO_OWES_LABELS[p.who_owes]}: ${p.text}`;
}

function DoneButton({ promise, contactId }: { promise: PromiseOut; contactId: string }) {
  const reload = useReload(contactId);
  const done = useUpdatePromise({
    request: { headers: { "If-Match": `"${promise.version}"` } },
    mutation: { onSettled: reload },
  });
  return (
    <>
      <SecondaryButton
        aria-label={`Done: ${promise.text}`}
        disabled={done.isPending}
        onClick={() => done.mutate({ promiseId: promise.id, data: { done: true } })}
      >
        Done
      </SecondaryButton>
      {done.isError && (
        <p role="alert" className="text-small text-danger">
          Could not mark it done. Try again.
        </p>
      )}
    </>
  );
}

function ToldLine({ label, told }: { label: string; told: ToldOut | null | undefined }) {
  if (!told) return null;
  return (
    <div>
      <dt className="text-small font-medium text-muted">{label}</dt>
      <dd>
        <bdi>{told.value}</bdi>{" "}
        <span className="text-small text-muted">({when.format(new Date(told.called_at))})</span>
        {told.before && (
          <p role="note" className="text-small font-medium text-danger">
            Before that you told them {told.before}. Say the same, or explain why it changed.
          </p>
        )}
      </dd>
    </div>
  );
}

/** Before a call: what you told them, the applications, the last call and open promises. */
function Briefing({ person }: { person: PersonOut }) {
  const briefing = useGetCallBriefing(person.id);
  let body;
  if (briefing.isPending) body = <p className="text-muted">Loading the briefing…</p>;
  else if (briefing.isError) {
    body = (
      <LoadError
        what="The briefing"
        error={briefing.error}
        onRetry={() => void briefing.refetch()}
      />
    );
  } else {
    const { told, applications, last_call: last, open_promises: open } = briefing.data;
    body = (
      <>
        {told.rate || told.availability ? (
          <dl className="flex flex-col gap-2">
            <ToldLine label="Rate you told them" told={told.rate} />
            <ToldLine label="Availability you told them" told={told.availability} />
          </dl>
        ) : (
          <p className="text-muted">Nothing told yet.</p>
        )}
        {applications.length > 0 && (
          <ul className="flex flex-col gap-1">
            {applications.map((a) => (
              <li key={a.id}>
                <bdi>{`${a.job.title} · ${STAGE_LABELS[a.stage]}`}</bdi>
              </li>
            ))}
          </ul>
        )}
        {last?.notes && (
          <p>
            <span className="text-small font-medium text-muted">
              Last call, {when.format(new Date(last.called_at))}:{" "}
            </span>
            <bdi className="whitespace-pre-line">{last.notes}</bdi>
          </p>
        )}
        {open.length === 0 ? (
          <p className="text-muted">No open promises.</p>
        ) : (
          <ul aria-label="Open promises" className="flex flex-col gap-2">
            {open.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center gap-2">
                <bdi>{promiseText(p)}</bdi>
                {p.due_on && (
                  <span className="text-small text-muted">by {day.format(new Date(p.due_on))}</span>
                )}
                <DoneButton promise={p} contactId={person.id} />
              </li>
            ))}
          </ul>
        )}
      </>
    );
  }
  return (
    <section
      aria-label={`Before you call ${person.name}`}
      className="flex flex-col gap-3 rounded-2xl border border-line p-4"
    >
      <h2 className="text-h2 font-semibold">Before you call</h2>
      {body}
    </section>
  );
}

function CallItem({ call }: { call: CallOut }) {
  const reload = useReload(call.contact_id);
  const remove = useDeleteCall({
    request: { headers: { "If-Match": `"${call.version}"` } },
    mutation: { onSettled: reload },
  });
  const at = when.format(new Date(call.called_at));
  const facts = [
    call.told_rate && `Rate: ${call.told_rate}`,
    call.told_availability && `Availability: ${call.told_availability}`,
    call.rtr_given === true && "RTR given",
    call.rtr_given === false && "No RTR",
    ...call.applications.map((a) => a.job.title),
  ].filter(Boolean);
  return (
    <li className="flex flex-col gap-1 border-b border-line pb-3">
      <p className="font-medium">{at}</p>
      {facts.length > 0 && <bdi className="text-small">{facts.join(" · ")}</bdi>}
      {call.notes && <bdi className="whitespace-pre-line">{call.notes}</bdi>}
      {call.promises.length > 0 && (
        <ul className="text-small">
          {call.promises.map((p) => (
            <li key={p.id}>
              <bdi>{promiseText(p)}</bdi>
              {p.done_at ? " (done)" : ""}
            </li>
          ))}
        </ul>
      )}
      <div>
        <SecondaryButton
          aria-label={`Delete the call of ${at}`}
          disabled={remove.isPending}
          onClick={() => {
            if (window.confirm(`Delete the call of ${at} and its promises?`)) {
              remove.mutate({ callId: call.id });
            }
          }}
        >
          Delete
        </SecondaryButton>
        {remove.isError && (
          <p role="alert" className="text-small text-danger">
            Could not delete the call. Try again.
          </p>
        )}
      </div>
    </li>
  );
}

/** The contact page's call desk: the briefing, Log a call, and every call with this person. */
export function CallsSection({ person }: { person: PersonOut }) {
  const calls = useListCalls(person.id);
  const reload = useReload(person.id);
  const [logging, setLogging] = useState(false);
  // One key per Save: a retried request logs one call, not two.
  const [key, setKey] = useState(() => crypto.randomUUID());
  const log = useLogCall({
    request: { headers: { "Idempotency-Key": key } },
    mutation: {
      onSuccess: () => setLogging(false),
      onSettled: () => {
        setKey(crypto.randomUUID());
        return reload();
      },
    },
  });

  let history;
  if (calls.isPending) history = <p className="text-muted">Loading calls…</p>;
  else if (calls.isError) {
    history = <LoadError what="Calls" error={calls.error} onRetry={() => void calls.refetch()} />;
  } else if (calls.data.items.length === 0) history = <p className="text-muted">No calls yet.</p>;
  else {
    history = (
      <ul className="flex flex-col gap-3">
        {calls.data.items.map((call) => (
          <CallItem key={call.id} call={call} />
        ))}
      </ul>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <Briefing person={person} />
      {logging ? (
        <CallForm
          person={person}
          saving={log.isPending}
          failure={log.error ? "Could not save the call. Try again." : null}
          onSave={(data) => log.mutateAsync({ contactId: person.id, data })}
          onCancel={() => setLogging(false)}
        />
      ) : (
        <div>
          <SecondaryButton onClick={() => setLogging(true)}>Log a call</SecondaryButton>
        </div>
      )}
      <section aria-label={`Calls with ${person.name}`} className="flex flex-col gap-3">
        <h2 className="text-h2 font-semibold">Calls</h2>
        {history}
      </section>
    </div>
  );
}
